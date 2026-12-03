"""Control ownership and standby status, not inferred from power flow."""
from homeassistant.components.binary_sensor import BinarySensorEntity
from .entity import GrowattEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(GrowattBinary(entry.runtime_data, entry, key, name) for key, name in
                       (("owned", "VPP Steuerung aktiv"), ("night_sleep", "Eigener Ruhemodus")))


class GrowattBinary(GrowattEntity, BinarySensorEntity):
    def __init__(self, coordinator, entry, key, name):
        super().__init__(coordinator, entry, key, name)
        self.key = key
        self._attr_icon = "mdi:power-sleep" if key == "night_sleep" else "mdi:battery-sync"

    @property
    def is_on(self):
        return bool((self.coordinator.data or {}).get(self.key))
