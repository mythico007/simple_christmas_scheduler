"""Persistent configuration storage."""

from __future__ import annotations

import copy
from dataclasses import asdict
import logging
from typing import Any
from uuid import uuid4

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store

from .const import (
    ALLOWED_UPDATE_FIELDS,
    CONF_CHRISTMAS_MODE_ENABLED,
    CONF_CHRISTMAS_MODE_ENTITY,
    CONF_DEVICES,
    CONF_ENTITY_ID,
    CONF_TEMPLATES,
    DEFAULT_STORAGE_DATA,
    DeviceConfig,
    TimeWindow,
    STORAGE_KEY,
    STORAGE_VERSION,
    VALID_TRIGGER_TYPES,
)

_LOGGER = logging.getLogger(__name__)


class ChristmasSchedulerStore(Store):
    """Preserve existing schedules when upgrading the storage format."""

    async def _async_migrate_func(self, old_version, old_data):
        if old_version in (1, 2, 3, 4):
            return old_data
        raise NotImplementedError(f"Unsupported storage version {old_version}")


class ChristmasSchedulerStorage:
    """Read and update scheduler configuration in Home Assistant storage."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.store = ChristmasSchedulerStore(hass, STORAGE_VERSION, STORAGE_KEY)
        self.data: dict[str, Any] = copy.deepcopy(DEFAULT_STORAGE_DATA)

    async def async_load(self) -> dict[str, Any]:
        """Load and normalize saved configuration."""
        loaded = await self.store.async_load()
        if isinstance(loaded, dict):
            self.data = loaded
        self._normalize()
        await self.async_save()
        return self.data

    async def async_save(self) -> None:
        """Persist the current configuration."""
        await self.store.async_save(self.data)

    def _normalize(self) -> None:
        if not isinstance(self.data.get(CONF_DEVICES), list):
            self.data[CONF_DEVICES] = []
        if not isinstance(self.data.get(CONF_TEMPLATES), list):
            self.data[CONF_TEMPLATES] = []
        self.data.setdefault(CONF_CHRISTMAS_MODE_ENTITY, None)
        if CONF_CHRISTMAS_MODE_ENABLED not in self.data:
            helper = self.data[CONF_CHRISTMAS_MODE_ENTITY]
            state = self.hass.states.get(helper) if helper and self.hass else None
            self.data[CONF_CHRISTMAS_MODE_ENABLED] = not helper or bool(
                state and state.state == "on"
            )
            if helper and (not state or state.state not in ("on", "off")):
                _LOGGER.warning(
                    "Previous Christmas mode helper %s is unavailable; the new switch is off",
                    helper,
                )
            self.data[CONF_CHRISTMAS_MODE_ENTITY] = None

        valid_devices = []
        for raw_device in self.data[CONF_DEVICES]:
            try:
                device = self._device_from_dict(raw_device)
            except (TypeError, ValueError) as err:
                _LOGGER.warning("Skipping invalid device configuration: %s", err)
                continue
            valid_devices.append(self._device_to_dict(device))
        self.data[CONF_DEVICES] = valid_devices
        valid_templates = []
        for item in self.data[CONF_TEMPLATES]:
            try:
                if not isinstance(item, dict) or not item.get("id"):
                    raise ValueError("Missing template identifier")
                device = self._device_from_dict({**item, "entity_id": "light.template"})
                template = self._template_to_dict(item["id"], item["name"], device)
            except (TypeError, ValueError, KeyError) as err:
                _LOGGER.warning("Skipping invalid schedule template: %s", err)
                continue
            valid_templates.append(template)
        self.data[CONF_TEMPLATES] = valid_templates

    @staticmethod
    def _device_from_dict(data: dict[str, Any]) -> DeviceConfig:
        if not isinstance(data, dict):
            raise TypeError("Device configuration must be an object")
        entity_id = data.get("entity_id")
        if not isinstance(entity_id, str) or "." not in entity_id:
            raise ValueError("Missing or invalid entity_id")

        on_type = data.get("on_type", "sunset")
        off_type = data.get("off_type", "time")
        if on_type not in VALID_TRIGGER_TYPES or off_type not in VALID_TRIGGER_TYPES:
            raise ValueError(f"Invalid trigger type for {entity_id}")

        extra_windows = data.get("extra_windows", [])
        if not isinstance(extra_windows, list):
            raise ValueError(f"Invalid time windows for {entity_id}")
        windows = [ChristmasSchedulerStorage._window_from_dict(item) for item in extra_windows]
        if len({window.window_id for window in windows}) != len(windows):
            raise ValueError(f"Duplicate time windows for {entity_id}")
        display_name = data.get("display_name")
        if display_name is not None and not isinstance(display_name, str):
            raise ValueError(f"Invalid display name for {entity_id}")
        return DeviceConfig(
            name=str(data.get("name") or entity_id),
            entity_id=entity_id,
            enabled=bool(
                True if data.get("group_id") and "group_enabled" not in data
                else data.get("enabled", True)
            ),
            on_type=on_type,
            on_time=data.get("on_time", "18:00:00"),
            on_offset=str(data.get("on_offset", "-00:30:00")),
            off_type=off_type,
            off_time=data.get("off_time", "23:00:00"),
            off_offset=str(data.get("off_offset", "00:00:00")),
            schedule_id=data.get("schedule_id") or entity_id,
            group_id=data.get("group_id"),
            group_enabled=bool(data.get(
                "group_enabled",
                data.get("enabled", True) if data.get("group_id") else True,
            )),
            display_name=display_name.strip() or None if display_name is not None else None,
            window_name=str(data.get("window_name") or "Standard"),
            extra_windows=windows,
        )

    @staticmethod
    def _window_from_dict(data: dict[str, Any]) -> TimeWindow:
        if not isinstance(data, dict):
            raise ValueError("Invalid time window")
        window_id = data.get("window_id")
        name = data.get("name")
        if not isinstance(window_id, str) or not window_id or window_id == "main":
            raise ValueError("Invalid time window identifier")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Missing time window name")
        on_type = data.get("on_type", "sunset")
        off_type = data.get("off_type", "time")
        if on_type not in VALID_TRIGGER_TYPES or off_type not in VALID_TRIGGER_TYPES:
            raise ValueError("Invalid time window trigger")
        return TimeWindow(
            name=name, window_id=window_id, on_type=on_type,
            on_time=data.get("on_time", "18:00:00"),
            on_offset=str(data.get("on_offset", "-00:30:00")),
            off_type=off_type, off_time=data.get("off_time", "23:00:00"),
            off_offset=str(data.get("off_offset", "00:00:00")),
        )

    @staticmethod
    def _device_to_dict(device: DeviceConfig) -> dict[str, Any]:
        return {
            "name": device.name,
            "entity_id": device.entity_id,
            "enabled": device.enabled,
            "on_type": device.on_type,
            "on_time": device.on_time,
            "on_offset": device.on_offset,
            "off_type": device.off_type,
            "off_time": device.off_time,
            "off_offset": device.off_offset,
            "schedule_id": device.schedule_id or device.entity_id,
            "group_id": device.group_id,
            "group_enabled": device.group_enabled,
            "display_name": device.display_name,
            "window_name": device.window_name,
            "extra_windows": [asdict(window) for window in device.extra_windows],
        }

    def get_mode_enabled(self) -> bool:
        """Return the integration-managed global switch state."""
        return self.data.get(CONF_CHRISTMAS_MODE_ENABLED, True)

    @staticmethod
    def _template_to_dict(template_id: str, name: str, device: DeviceConfig) -> dict:
        return {
            "id": template_id,
            "name": name,
            "on_type": device.on_type,
            "on_time": device.on_time,
            "on_offset": device.on_offset,
            "off_type": device.off_type,
            "off_time": device.off_time,
            "off_offset": device.off_offset,
            "window_name": device.window_name,
            "extra_windows": [asdict(window) for window in device.extra_windows],
        }

    def get_templates(self) -> list[dict]:
        """Return copies of saved templates."""
        return copy.deepcopy(self.data[CONF_TEMPLATES])

    async def add_template(self, name: str, device: DeviceConfig) -> None:
        """Save the timing settings without binding them to an entity."""
        if not name.strip():
            raise ValueError("Template name is required")
        self.data[CONF_TEMPLATES].append(
            self._template_to_dict(uuid4().hex, name.strip(), device)
        )
        await self.async_save()

    async def remove_template(self, template_id: str) -> bool:
        templates = self.data[CONF_TEMPLATES]
        remaining = [item for item in templates if item["id"] != template_id]
        if len(remaining) == len(templates):
            return False
        self.data[CONF_TEMPLATES] = remaining
        await self.async_save()
        return True

    async def set_mode_enabled(self, enabled: bool) -> None:
        """Persist the global enable switch state."""
        self.data[CONF_CHRISTMAS_MODE_ENABLED] = enabled
        await self.async_save()

    def get_devices(self) -> list[DeviceConfig]:
        """Return all valid configured devices."""
        return [self._device_from_dict(item) for item in self.data[CONF_DEVICES]]

    def get_device(self, entity_id: str) -> DeviceConfig | None:
        """Return the configuration for an entity."""
        return next(
            (device for device in self.get_devices() if device.entity_id == entity_id),
            None,
        )

    def get_schedule(self, schedule_id: str) -> DeviceConfig | None:
        """Return a single device schedule by its stable identifier."""
        return next(
            (device for device in self.get_devices() if device.schedule_id == schedule_id),
            None,
        )

    def get_group(self, group_id: str) -> list[DeviceConfig]:
        """Return all members of a linked schedule."""
        return [device for device in self.get_devices() if device.group_id == group_id]

    async def add_group(self, template: DeviceConfig, entity_ids: list[str]) -> str:
        """Create a linked schedule for the selected entities."""
        group_id = uuid4().hex
        for entity_id in dict.fromkeys(entity_ids):
            item = self._device_to_dict(template)
            item.update(
                entity_id=entity_id, schedule_id=uuid4().hex, group_id=group_id,
                enabled=True, group_enabled=template.enabled,
            )
            self.data[CONF_DEVICES].append(item)
        await self.async_save()
        return group_id

    async def update_group(self, group_id: str, updates: dict[str, Any]) -> bool:
        """Change the shared fields of every member in a group."""
        invalid = set(updates) - ALLOWED_UPDATE_FIELDS
        if "display_name" in updates:
            invalid.add("display_name")
        if invalid or CONF_ENTITY_ID in updates:
            raise ValueError(f"Invalid group update fields: {', '.join(sorted(invalid))}")
        members = [
            item for item in self.data[CONF_DEVICES] if item.get("group_id") == group_id
        ]
        if not members:
            return False
        persisted_updates = dict(updates)
        if "enabled" in persisted_updates:
            persisted_updates["group_enabled"] = persisted_updates.pop("enabled")
        for item in members:
            self._device_from_dict({**item, **updates})
        for item in members:
            item.update(persisted_updates)
        await self.async_save()
        return True

    async def detach_from_group(self, group_id: str, entity_id: str) -> bool:
        """Detach a member while preserving its existing schedule."""
        item = next(
            (
                item for item in self.data[CONF_DEVICES]
                if item.get("group_id") == group_id and item["entity_id"] == entity_id
            ),
            None,
        )
        if item is None:
            return False
        item["group_id"] = None
        await self.async_save()
        return True

    async def remove_group(self, group_id: str) -> bool:
        """Delete a linked group and its member schedules."""
        devices = self.data[CONF_DEVICES]
        remaining = [item for item in devices if item.get("group_id") != group_id]
        if len(remaining) == len(devices):
            return False
        self.data[CONF_DEVICES] = remaining
        await self.async_save()
        return True

    def _window_members(self, schedule_id: str, group_id: str | None) -> list[dict]:
        if group_id:
            return [item for item in self.data[CONF_DEVICES] if item.get("group_id") == group_id]
        return [
            item for item in self.data[CONF_DEVICES]
            if (item.get("schedule_id") or item.get("entity_id")) == schedule_id
            and not item.get("group_id")
        ]

    async def save_window(
        self, schedule_id: str, group_id: str | None, window: TimeWindow,
        *, adding: bool,
    ) -> bool:
        """Add or update one window on a schedule or every member of a group."""
        members = self._window_members(schedule_id, group_id)
        if not members:
            return False
        replacements = []
        for item in members:
            updated = copy.deepcopy(item)
            extra = updated.setdefault("extra_windows", [])
            if window.window_id == "main":
                if adding:
                    raise ValueError("Cannot add another main window")
                updated["window_name"] = window.name
                for key in ("on_type", "on_time", "on_offset", "off_type", "off_time", "off_offset"):
                    updated[key] = getattr(window, key)
            else:
                index = next(
                    (i for i, existing in enumerate(extra)
                     if existing.get("window_id") == window.window_id), None
                )
                if adding:
                    if index is not None:
                        raise ValueError("Duplicate window identifier")
                    extra.append(asdict(window))
                elif index is None:
                    return False
                else:
                    extra[index] = asdict(window)
            self._device_from_dict(updated)
            replacements.append(updated)
        for item, replacement in zip(members, replacements):
            item.clear()
            item.update(replacement)
        await self.async_save()
        return True

    async def remove_window(
        self, schedule_id: str, group_id: str | None, window_id: str
    ) -> bool:
        """Remove a window, retaining at least one per schedule."""
        members = self._window_members(schedule_id, group_id)
        if not members:
            return False
        replacements = []
        for item in members:
            updated = copy.deepcopy(item)
            extra = updated.setdefault("extra_windows", [])
            if not extra:
                return False
            if window_id == "main":
                promoted = extra.pop(0)
                updated["window_name"] = promoted["name"]
                for key in ("on_type", "on_time", "on_offset", "off_type", "off_time", "off_offset"):
                    updated[key] = promoted[key]
            else:
                remaining = [window for window in extra if window["window_id"] != window_id]
                if len(remaining) == len(extra):
                    return False
                updated["extra_windows"] = remaining
            self._device_from_dict(updated)
            replacements.append(updated)
        for item, replacement in zip(members, replacements):
            item.clear()
            item.update(replacement)
        await self.async_save()
        return True

    async def add_device(self, device: DeviceConfig) -> None:
        """Add a device schedule."""
        item = self._device_to_dict(device)
        if self.get_schedule(item["schedule_id"]):
            item["schedule_id"] = uuid4().hex
        self.data[CONF_DEVICES].append(item)
        await self.async_save()

    async def update_device(
        self, entity_id: str, updates: dict[str, Any]
    ) -> bool:
        """Update selected fields of a device schedule."""
        invalid = set(updates) - ALLOWED_UPDATE_FIELDS
        if invalid:
            raise ValueError(f"Invalid update fields: {', '.join(sorted(invalid))}")
        normalized_updates = dict(updates)
        if "display_name" in normalized_updates:
            display_name = normalized_updates["display_name"]
            if display_name is not None and not isinstance(display_name, str):
                raise ValueError("Display name must be text or empty")
            normalized_updates["display_name"] = display_name.strip() or None if display_name else None
        raw_device = next(
            (
                item
                for item in self.data[CONF_DEVICES]
                if (item.get("schedule_id") or item.get("entity_id")) == entity_id
            ),
            None,
        )
        if raw_device is None:
            return False
        updated = {**raw_device, **normalized_updates}
        self._device_from_dict(updated)
        raw_device.update(normalized_updates)
        await self.async_save()
        return True

    async def remove_device(self, entity_id: str) -> bool:
        """Remove a device schedule."""
        devices = self.data[CONF_DEVICES]
        remaining = [
            item for item in devices
            if (item.get("schedule_id") or item.get("entity_id")) != entity_id
        ]
        if len(remaining) == len(devices):
            return False
        self.data[CONF_DEVICES] = remaining
        await self.async_save()
        return True
