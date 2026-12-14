#!/usr/bin/env python3
"""Preview or apply explicitly configured ecosystem resources."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from automation.ecosystem_registry import load_configured_resources


def summary(resources, include_private_details: bool = False) -> dict:
    result = {
        "resource_count": len(resources),
        "resource_types": dict(sorted(Counter(item.source_kind for item in resources).items())),
        "capability_count": sum(len(item.capabilities) for item in resources),
        "private_count": sum(1 for item in resources if item.private),
    }
    if include_private_details:
        result["resources"] = [item.to_dict() for item in resources]
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Preview configured ecosystem sources; use --apply to persist them."
    )
    parser.add_argument("--config", required=True, help="Explicit ecosystem source YAML")
    parser.add_argument("--organization-id", help="Target organization UUID")
    parser.add_argument("--apply", action="store_true", help="Persist after preview")
    parser.add_argument(
        "--include-private-details",
        action="store_true",
        help="Include local paths/endpoints in terminal JSON output",
    )
    args = parser.parse_args()

    resources = load_configured_resources(args.config)
    output = {"mode": "apply" if args.apply else "preview", **summary(
        resources, include_private_details=args.include_private_details
    )}
    if args.apply:
        if not args.organization_id:
            parser.error("--organization-id is required with --apply")
        from dashboard.app import app
        from dashboard.growth_service import EcosystemRegistryService

        with app.app_context():
            output["result"] = EcosystemRegistryService.import_resources(
                organization_id=args.organization_id,
                resources=resources,
            )
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
