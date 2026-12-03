"""Original four operating modes."""
from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError
from .const import MODES
from .entity import GrowattEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([GrowattMode(entry.runtime_data, entry, "mode", "Betriebsart")])


class GrowattMode(GrowattEntity, SelectEntity):
    _attr_icon = "mdi:battery-sync"
    _attr_options = list(MODES)

    @property
    def current_option(self):
        return self.coordinator.mode

    async def async_select_option(self, option):
        if option not in MODES:
            raise HomeAssistantError("Unbekannte Betriebsart")
        async with self.coordinator.lock:
            self.coordinator.mode = option
        await self.coordinator.async_request_refresh()
