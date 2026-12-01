"""Remove registry entries for deleted schedule switches."""

from homeassistant.helpers import entity_registry as er

from .const import DOMAIN, group_member_switch_unique_id, schedule_switch_unique_id


def remove_schedule_switch(hass, config_entry_id, schedule_id=None, group_id=None):
    """Remove only the switch belonging to this integration entry."""
    registry = er.async_get(hass)
    unique_id = schedule_switch_unique_id(schedule_id, group_id)
    entity_id = registry.async_get_entity_id("switch", DOMAIN, unique_id)
    entry = registry.async_get(entity_id) if entity_id else None
    if entry is not None and entry.config_entry_id == config_entry_id:
        registry.async_remove(entity_id)


def remove_orphaned_schedule_switches(hass, config_entry_id, devices):
    """Reconcile obsolete switches from earlier deletions or interrupted reloads."""
    registry = er.async_get(hass)
    expected = {
        schedule_switch_unique_id(device.schedule_id or device.entity_id, device.group_id)
        for device in devices
    }
    expected.update(
        group_member_switch_unique_id(device.schedule_id or device.entity_id)
        for device in devices if device.group_id
    )
    for entry in er.async_entries_for_config_entry(registry, config_entry_id):
        if (
            entry.domain == "switch"
            and entry.platform == DOMAIN
            and entry.unique_id.endswith("_schedule")
            and entry.unique_id not in expected
        ):
            registry.async_remove(entry.entity_id)
