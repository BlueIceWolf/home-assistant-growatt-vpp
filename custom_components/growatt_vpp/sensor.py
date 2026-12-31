"""Measurements from Modbus and result of the original control step."""
from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from .entity import GrowattEntity

SENSORS = [("status", "Status", None, None), ("soc", "Ladezustand", "%", SensorDeviceClass.BATTERY),
           ("charge_w", "Ladeleistung", "W", SensorDeviceClass.POWER),
           ("discharge_w", "Entladeleistung", "W", SensorDeviceClass.POWER),
           ("dc_w", "Batterieleistung DC", "W", SensorDeviceClass.POWER),
           ("target_w", "Sollleistung", "W", SensorDeviceClass.POWER),
           ("command", "VPP Sollwert", "%", None)]


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(GrowattSensor(entry.runtime_data, entry, *item) for item in SENSORS)


class GrowattSensor(GrowattEntity, SensorEntity):
    def __init__(self, coordinator, entry, key, name, unit, device_class):
        super().__init__(coordinator, entry, key, name)
        self.key = key
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        if key == "status":
            self._attr_icon = "mdi:information-outline"
        elif key == "command":
            self._attr_icon = "mdi:gauge"
        if unit:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        value = (self.coordinator.data or {}).get(self.key)
        return value[:250] if isinstance(value, str) else value

    @property
    def extra_state_attributes(self):
        if self.key != "status":
            return None
        data = self.coordinator.data or {}
        return {key: data.get(key) for key in ("enabled", "requested_mode", "resume_pending", "mode", "ok", "recoverable", "stop_required", "control_version", "night_reason", "last_read_issue", "hardware")}
