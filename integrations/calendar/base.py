"""Provider-neutral calendar types."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class CalendarDiscovery:
    provider: str
    external_id: str
    display_name: str
    timezone: str
    access_role: str
    primary: bool
    selected_by_provider: bool
    writable: bool
    metadata: dict

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class CalendarEventPreview:
    """Privacy-limited provider event used only for read-only planning."""

    external_id: str
    summary: str
    starts_at: str
    ends_at: str
    all_day: bool
    busy: bool
    status: str

    def to_dict(self):
        return asdict(self)


class CalendarProvider(ABC):
    name: str
    discovery_scope: str

    @abstractmethod
    def discover_calendars(self) -> list[CalendarDiscovery]:
        raise NotImplementedError
