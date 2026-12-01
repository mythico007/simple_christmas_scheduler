"""Compare daily schedule intervals."""

from datetime import time

from .const import TYPE_TIME, DeviceConfig


def _interval(device: DeviceConfig) -> tuple[int, int] | None:
    if device.on_type != TYPE_TIME or device.off_type != TYPE_TIME:
        return None
    try:
        on = time.fromisoformat(device.on_time or "")
        off = time.fromisoformat(device.off_time or "")
    except ValueError:
        return None
    start = on.hour * 3600 + on.minute * 60 + on.second
    end = off.hour * 3600 + off.minute * 60 + off.second
    if end <= start:
        end += 86400
    return start, end


def schedule_conflict(first: DeviceConfig, second: DeviceConfig) -> str | None:
    """Return overlap, uncertain, or None for two daily schedules."""
    def trigger(device: DeviceConfig, is_on: bool) -> tuple[str, str | None]:
        kind = device.on_type if is_on else device.off_type
        if kind == TYPE_TIME:
            value = device.on_time if is_on else device.off_time
            try:
                value = time.fromisoformat(value or "").isoformat()
            except ValueError:
                pass
        else:
            value = device.on_offset if is_on else device.off_offset
        return kind, value

    if all(trigger(first, is_on) == trigger(second, is_on) for is_on in (True, False)):
        return "overlap"
    first_interval = _interval(first)
    second_interval = _interval(second)
    if first_interval is None or second_interval is None:
        return "uncertain"
    first_start, first_end = first_interval
    second_start, second_end = second_interval
    for shift in (-86400, 0, 86400):
        if max(first_start, second_start + shift) < min(first_end, second_end + shift):
            return "overlap"
    return None
