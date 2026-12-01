"""Build a read-only forecast of scheduled actions."""

from datetime import datetime, timedelta, timezone
from typing import Callable

from .const import DeviceConfig


def build_preview(
    devices: list[DeviceConfig],
    now: datetime,
    next_time: Callable[[DeviceConfig, bool, datetime], datetime | None],
) -> dict[str, list[dict]]:
    """Return next actions per schedule and actions within seven days."""
    schedules: dict[tuple[str, str], list[DeviceConfig]] = {}
    for device in devices:
        if device.enabled and (not device.group_id or device.group_enabled):
            key = (device.group_id or device.schedule_id or device.entity_id, device.window_id)
            schedules.setdefault(key, []).append(device)

    next_events: list[tuple[datetime, dict]] = []
    week_events: list[tuple[datetime, dict]] = []
    horizon = now.astimezone(timezone.utc) + timedelta(days=7)
    for members in schedules.values():
        device = members[0]
        entities = sorted({member.entity_id for member in members})
        for is_on in (True, False):
            cursor = now
            first = True
            while True:
                target = next_time(device, is_on, cursor)
                if target is None or target.astimezone(timezone.utc) <= cursor.astimezone(timezone.utc):
                    break
                entry = {
                    "time": target.isoformat(),
                    "name": device.name,
                    "window": device.window_name,
                    "action": "on" if is_on else "off",
                    "entities": entities,
                }
                if first:
                    next_events.append((target.astimezone(timezone.utc), entry))
                    first = False
                if target.astimezone(timezone.utc) >= horizon:
                    break
                week_events.append((target.astimezone(timezone.utc), entry))
                cursor = target
    return {
        "next": [entry for _, entry in sorted(next_events, key=lambda event: event[0])],
        "week": [entry for _, entry in sorted(week_events, key=lambda event: event[0])],
    }
