"""Manual charge target, with the original 10 kW hard ceiling."""
import math
from homeassistant.components.number import NumberEntity, NumberDeviceClass, NumberMode
from homeassistant.exceptions import HomeAssistantError
from .entity import GrowattEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([GrowattTarget(entry.runtime_data, entry, "target", "Ladeziel")])


class GrowattTarget(GrowattEntity, NumberEntity):
    _attr_icon = "mdi:battery-charging"
    _attr_native_min_value = 0
    _attr_native_step = 100
    _attr_native_unit_of_measurement = "W"
    _attr_device_class = NumberDeviceClass.POWER
    _attr_mode = NumberMode.BOX

    @property
    def native_max_value(self):
        return self.coordinator.settings["max_charge_w"]

    @property
    def native_value(self):
        return self.coordinator.target

    async def async_set_native_value(self, value):
        if not math.isfinite(value) or not 0 <= value <= self.native_max_value:
            raise HomeAssistantError("Ladeziel ausserhalb der erlaubten Grenze")
        async with self.coordinator.lock:
            self.coordinator.target = value
        await self.coordinator.async_request_refresh()
