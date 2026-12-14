"""Normalize configured Buildly ecosystem resources without probing the network.

This module is deliberately deterministic and side-effect free.  It reads
explicit Launchpad registries and BUILDLY manifests and produces a common shape
that can later be persisted by ForgeMarketing.  Health checks, service starts,
authentication, and arbitrary network discovery belong in separate, opt-in
providers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from hashlib import sha256
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

import yaml


@dataclass(frozen=True)
class Capability:
    """An operation advertised by an ecosystem resource."""

    name: str
    source: str
    confidence: float = 1.0


@dataclass(frozen=True)
class EcosystemResource:
    """Normalized description of a configured local or hosted resource."""

    resource_id: str
    name: str
    source_kind: str
    source_path: str
    environment: str = "local"
    root_path: Optional[str] = None
    hostname: Optional[str] = None
    port: Optional[int] = None
    repository: Optional[str] = None
    version: Optional[str] = None
    health_path: Optional[str] = None
    tags: tuple[str, ...] = ()
    capabilities: tuple[Capability, ...] = ()
    private: bool = True
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_TAG_CAPABILITIES = {
    "analytics": "measure-performance",
    "calendar": "schedule-work",
    "content": "prepare-content",
    "dashboard": "present-actions",
    "marketing": "marketing-automation",
    "podcast": "prepare-podcast",
    "publishing": "publish-content",
    "social-media": "prepare-social-content",
    "video": "render-video",
    "website": "serve-website",
}


def _clean_string(value: Any) -> Optional[str]:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _normalize_tags(values: Any) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple, set)):
        return ()
    return tuple(sorted({_clean_string(value).lower() for value in values if _clean_string(value)}))


def _capabilities(tags: Iterable[str], explicit: Any, source: str) -> tuple[Capability, ...]:
    names = {_TAG_CAPABILITIES[tag] for tag in tags if tag in _TAG_CAPABILITIES}
    if isinstance(explicit, (list, tuple, set)):
        names.update(value for item in explicit if (value := _clean_string(item)))
    return tuple(Capability(name=name, source=source) for name in sorted(names))


def _load_yaml(path: Path) -> Mapping[str, Any]:
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(payload, Mapping):
        raise ValueError(f"Expected a YAML mapping in {path}")
    return payload


def load_launchpad_registry(path: Path | str) -> list[EcosystemResource]:
    """Read an explicit Launchpad registry; never starts or probes services."""

    registry_path = Path(path).expanduser().resolve()
    payload = _load_yaml(registry_path)
    services = payload.get("services", [])
    if not isinstance(services, list):
        raise ValueError("Launchpad registry 'services' must be a list")

    resources: list[EcosystemResource] = []
    seen: set[str] = set()
    for service in services:
        if not isinstance(service, Mapping):
            continue
        external_id = _clean_string(service.get("id"))
        if not external_id:
            continue
        resource_id = f"launchpad:{external_id}"
        if resource_id in seen:
            raise ValueError(f"Duplicate Launchpad service id: {external_id}")
        seen.add(resource_id)

        metadata = service.get("metadata") if isinstance(service.get("metadata"), Mapping) else {}
        tags = _normalize_tags(metadata.get("tags"))
        health = service.get("health") if isinstance(service.get("health"), Mapping) else {}
        port = service.get("port")
        resources.append(EcosystemResource(
            resource_id=resource_id,
            name=_clean_string(service.get("name")) or external_id,
            source_kind="launchpad",
            source_path=str(registry_path),
            root_path=_clean_string(service.get("root_path")),
            hostname=_clean_string(service.get("hostname")),
            port=port if isinstance(port, int) else None,
            health_path=_clean_string(health.get("path")),
            tags=tags,
            capabilities=_capabilities(tags, metadata.get("capabilities"), "launchpad"),
            metadata={"external_id": external_id},
        ))
    return resources


def load_buildly_manifest(path: Path | str) -> EcosystemResource:
    """Normalize either of the currently observed BUILDLY.yaml shapes."""

    manifest_path = Path(path).expanduser().resolve()
    payload = _load_yaml(manifest_path)
    external_id = (
        _clean_string(payload.get("id"))
        or _clean_string(payload.get("slug"))
        or _clean_string(payload.get("name"))
        or manifest_path.parent.name
    )
    tags = _normalize_tags(payload.get("tags") or payload.get("categories"))
    explicit = payload.get("capabilities")
    return EcosystemResource(
        resource_id=f"buildly-manifest:{external_id}",
        name=_clean_string(payload.get("name")) or external_id,
        source_kind="buildly-manifest",
        source_path=str(manifest_path),
        root_path=str(manifest_path.parent),
        repository=_clean_string(payload.get("repository")),
        version=_clean_string(payload.get("version")),
        tags=tags,
        capabilities=_capabilities(tags, explicit, "buildly-manifest"),
        metadata={"external_id": external_id},
    )


def load_configured_resources(path: Path | str) -> list[EcosystemResource]:
    """Load only ecosystem sources explicitly listed in a configuration file.

    Relative paths are resolved from the configuration file's directory.  This
    function intentionally supports no globs, recursive filesystem discovery,
    host probing, or network ranges.
    """

    config_path = Path(path).expanduser().resolve()
    payload = _load_yaml(config_path)
    allowed = {"launchpad_registries", "buildly_manifests"}
    unknown = set(payload) - allowed
    if unknown:
        raise ValueError(f"Unsupported ecosystem source keys: {sorted(unknown)}")

    def configured_paths(key: str) -> list[Path]:
        values = payload.get(key, [])
        if not isinstance(values, list):
            raise ValueError(f"Ecosystem source '{key}' must be a list")
        paths: list[Path] = []
        for value in values:
            text = _clean_string(value)
            if not text:
                continue
            candidate = Path(text).expanduser()
            if not candidate.is_absolute():
                candidate = config_path.parent / candidate
            candidate = candidate.resolve()
            if not candidate.is_file():
                raise ValueError(f"Configured ecosystem source does not exist: {candidate}")
            paths.append(candidate)
        return paths

    resources: list[EcosystemResource] = []
    for registry in configured_paths("launchpad_registries"):
        resources.extend(load_launchpad_registry(registry))
    for manifest in configured_paths("buildly_manifests"):
        resources.append(load_buildly_manifest(manifest))

    seen: dict[str, str] = {}
    for resource in resources:
        prior = seen.get(resource.resource_id)
        if prior:
            raise ValueError(
                f"Duplicate ecosystem resource '{resource.resource_id}' from "
                f"{prior} and {resource.source_path}"
            )
        seen[resource.resource_id] = resource.source_path
    return resources


def work_fingerprint(
    *,
    organization: str,
    brand: str,
    objective: str,
    action_type: str,
    source_entity: str = "",
    destination: str = "",
    time_window: str = "",
) -> str:
    """Create a stable identity for equivalent work across task systems."""

    values = {
        "organization": organization,
        "brand": brand,
        "objective": objective,
        "action_type": action_type,
        "source_entity": source_entity,
        "destination": destination,
        "time_window": time_window,
    }
    normalized = {
        key: " ".join(str(value).strip().lower().split())
        for key, value in values.items()
    }
    payload = json.dumps(normalized, sort_keys=True, separators=(",", ":"))
    return sha256(payload.encode("utf-8")).hexdigest()
