"""Scheduler enable switches."""

from __future__ import annotations

from homeassistant.components.switch import SwitchEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    DOMAIN,
    TYPE_SUNRISE,
    TYPE_SUNSET,
    TYPE_TIME,
    group_member_switch_unique_id,
    schedule_switch_unique_id,
)
from .entity_cleanup import remove_orphaned_schedule_switches


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up schedule switches for individual devices and linked groups."""
    storage = hass.data[DOMAIN][entry.entry_id]["storage"]
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    devices = storage.get_devices()
    remove_orphaned_schedule_switches(hass, entry.entry_id, devices)
    entities = [ChristmasModeSwitch(storage, coordinator)]
    seen_groups = set()
    for device in devices:
        if device.group_id:
            if device.group_id not in seen_groups:
                seen_groups.add(device.group_id)
                entities.append(
                    ScheduleSwitch(
                        storage, coordinator, device.entity_id, device.name,
                        schedule_id=device.schedule_id, group_id=device.group_id,
                    )
                )
            entities.append(
                ScheduleSwitch(
                    storage, coordinator, device.entity_id,
                    getattr(device, "display_name", None)
                    or _device_friendly_name(hass, device),
                    schedule_id=device.schedule_id, group_id=device.group_id,
                    group_member=True,
                )
            )
        else:
            entities.append(
                ScheduleSwitch(
                    storage, coordinator, device.entity_id, device.name,
                    schedule_id=device.schedule_id,
                )
            )
    async_add_entities(entities)


class ChristmasModeSwitch(SwitchEntity):
    """Control the global scheduler without an external helper."""

    _attr_has_entity_name = True
    _attr_unique_id = "christmas_mode"
    _attr_translation_key = "christmas_mode"
    _attr_icon = "mdi:string-lights"

    def __init__(self, storage, coordinator) -> None:
        self.storage = storage
        self.coordinator = coordinator
        self.entity_id = f"switch.{DOMAIN}_christmas_mode"

    @property
    def is_on(self) -> bool:
        return self.storage.get_mode_enabled()

    @property
    def extra_state_attributes(self) -> dict:
        return {"scheduler_role": "christmas_mode"}

    async def _set_enabled(self, enabled: bool) -> None:
        await self.storage.set_mode_enabled(enabled)
        await self.coordinator.async_schedule_next()
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        await self._set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set_enabled(False)


class ScheduleSwitch(SwitchEntity):
    """Enable or disable scheduling for one device."""

    _attr_has_entity_name = True

    def __init__(
        self, storage, coordinator, entity_id: str, name: str,
        schedule_id: str | None = None, group_id: str | None = None,
        group_member: bool = False,
    ) -> None:
        self.storage = storage
        self.coordinator = coordinator
        self._device_entity_id = entity_id
        self._schedule_id = schedule_id or entity_id
        self._group_id = group_id
        self._group_member = group_member
        self._attr_unique_id = (
            group_member_switch_unique_id(self._schedule_id)
            if group_member
            else schedule_switch_unique_id(self._schedule_id, group_id)
        )
        if self._schedule_id == entity_id and not group_id:
            self._attr_entity_id = (
                f"switch.simple_christmas_scheduler_{entity_id.replace('.', '_')}_schedule"
            )
        self._attr_translation_key = (
            "group_member_schedule" if group_member
            else "group_schedule" if group_id else "single_schedule"
        )
        self._attr_translation_placeholders = {"name": name}
        self._attr_icon = "mdi:calendar-check"

    @property
    def is_on(self) -> bool:
        device = self._device()
        if device and self._group_id and not self._group_member:
            return device.group_enabled
        return bool(device and device.enabled)

    @property
    def extra_state_attributes(self) -> dict:
        device = self._device()
        if device is None:
            return {}
        windows = [(getattr(device, "window_name", "Standard"), device)]
        windows.extend(
            (window.name, window) for window in getattr(device, "extra_windows", [])
        )
        formatted = []
        window_rows = []
        for name, window in windows:
            on = _format_trigger(window.on_type, window.on_time, window.on_offset)
            off = _format_trigger(window.off_type, window.off_time, window.off_offset)
            window_rows.append({"name": name, "schedule": f"{on} → {off}"})
            label = f"{name}: " if len(windows) > 1 or name != "Standard" else ""
            formatted.append(f"{label}{on} → {off}")
        attributes = {"schedule": " | ".join(formatted), "schedule_windows": window_rows}
        attributes["scheduler_role"] = (
            "group_member_schedule" if self._group_member
            else "group_schedule" if self._group_id else "single_schedule"
        )
        if self._group_id:
            attributes["scheduler_group_id"] = self._group_id
        if self._group_id and not self._group_member:
            attributes["entities"] = [
                member.entity_id for member in self.storage.get_group(self._group_id)
            ]
        return attributes

    def _device(self):
        if self._group_id:
            if not self._group_member:
                return next(iter(self.storage.get_group(self._group_id)), None)
        return self.storage.get_schedule(self._schedule_id)

    async def _set_enabled(self, enabled: bool) -> None:
        if self._group_id and not self._group_member:
            await self.storage.update_group(self._group_id, {"enabled": enabled})
        else:
            await self.storage.update_device(self._schedule_id, {"enabled": enabled})
        await self.coordinator.async_schedule_next()
        self.async_write_ha_state()

    async def async_turn_on(self, **kwargs) -> None:
        await self._set_enabled(True)

    async def async_turn_off(self, **kwargs) -> None:
        await self._set_enabled(False)


def _device_friendly_name(hass: HomeAssistant, device) -> str:
    """Return a device's configured Home Assistant name, if available."""
    state = getattr(getattr(hass, "states", None), "get", lambda _entity_id: None)(
        device.entity_id
    )
    if state:
        friendly_name = state.attributes.get("friendly_name")
        if isinstance(friendly_name, str) and friendly_name.strip():
            return friendly_name.strip()
    return device.entity_id


def _format_trigger(trigger_type: str, clock: str | None, offset: str) -> str:
    if trigger_type == TYPE_TIME:
        return clock or "—"
    symbol = {TYPE_SUNRISE: "🌅", TYPE_SUNSET: "🌇"}.get(trigger_type)
    if symbol is None:
        return "—"
    if offset.lstrip("-") == "00:00:00":
        return symbol
    sign = "" if offset.startswith("-") else "+"
    return f"{symbol} {sign}{offset}"
