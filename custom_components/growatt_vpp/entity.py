"""Shared native entity identity; separate IDs from legacy template entities."""
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN


class GrowattEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key, name):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self.entry_id = entry.entry_id

    @property
    def device_info(self):
        hardware = (self.coordinator.data or {}).get('hardware') or {}
        return {"identifiers": {(DOMAIN, self.entry_id)}, "name": "Growatt VPP",
                "manufacturer": "Growatt", "model": hardware.get('model', 'Growatt / noch nicht identifiziert'),
                "sw_version": hardware.get('firmware')}
