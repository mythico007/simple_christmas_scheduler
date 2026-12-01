"""Select the dashboard's schedule preview period."""

from homeassistant.components.select import SelectEntity
from homeassistant.helpers.restore_state import RestoreEntity

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([PreviewPeriodSelect()])


class PreviewPeriodSelect(RestoreEntity, SelectEntity):
    """Choose between the next actions and the next seven days."""

    _attr_has_entity_name = True
    _attr_unique_id = "preview_period"
    _attr_translation_key = "preview_period"
    _attr_icon = "mdi:calendar-range"
    _attr_options = ["next", "week"]
    _attr_current_option = "next"

    def __init__(self):
        self.entity_id = f"select.{DOMAIN}_preview_period"

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        state = await self.async_get_last_state()
        if state is not None and state.state in self._attr_options:
            self._attr_current_option = state.state

    async def async_select_option(self, option: str):
        if option in self._attr_options:
            self._attr_current_option = option
            self.async_write_ha_state()
