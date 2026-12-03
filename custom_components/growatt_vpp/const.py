"""Connection defaults; hardware capabilities are selected from measured identity."""
DOMAIN = "growatt_vpp"
PLATFORMS = ["sensor", "binary_sensor", "switch", "select", "number"]
MODES = {"Eigenverbrauch": "normal", "EVCC-Empfehlung": "evcc", "Entladesperre": "hold", "Laden": "charge"}
DEFAULTS = {"port": 502, "unit": 3, "device": "db:2", "max_charge_w": 10000,
            "installation_mode": "existing",
            "min_soc": 10, "max_soc": 90, "migration_confirmed": False,
            "legacy_automation": "", "legacy_enable": "input_boolean.growatt_vpp_freigabe",
            "grid_sensor": "", "pv_sensor": ""}
