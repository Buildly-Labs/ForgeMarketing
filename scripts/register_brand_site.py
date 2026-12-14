#!/usr/bin/env python3
"""Register a configured website and create a local context review draft."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--organization", required=True)
    parser.add_argument("--brand", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--adapter", required=True)
    parser.add_argument("--repository-root", required=True)
    parser.add_argument("--content-root", required=True)
    parser.add_argument("--homepage", required=True)
    parser.add_argument("--user-email")
    args = parser.parse_args()

    from dashboard.app import app
    from dashboard.growth_models import Organization
    from dashboard.models import User
    from dashboard.site_context_onboarding import register_site_and_context

    with app.app_context():
        organization = Organization.query.filter_by(slug=args.organization).one_or_none()
        if organization is None:
            parser.error(f"organization does not exist: {args.organization}")
        user = User.query.filter_by(email=args.user_email).one_or_none() if args.user_email else None
        site, context, site_created, context_created = register_site_and_context(
            organization_id=organization.id, brand_name=args.brand,
            site_name=args.name, base_url=args.url, adapter_type=args.adapter,
            repository_root=args.repository_root, content_root=args.content_root,
            homepage_path=args.homepage, created_by_user_id=user.id if user else None,
        )
        print(
            f"{'Created' if site_created else 'Updated'} site {site.name}; "
            f"{'created' if context_created else 'preserved'} context v{context.version} "
            f"({context.status})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
