"""Event-driven schedule coordinator."""

from __future__ import annotations

from datetime import datetime, time, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_point_in_time,
    async_track_state_change_event,
)
from homeassistant.helpers.sun import get_astral_event_next
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    SENSOR_ACTIVE_DEVICES,
    SENSOR_LAST_ACTION,
    SENSOR_NEXT_EVENT,
    SENSOR_PREVIEW,
    TYPE_TIME,
    DeviceConfig,
    DeviceState,
    event_schedule_id,
    schedule_windows,
)
from .storage import ChristmasSchedulerStorage
from .preview import build_preview

_LOGGER = logging.getLogger(__name__)
SUN_ENTITY = "sun.sun"


class ChristmasSchedulerCoordinator(DataUpdateCoordinator[dict]):
    """Schedule each device's next on/off event without polling."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        storage: ChristmasSchedulerStorage,
    ) -> None:
        super().__init__(hass, _LOGGER, name=DOMAIN)
        self.entry = entry
        self.storage = storage
        self.device_states: dict[str, DeviceState] = {}
        self.last_action: str | None = None
        self.next_event: datetime | None = None
        self.preview: dict[str, list[dict]] = {"next": [], "week": []}
        self._unsub_timer = None
        self._unsub_sun = None
        self._unsub_devices = None
        self._processed: set[tuple[str, str, str, str]] = set()
        self._shutdown = False

    async def async_setup(self) -> None:
        """Register event listeners and schedule the next device event."""
        self._initialize_device_states()
        self._unsub_sun = async_track_state_change_event(
            self.hass, [SUN_ENTITY], self._handle_external_change
        )
        device_entities = list(dict.fromkeys(
            device.entity_id for device in self.storage.get_devices()
        ))
        if device_entities:
            self._unsub_devices = async_track_state_change_event(
                self.hass, device_entities, self._handle_device_change
            )
        await self.async_schedule_next()

    async def async_shutdown(self) -> None:
        """Cancel scheduled callbacks and listeners."""
        self._shutdown = True
        self._cancel_timer()
        for attribute in ("_unsub_sun", "_unsub_devices"):
            unsubscribe = getattr(self, attribute)
            setattr(self, attribute, None)
            if unsubscribe:
                unsubscribe()

    def _initialize_device_states(self) -> None:
        for device in self.storage.get_devices():
            self.device_states.setdefault(device.entity_id, DeviceState())

    @callback
    def _handle_external_change(self, event: Event) -> None:
        self.hass.async_create_task(self.async_schedule_next())

    @callback
    def _handle_device_change(self, event: Event) -> None:
        self._publish()

    async def async_schedule_next(self) -> None:
        """Cancel the old timer and schedule the nearest enabled device event."""
        if self._shutdown:
            return
        self._cancel_timer()
        if not self._scheduler_enabled():
            self.next_event = None
            self.preview = {"next": [], "week": []}
            self._publish()
            return

        now = dt_util.now()
        self.preview = self._build_preview(now)
        candidates: list[tuple[datetime, DeviceConfig, bool]] = []
        for device in self.storage.get_devices():
            if not device.enabled or (device.group_id and not device.group_enabled):
                continue
            for window in schedule_windows(device):
                for is_on in (True, False):
                    target = self._next_time(window, is_on, now)
                    if target is not None:
                        candidates.append((target, window, is_on))

        if not candidates:
            self.next_event = None
            self._publish()
            return

        target = min(candidate[0] for candidate in candidates)
        simultaneous = [
            (device, is_on)
            for candidate_time, device, is_on in candidates
            if candidate_time == target
        ]
        simultaneous.sort(key=lambda event: event[1])
        self.next_event = target

        async def fire(_fired_at: datetime) -> None:
            await self._handle_scheduled_events(simultaneous, target)

        self._unsub_timer = async_track_point_in_time(
            self.hass, fire, target
        )
        self._publish()

    async def _handle_scheduled_events(
        self,
        events: list[tuple[DeviceConfig, bool]],
        target: datetime,
    ) -> None:
        """Run simultaneous scheduled actions and calculate the next event."""
        if self._shutdown:
            return
        self._unsub_timer = None
        for device, is_on in events:
            action = "on" if is_on else "off"
            day = target.date().isoformat()
            key = (event_schedule_id(device), device.entity_id, action, day)
            if self._shutdown or key in self._processed or not self._scheduler_enabled():
                continue
            try:
                await self.hass.services.async_call(
                    "homeassistant",
                    f"turn_{action}",
                    {"entity_id": device.entity_id},
                    blocking=True,
                )
            except HomeAssistantError:
                _LOGGER.exception("Failed to turn %s %s", device.entity_id, action)
            else:
                self._processed.add(key)
                state = self.device_states.setdefault(device.entity_id, DeviceState())
                if is_on:
                    state.last_on_date = day
                else:
                    state.last_off_date = day
                self.last_action = f"{device.entity_id} {action.upper()}"
                _LOGGER.info("Turned %s %s", action, device.entity_id)
        await self.async_schedule_next()

    def _scheduler_enabled(self) -> bool:
        return self.storage.get_mode_enabled()

    def _build_preview(self, now: datetime) -> dict[str, list[dict]]:
        processed: dict[tuple[str, str, str], set[str]] = {}
        for schedule_id, entity_id, action, day in self._processed:
            processed.setdefault((schedule_id, entity_id, action), set()).add(day)
        cache: dict[tuple, datetime | None] = {}

        def next_time(device: DeviceConfig, is_on: bool, cursor: datetime):
            action = "on" if is_on else "off"
            key = (
                device.on_type if is_on else device.off_type,
                device.on_time if is_on else device.off_time,
                device.on_offset if is_on else device.off_offset,
                cursor,
                frozenset(processed.get(
                    (event_schedule_id(device), device.entity_id, action), ()
                )),
            )
            if key not in cache:
                cache[key] = self._next_time(device, is_on, cursor)
            return cache[key]

        return build_preview(
            [window for device in self.storage.get_devices() for window in schedule_windows(device)],
            now, next_time,
        )

    def _next_time(
        self, device: DeviceConfig, is_on: bool, now: datetime
    ) -> datetime | None:
        trigger_type = device.on_type if is_on else device.off_type
        if trigger_type == TYPE_TIME:
            clock = device.on_time if is_on else device.off_time
            if not clock:
                return None
            try:
                parsed_clock = time.fromisoformat(clock)
                today = now.replace(
                    hour=parsed_clock.hour,
                    minute=parsed_clock.minute,
                    second=parsed_clock.second,
                    microsecond=0,
                )
            except (ValueError, TypeError):
                _LOGGER.warning("Invalid time %r for %s", clock, device.entity_id)
                return None
            target = today if today > now else today + timedelta(days=1)
        else:
            if self.hass.states.get(SUN_ENTITY) is None:
                return None
            offset_value = device.on_offset if is_on else device.off_offset
            try:
                offset = _parse_offset(offset_value)
            except ValueError:
                _LOGGER.warning(
                    "Invalid offset %r for %s", offset_value, device.entity_id
                )
                return None

            reference = dt_util.as_utc(now) - offset
            while True:
                try:
                    event_time = get_astral_event_next(
                        self.hass, trigger_type, reference
                    )
                except ValueError:
                    _LOGGER.warning(
                        "Could not calculate %s for %s", trigger_type, device.entity_id
                    )
                    return None
                target = dt_util.as_local(event_time + offset)
                key = (
                    event_schedule_id(device), device.entity_id,
                    "on" if is_on else "off", target.date().isoformat(),
                )
                if key not in self._processed:
                    return target
                reference = event_time

        key = (
            event_schedule_id(device), device.entity_id,
            "on" if is_on else "off", target.date().isoformat(),
        )
        while key in self._processed:
            target += timedelta(days=1)
            key = (
                event_schedule_id(device), device.entity_id,
                "on" if is_on else "off", target.date().isoformat(),
            )
        return target

    def _publish(self) -> None:
        """Publish current scheduler diagnostics to sensors."""
        self.async_set_updated_data(
            {
                SENSOR_LAST_ACTION: self.last_action,
                SENSOR_NEXT_EVENT: self.next_event,
                SENSOR_PREVIEW: self.preview,
                SENSOR_ACTIVE_DEVICES: sum(
                    1 for entity_id in {
                        device.entity_id for device in self.storage.get_devices()
                    }
                    if (state := self.hass.states.get(entity_id))
                    and state.state == "on"
                ),
                "devices": len({
                    device.entity_id for device in self.storage.get_devices()
                }),
            }
        )

    def _cancel_timer(self) -> None:
        if self._unsub_timer:
            self._unsub_timer()
            self._unsub_timer = None


def _parse_offset(value: str) -> timedelta:
    """Parse a signed HH:MM:SS offset."""
    sign = -1 if value.startswith("-") else 1
    parts = value.lstrip("-").split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid offset {value!r}")
    hours, minutes, seconds = (int(part) for part in parts)
    if hours > 99 or minutes > 59 or seconds > 59:
        raise ValueError(f"Invalid offset {value!r}")
    return sign * timedelta(hours=hours, minutes=minutes, seconds=seconds)
