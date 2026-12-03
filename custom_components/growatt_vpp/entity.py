"""Shared native entity identity; separate IDs from legacy template entities."""
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .const import DOMAIN


class GrowattEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, entry, key, name):
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_name = name
        self._attr_device_info = {"identifiers": {(DOMAIN, entry.entry_id)}, "name": "Growatt SPA VPP",
                                  "manufacturer": "Growatt", "model": "SPA 10000TL3 BH-UP"}
