"""Explicit enable, never restored automatically after HA restart."""
from homeassistant.components.switch import SwitchEntity
from .entity import GrowattEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([GrowattEnable(entry.runtime_data, entry, "enable", "Regelung freigeben")])


class GrowattEnable(GrowattEntity, SwitchEntity):
    _attr_icon = "mdi:shield-check-outline"
    @property
    def is_on(self):
        return self.coordinator.enabled

    # Keep manual cleanup reachable while measurements are unavailable.
    @property
    def available(self):
        return not self.coordinator.stopping

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_enable()

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_disable()
