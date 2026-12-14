"""Attach legacy users and brands to a growth organization."""

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slug", required=True)
    parser.add_argument("--name", required=True)
    parser.add_argument("--user-email", required=True)
    parser.add_argument("--brand", action="append", required=True)
    parser.add_argument("--timezone", default="UTC")
    args = parser.parse_args()
    from dashboard.app import app
    from dashboard.organization_bootstrap import bootstrap_organization
    with app.app_context():
        organization, created = bootstrap_organization(
            slug=args.slug, display_name=args.name, user_email=args.user_email,
            brand_names=args.brand, timezone=args.timezone,
        )
        print(f"{'Created' if created else 'Updated'} organization {organization.slug} ({organization.id})")


if __name__ == "__main__":
    main()
