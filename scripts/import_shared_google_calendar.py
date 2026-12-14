#!/usr/bin/env python3
"""Import an existing Google authorized-user credential into ForgeMarketing.

The source file is read locally and secrets are copied to the configured secret
store. Secret values are never written to the ForgeMarketing database or output.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import quote


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--organization", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--user-email")
    parser.add_argument("--calendar-name")
    args = parser.parse_args()

    source = args.source.expanduser().resolve()
    if not source.is_file():
        parser.error(f"credential file does not exist: {source}")
    payload = json.loads(source.read_text())
    required = ("client_id", "refresh_token")
    if any(not payload.get(key) for key in required):
        parser.error("credential file is missing client_id or refresh_token")
    scopes = set(payload.get("scopes") or [])
    if not any("/auth/calendar" in scope for scope in scopes):
        parser.error("credential does not include Google Calendar access")

    from dashboard.app import app
    from dashboard.calendar_models import CalendarProviderAccount
    from dashboard.calendar_service import (
        discover_provider_calendars,
        resolve_calendar_access_token,
        select_discovered_calendar,
    )
    from dashboard.growth_models import Organization, OrganizationMembership
    from dashboard.models import User, db
    from integrations.calendar.google import GoogleCalendarProvider
    from integrations.calendar.oauth import GoogleOAuthTokenManager
    from integrations.secrets import SecretResolver

    with app.app_context():
        organization = Organization.query.filter_by(slug=args.organization).one_or_none()
        if organization is None:
            parser.error(f"organization does not exist: {args.organization}")
        if args.user_email:
            user = User.query.filter_by(email=args.user_email).one_or_none()
            if user is None:
                parser.error(f"user does not exist: {args.user_email}")
        else:
            owner = OrganizationMembership.query.filter_by(
                organization_id=organization.id, role="owner"
            ).first()
            user = db.session.get(User, owner.user_id) if owner else None
        resolver = SecretResolver()
        client_ref = app.config["GOOGLE_CALENDAR_CLIENT_CONFIG_REF"]
        if not client_ref:
            parser.error("GOOGLE_CALENDAR_CLIENT_CONFIG_REF is not configured")
        account_key = quote(f"{organization.id}:{args.email.strip()}", safe="")
        token_ref = f"{app.config['GOOGLE_CALENDAR_TOKEN_REF_PREFIX']}/{account_key}"
        resolver.set(client_ref, json.dumps({
            "client_id": payload["client_id"],
            "client_secret": payload.get("client_secret"),
        }, sort_keys=True))
        resolver.set(token_ref, json.dumps({
            "client_id": payload["client_id"],
            "client_secret": payload.get("client_secret"),
            "refresh_token": payload["refresh_token"],
        }, sort_keys=True))

        account = CalendarProviderAccount.query.filter_by(
            organization_id=organization.id,
            provider="google",
            account_email=args.email.strip(),
        ).one_or_none()
        if account is None:
            account = CalendarProviderAccount(
                organization_id=organization.id,
                user_id=user.id if user else None,
                provider="google",
                account_email=args.email.strip(),
                secret_ref=token_ref,
                status="pending",
            )
            db.session.add(account)
            db.session.commit()
        else:
            account.secret_ref = token_ref
            account.enabled = True
            account.status = "pending"
            db.session.commit()

        access = resolve_calendar_access_token(
            provider_account_id=account.id,
            token_manager=GoogleOAuthTokenManager(resolver=resolver),
        )
        calendars = discover_provider_calendars(
            provider_account_id=account.id,
            provider=GoogleCalendarProvider(access_token=access.value),
        )
        print(f"Connected {args.email.strip()}; discovered {len(calendars)} calendars")
        if args.calendar_name:
            matches = [row for row in calendars if row.display_name == args.calendar_name]
            if len(matches) != 1:
                names = ", ".join(sorted(row.display_name for row in calendars))
                raise SystemExit(
                    f"Expected one calendar named {args.calendar_name!r}; available: {names}"
                )
            selected, created = select_discovered_calendar(
                provider_account_id=account.id,
                discovery=matches[0],
            )
            print(
                f"{'Selected' if created else 'Updated'} calendar "
                f"{selected.display_name} ({selected.timezone}); scheduling remains disabled"
            )
    return 0


if __name__ == "__main__":
    sys.exit(main())
