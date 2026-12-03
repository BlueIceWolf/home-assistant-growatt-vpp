"""Diagnostics without addresses, URLs, external entity IDs or raw state files."""


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    data = coordinator.data or {}
    return {"version": "0.1.0", "enabled": coordinator.enabled,
            "hardware_verified_this_session": coordinator.identity is not None,
            "migration_confirmed": coordinator.settings["migration_confirmed"],
            "result": {key: data.get(key) for key in
                       ("ok", "owned", "night_sleep", "soc", "charge_w", "discharge_w", "command", "recoverable", "stop_required")}}
