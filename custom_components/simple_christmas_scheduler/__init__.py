"""Simple Christmas Scheduler integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN
from .coordinator import ChristmasSchedulerCoordinator
from .storage import ChristmasSchedulerStorage

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["switch", "sensor", "select"]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: dict) -> bool:
    """Set up the integration domain."""
    hass.data.setdefault(DOMAIN, {})
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Set up a scheduler config entry."""
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    storage = ChristmasSchedulerStorage(hass)
    await storage.async_load()

    coordinator = ChristmasSchedulerCoordinator(hass, entry, storage)
    hass.data[DOMAIN][entry.entry_id] = {
        "storage": storage,
        "coordinator": coordinator,
    }

    await coordinator.async_setup()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_update_listener(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload platforms after schedule options are changed."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Unload a scheduler config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        data = hass.data[DOMAIN].pop(entry.entry_id)
        await data["coordinator"].async_shutdown()
    return unload_ok


async def async_migrate_entry(
    hass: HomeAssistant, entry: ConfigEntry
) -> bool:
    """Migrate older config entries."""
    if entry.version > 1:
        _LOGGER.error("Cannot migrate from config version %s", entry.version)
        return False
    if entry.version < 1:
        hass.config_entries.async_update_entry(entry, version=1)
    return True
