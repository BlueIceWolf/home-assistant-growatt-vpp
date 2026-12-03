"""Diagnostics without addresses, URLs, external entity IDs or raw state files."""


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    data = coordinator.data or {}
    return {"version": "0.1.5", "enabled": coordinator.enabled,
            "hardware_verified_this_session": coordinator.identity is not None,
            "hardware": {key: (data.get('hardware') or {}).get(key) for key in
                         ('dtc', 'family', 'model', 'firmware', 'firmware_words', 'rated_bdc_w',
                          'control_verified', 'hold_verified', 'sleep_verified', 'max_charge_w')},
            "migration_confirmed": coordinator.settings["migration_confirmed"],
            "result": {key: data.get(key) for key in
                       ("ok", "owned", "night_sleep", "soc", "charge_w", "discharge_w", "command", "recoverable", "stop_required")}}
