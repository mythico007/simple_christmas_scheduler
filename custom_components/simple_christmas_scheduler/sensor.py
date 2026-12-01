"""Scheduler status sensors."""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    SENSOR_ACTIVE_DEVICES,
    SENSOR_LAST_ACTION,
    SENSOR_NEXT_EVENT,
    SENSOR_PREVIEW,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up scheduler status sensors."""
    coordinator = hass.data[DOMAIN][entry.entry_id]["coordinator"]
    async_add_entities(
        [
            SchedulerSensor(coordinator, SENSOR_NEXT_EVENT),
            SchedulerSensor(coordinator, SENSOR_ACTIVE_DEVICES),
            SchedulerSensor(coordinator, SENSOR_LAST_ACTION),
            SchedulerSensor(coordinator, SENSOR_PREVIEW),
        ]
    )


class SchedulerSensor(CoordinatorEntity, SensorEntity):
    """Expose one scheduler diagnostic value."""

    _attr_has_entity_name = True

    def __init__(self, coordinator, key: str) -> None:
        super().__init__(coordinator)
        self.key = key
        self._attr_unique_id = key
        self.entity_id = f"sensor.{DOMAIN}_{key}"
        self._attr_translation_key = key
        self._attr_icon = {
            SENSOR_NEXT_EVENT: "mdi:calendar-clock",
            SENSOR_ACTIVE_DEVICES: "mdi:lightbulb-group",
            SENSOR_LAST_ACTION: "mdi:history",
            SENSOR_PREVIEW: "mdi:calendar-clock",
        }[key]

    @property
    def native_value(self):
        if self.coordinator.data is None:
            return None
        value = self.coordinator.data.get(self.key)
        if self.key == SENSOR_PREVIEW:
            return len(value.get("next", [])) if isinstance(value, dict) else 0
        if self.key == SENSOR_NEXT_EVENT and value is not None:
            return value.isoformat()
        return value

    @property
    def extra_state_attributes(self):
        if self.key != SENSOR_PREVIEW or self.coordinator.data is None:
            return {}
        return self.coordinator.data.get(SENSOR_PREVIEW) or {}
