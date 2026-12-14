"""Issue, inspect, and revoke external action-consumer credentials."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

ALLOWED_SCOPES = {"actions:read", "reports:read"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("organization", help="Organization slug")
    commands = parser.add_subparsers(dest="command", required=True)
    issue = commands.add_parser("issue")
    issue.add_argument("--name", required=True)
    issue.add_argument("--type", required=True, dest="consumer_type")
    issue.add_argument("--scope", action="append", required=True, choices=sorted(ALLOWED_SCOPES))
    issue.add_argument("--rate-limit", type=int, default=60)
    commands.add_parser("list")
    revoke = commands.add_parser("revoke")
    revoke.add_argument("--prefix", required=True)
    args = parser.parse_args()

    from dashboard.action_api_service import (
        issue_consumer_token, list_consumer_credentials, revoke_consumer_credential,
    )
    from dashboard.app import app
    from dashboard.growth_models import Organization

    with app.app_context():
        organization = Organization.query.filter_by(slug=args.organization).one_or_none()
        if organization is None:
            raise SystemExit(f"Organization not found: {args.organization}")
        if args.command == "issue":
            consumer, credential, raw_token = issue_consumer_token(
                organization_id=organization.id, name=args.name,
                consumer_type=args.consumer_type, scopes=args.scope,
                rate_limit_per_minute=args.rate_limit,
            )
            print(json.dumps({
                "consumer_id": consumer.id, "credential_id": credential.id,
                "token_prefix": credential.token_prefix, "token": raw_token,
                "warning": "This token is shown once. Store it in the consumer environment or OS keychain.",
            }, indent=2))
        elif args.command == "list":
            print(json.dumps(list_consumer_credentials(organization_id=organization.id), indent=2))
        elif not revoke_consumer_credential(
            organization_id=organization.id, token_prefix=args.prefix
        ):
            raise SystemExit("Credential not found for this organization")
        else:
            print(f"Revoked credential prefix {args.prefix}")


if __name__ == "__main__":
    main()
