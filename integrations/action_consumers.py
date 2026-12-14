"""Read-only projections for task consumers; ForgeMarketing remains authoritative."""

from __future__ import annotations


def focus_projection(action: dict, api_base_url: str) -> dict:
    """Map an API action into Focus's external task representation."""
    return {
        "external_id": action["id"],
        "external_version": action["version"],
        "title": action["title"],
        "description": action["description"],
        "status": action["status"],
        "priority": action["priority"],
        "due_at": action["due_at"],
        "requires_approval": action["requires_approval"],
        "source": "forge-marketing",
        "source_url": f"{api_base_url.rstrip('/')}/api/v1/action-items/{action['id']}",
        "links": action["links"],
        "read_only": True,
    }


def yavin_projection(action: dict, api_base_url: str) -> dict:
    """Map an API action into Yavin's universal todo representation."""
    return {
        "source_system": "forge-marketing",
        "source_id": action["id"],
        "source_version": action["version"],
        "kind": "marketing-action",
        "label": action["title"],
        "summary": action["rationale"],
        "state": action["status"],
        "importance": action["priority"],
        "deadline": action["due_at"],
        "approval_required": action["requires_approval"],
        "canonical_url": f"{api_base_url.rstrip('/')}/api/v1/action-items/{action['id']}",
        "report_url": action["links"].get("report"),
        "read_only": True,
    }
