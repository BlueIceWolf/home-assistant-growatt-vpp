"""Pure validation, usable without Home Assistant or network access."""
import math
from urllib.parse import urlsplit


def validate_config(config, require_evcc=True):
    if config.get("installation_mode", "existing") not in ("new", "existing"):
        raise ValueError("Invalid installation mode")
    host = config.get("host", "")
    if not isinstance(host, str) or not host.strip() or any(c in host for c in "/\\\r\n\t "):
        raise ValueError("Invalid Modbus host")
    for key, low, high in (("port", 1, 65535), ("unit", 1, 247), ("max_charge_w", 100, 10000), ("max_soc", 14, 100)):
        value = config[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"Invalid {key}")
        if key in ("port", "unit") and int(value) != value:
            raise ValueError(f"Invalid {key}")
    # NightGuard's tested 9/10/13% policy is fixed. Do not expose a false reserve option.
    if config.get("min_soc", 10) != 10:
        raise ValueError("Only the commissioned 10% reserve is supported")
    if not require_evcc:
        return
    url = urlsplit(config["evcc_url"])
    if url.scheme not in ("http", "https") or not url.hostname or url.username or url.password or url.fragment:
        raise ValueError("Invalid EVCC URL; credentials in URLs are unsupported")
    if not isinstance(config.get("device"), str) or not config["device"].strip():
        raise ValueError("Invalid EVCC battery name")


def assert_interlock(config, states):
    mode = config.get("installation_mode", "existing")
    if mode == "new":
        # No missing legacy entities are required for a fresh installation.
        # If known/configured legacy controls do exist, they must remain off.
        for entity, state in states.items():
            if state is not None and state != "off":
                raise ValueError(f"Vorhandene alte Regelung nicht ausgeschaltet: {entity}")
        return
    if mode != "existing":
        raise ValueError("Unbekannte Installationsart")
    if config.get("migration_confirmed") is not True:
        raise ValueError("Migration muss zuerst abgeschlossen und bestaetigt werden")
    automation, enable = config.get("legacy_automation"), config.get("legacy_enable")
    if not automation or not automation.startswith("automation.") or not enable or not enable.startswith("input_boolean."):
        raise ValueError("Alte Automation und Freigabe muessen ausgewaehlt sein")
    for entity in (automation, enable):
        if states.get(entity) != "off":
            raise ValueError(f"Alte Regelung nicht sicher ausgeschaltet: {entity}")


def sensor_watts(state, unit, age):
    value = float(state)
    if unit not in ("W", "kW") or not math.isfinite(value) or not 0 <= age <= 30:
        raise ValueError("Leistungssensor ungueltig, veraltet oder ohne W/kW")
    return value * (1000 if unit == "kW" else 1)
