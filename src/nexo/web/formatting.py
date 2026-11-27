"""Presentation helpers. Datetimes are stored as naive UTC and shown in local time."""

from __future__ import annotations

from datetime import UTC, datetime, tzinfo


def local_datetime(
    value: datetime | None, fmt: str = "%d/%m/%Y %H:%M", tz: tzinfo | None = None
) -> str:
    if value is None:
        return "—"
    aware = value if value.tzinfo else value.replace(tzinfo=UTC)
    return aware.astimezone(tz).strftime(fmt)  # tz=None -> system local time zone
