from pathlib import Path

import pytest

from automation.ecosystem_registry import (
    load_buildly_manifest,
    load_configured_resources,
    load_launchpad_registry,
    work_fingerprint,
)


def test_launchpad_registry_is_private_and_normalizes_capabilities(tmp_path: Path):
    registry = tmp_path / "services.yaml"
    registry.write_text(
        """\
version: 1
services:
  - id: focus
    name: Focus
    root_path: /configured/focus
    hostname: focus.home
    port: 5174
    health:
      path: /health
    metadata:
      tags: [dashboard, calendar]
""",
        encoding="utf-8",
    )

    [resource] = load_launchpad_registry(registry)

    assert resource.resource_id == "launchpad:focus"
    assert resource.private is True
    assert resource.hostname == "focus.home"
    assert {item.name for item in resource.capabilities} == {
        "present-actions",
        "schedule-work",
    }


def test_launchpad_registry_rejects_duplicate_ids(tmp_path: Path):
    registry = tmp_path / "services.yaml"
    registry.write_text(
        "services:\n  - id: same\n  - id: same\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="Duplicate Launchpad service id"):
        load_launchpad_registry(registry)


def test_buildly_manifest_supports_slug_shape(tmp_path: Path):
    manifest = tmp_path / "BUILDLY.yaml"
    manifest.write_text(
        """\
name: ForgeExample
slug: forge-example
version: 1.2.3
categories: [marketing, analytics]
repository: https://example.test/forge-example
capabilities: [audit-site]
""",
        encoding="utf-8",
    )

    resource = load_buildly_manifest(manifest)

    assert resource.resource_id == "buildly-manifest:forge-example"
    assert resource.version == "1.2.3"
    assert {item.name for item in resource.capabilities} == {
        "audit-site",
        "marketing-automation",
        "measure-performance",
    }


def test_work_fingerprint_is_stable_across_cosmetic_text_changes():
    first = work_fingerprint(
        organization="Buildly",
        brand="Example",
        objective="Review   weekly report",
        action_type="REVIEW",
        source_entity="report:123",
        time_window="2026-W33",
    )
    second = work_fingerprint(
        organization=" buildly ",
        brand="example",
        objective="review weekly report",
        action_type="review",
        source_entity="REPORT:123",
        time_window="2026-w33",
    )
    different = work_fingerprint(
        organization="Buildly",
        brand="Example",
        objective="Publish weekly report",
        action_type="publish",
        source_entity="report:123",
        time_window="2026-W33",
    )

    assert first == second
    assert first != different


def test_configured_resources_use_explicit_relative_files(tmp_path: Path):
    launchpad = tmp_path / "services.yaml"
    launchpad.write_text(
        "services:\n  - id: focus\n    name: Focus\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "BUILDLY.yaml"
    manifest.write_text(
        "name: Example Tool\nslug: example-tool\n",
        encoding="utf-8",
    )
    config = tmp_path / "ecosystem.yaml"
    config.write_text(
        "launchpad_registries: [services.yaml]\nbuildly_manifests: [BUILDLY.yaml]\n",
        encoding="utf-8",
    )

    resources = load_configured_resources(config)

    assert {item.resource_id for item in resources} == {
        "launchpad:focus",
        "buildly-manifest:example-tool",
    }


def test_configured_resources_reject_unknown_discovery_keys(tmp_path: Path):
    config = tmp_path / "ecosystem.yaml"
    config.write_text("network_ranges: [192.168.0.0/24]\n", encoding="utf-8")

    with pytest.raises(ValueError, match="Unsupported ecosystem source keys"):
        load_configured_resources(config)
