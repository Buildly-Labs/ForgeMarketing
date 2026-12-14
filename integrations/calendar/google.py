"""Read-only Google CalendarList discovery adapter."""

from __future__ import annotations

import json
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from integrations.calendar.base import CalendarDiscovery, CalendarEventPreview, CalendarProvider


Transport = Callable[[str, dict[str, str], float], dict[str, Any]]


class GoogleCalendarError(RuntimeError):
    def __init__(self, message: str, *, status_code: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable


def _http_json(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        raise GoogleCalendarError(
            f"Google Calendar returned HTTP {exc.code}", status_code=exc.code,
            retryable=exc.code == 429 or exc.code >= 500,
        ) from exc
    except URLError as exc:
        raise GoogleCalendarError(
            f"Google Calendar is unavailable: {exc.reason}", retryable=True
        ) from exc


class GoogleCalendarProvider(CalendarProvider):
    name = "google"
    discovery_scope = "https://www.googleapis.com/auth/calendar.calendarlist.readonly"
    endpoint = "https://www.googleapis.com/calendar/v3/users/me/calendarList"

    def __init__(
        self, *, access_token: str, transport: Transport = _http_json,
        timeout_seconds: float = 15, page_size: int = 250,
    ):
        if not access_token:
            raise ValueError("Google access token is required")
        self._access_token = access_token
        self.transport = transport
        self.timeout_seconds = timeout_seconds
        self.page_size = max(1, min(int(page_size), 250))

    def discover_calendars(self) -> list[CalendarDiscovery]:
        results: list[CalendarDiscovery] = []
        page_token = None
        while True:
            params = {
                "maxResults": str(self.page_size),
                "minAccessRole": "reader",
                "showDeleted": "false",
                "showHidden": "false",
            }
            if page_token:
                params["pageToken"] = page_token
            payload = self.transport(
                f"{self.endpoint}?{urlencode(params)}",
                {"Authorization": f"Bearer {self._access_token}", "Accept": "application/json"},
                self.timeout_seconds,
            )
            items = payload.get("items", [])
            if not isinstance(items, list):
                raise GoogleCalendarError("Google Calendar response has invalid items")
            for item in items:
                if not isinstance(item, dict) or item.get("deleted") or not item.get("id"):
                    continue
                role = str(item.get("accessRole", "reader"))
                results.append(CalendarDiscovery(
                    provider=self.name,
                    external_id=str(item["id"]),
                    display_name=str(item.get("summaryOverride") or item.get("summary") or "Untitled calendar"),
                    timezone=str(item.get("timeZone") or "UTC"),
                    access_role=role,
                    primary=bool(item.get("primary", False)),
                    selected_by_provider=bool(item.get("selected", False)),
                    writable=role in {"writer", "owner"},
                    metadata={
                        "description": item.get("description"),
                        "location": item.get("location"),
                        "background_color": item.get("backgroundColor"),
                        "etag": item.get("etag"),
                    },
                ))
            page_token = payload.get("nextPageToken")
            if not page_token:
                return results

    def preview_events(
        self, *, calendar_id: str, time_min: str, time_max: str,
        max_results: int = 250,
    ) -> list[CalendarEventPreview]:
        """List sanitized events. This method performs GET requests only."""
        if not calendar_id or not time_min or not time_max:
            raise ValueError("calendar_id, time_min, and time_max are required")
        results: list[CalendarEventPreview] = []
        page_token = None
        while True:
            params = {
                "timeMin": time_min, "timeMax": time_max,
                "singleEvents": "true", "orderBy": "startTime",
                "showDeleted": "false", "maxResults": str(max(1, min(max_results, 250))),
            }
            if page_token:
                params["pageToken"] = page_token
            url = (
                "https://www.googleapis.com/calendar/v3/calendars/"
                f"{quote(calendar_id, safe='')}/events?{urlencode(params)}"
            )
            payload = self.transport(
                url,
                {"Authorization": f"Bearer {self._access_token}", "Accept": "application/json"},
                self.timeout_seconds,
            )
            items = payload.get("items", [])
            if not isinstance(items, list):
                raise GoogleCalendarError("Google Calendar response has invalid events")
            for item in items:
                if not isinstance(item, dict) or item.get("status") == "cancelled" or not item.get("id"):
                    continue
                start = item.get("start") or {}
                end = item.get("end") or {}
                all_day = bool(start.get("date"))
                starts_at = start.get("dateTime") or start.get("date")
                ends_at = end.get("dateTime") or end.get("date")
                if not starts_at or not ends_at:
                    continue
                results.append(CalendarEventPreview(
                    external_id=str(item["id"]),
                    summary=str(item.get("summary") or "Busy"),
                    starts_at=str(starts_at), ends_at=str(ends_at),
                    all_day=all_day,
                    busy=item.get("transparency") != "transparent",
                    status=str(item.get("status") or "confirmed"),
                ))
            page_token = payload.get("nextPageToken")
            if not page_token:
                return results

    def __repr__(self):
        return f"GoogleCalendarProvider(page_size={self.page_size})"
