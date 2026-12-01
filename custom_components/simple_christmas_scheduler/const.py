"""Constants for Simple Christmas Scheduler."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Final

DOMAIN: Final = "simple_christmas_scheduler"
STORAGE_VERSION: Final = 5
# Keep the persisted key stable so schedules survive the integration-domain rename.
STORAGE_KEY: Final = "christmas_scheduler"

CONF_CHRISTMAS_MODE_ENTITY: Final = "christmas_mode_entity"
CONF_CHRISTMAS_MODE_ENABLED: Final = "christmas_mode_enabled"
CONF_DEVICES: Final = "devices"
CONF_TEMPLATES: Final = "templates"
CONF_NAME: Final = "name"
CONF_ENTITY_ID: Final = "entity_id"
CONF_ENABLED: Final = "enabled"
CONF_ON_TYPE: Final = "on_type"
CONF_ON_TIME: Final = "on_time"
CONF_ON_OFFSET: Final = "on_offset"
CONF_OFF_TYPE: Final = "off_type"
CONF_OFF_TIME: Final = "off_time"
CONF_OFF_OFFSET: Final = "off_offset"

TYPE_TIME: Final = "time"
TYPE_SUNRISE: Final = "sunrise"
TYPE_SUNSET: Final = "sunset"
VALID_TRIGGER_TYPES: Final = {TYPE_TIME, TYPE_SUNRISE, TYPE_SUNSET}

DEFAULT_ENABLED: Final = True
DEFAULT_ON_TYPE: Final = TYPE_SUNSET
DEFAULT_OFF_TYPE: Final = TYPE_TIME
DEFAULT_ON_OFFSET: Final = "-00:30:00"
DEFAULT_OFF_OFFSET: Final = "00:00:00"
DEFAULT_ON_TIME: Final = "18:00:00"
DEFAULT_OFF_TIME: Final = "23:00:00"

SENSOR_NEXT_EVENT: Final = "next_event"
SENSOR_ACTIVE_DEVICES: Final = "active_devices"
SENSOR_LAST_ACTION: Final = "last_action"
SENSOR_PREVIEW: Final = "schedule_preview"

ALLOWED_UPDATE_FIELDS: Final = {
    CONF_NAME,
    CONF_ENABLED,
    CONF_ON_TYPE,
    CONF_ON_TIME,
    CONF_ON_OFFSET,
    CONF_OFF_TYPE,
    CONF_OFF_TIME,
    CONF_OFF_OFFSET,
    "display_name",
    "window_name",
}


@dataclass(slots=True)
class TimeWindow:
    """A named on/off window belonging to a schedule."""

    name: str
    window_id: str
    on_type: str = DEFAULT_ON_TYPE
    on_time: str | None = DEFAULT_ON_TIME
    on_offset: str = DEFAULT_ON_OFFSET
    off_type: str = DEFAULT_OFF_TYPE
    off_time: str | None = DEFAULT_OFF_TIME
    off_offset: str = DEFAULT_OFF_OFFSET


@dataclass(slots=True)
class DeviceConfig:
    """Persisted schedule for one light or switch."""

    name: str
    entity_id: str
    enabled: bool = DEFAULT_ENABLED
    on_type: str = DEFAULT_ON_TYPE
    on_time: str | None = DEFAULT_ON_TIME
    on_offset: str = DEFAULT_ON_OFFSET
    off_type: str = DEFAULT_OFF_TYPE
    off_time: str | None = DEFAULT_OFF_TIME
    off_offset: str = DEFAULT_OFF_OFFSET
    schedule_id: str | None = None
    group_id: str | None = None
    group_enabled: bool = True
    display_name: str | None = None
    window_name: str = "Standard"
    extra_windows: list[TimeWindow] = field(default_factory=list)
    window_id: str = "main"


def schedule_windows(device: DeviceConfig) -> list[DeviceConfig]:
    """Expand a schedule into independently timed windows."""
    windows = [replace(device, extra_windows=[], window_id="main")]
    for window in device.extra_windows:
        windows.append(replace(
            device,
            on_type=window.on_type, on_time=window.on_time, on_offset=window.on_offset,
            off_type=window.off_type, off_time=window.off_time, off_offset=window.off_offset,
            window_id=window.window_id, window_name=window.name, extra_windows=[],
        ))
    return windows


def event_schedule_id(device: DeviceConfig) -> str:
    """Distinguish events belonging to different windows of one schedule."""
    schedule_id = device.schedule_id or device.entity_id
    if device.window_id != "main":
        return f"{schedule_id}/{device.window_id}"
    return schedule_id


def schedule_switch_unique_id(schedule_id: str | None, group_id: str | None) -> str:
    """Return the stable registry ID of a schedule's enable switch."""
    return f"group_{group_id}_schedule" if group_id else f"{schedule_id}_schedule"


def group_member_switch_unique_id(schedule_id: str) -> str:
    """Return the stable registry ID of a group member's individual switch."""
    return f"group_member_{schedule_id}_schedule"


@dataclass(slots=True)
class DeviceState:
    """Runtime state of a scheduled device."""

    last_on_date: str | None = None
    last_off_date: str | None = None
    current_state: str = "off"
    next_on: str | None = None
    next_off: str | None = None


DEFAULT_STORAGE_DATA: dict = {
    CONF_CHRISTMAS_MODE_ENTITY: None,
    CONF_DEVICES: [],
    CONF_TEMPLATES: [],
}
