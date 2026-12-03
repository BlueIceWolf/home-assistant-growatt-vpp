"""Synchronous device operations, exclusively run in HA's executor."""
import json
from . import engine


def check_installation(config, root):
    if config.get("installation_mode", "existing") == "new" and (root / "growatt_vpp_runtime.py").exists():
        raise RuntimeError("Vorhandene Growatt-Skriptregelung gefunden; bitte deren Übernahme einrichten")
    engine.check_legacy(root)


def observe(config, root):
    import fcntl
    with (root / "growatt_vpp_state.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        client = engine.Modbus(config["host"], unit=config["unit"], port=config["port"])
        raw = client.read(1009, 6, 4)
        return {"ok": True, "status": "Beobachtung: keine Schreibfreigabe", "soc": raw[5],
                "charge_w": engine.u32(raw[2:4]) * .1, "discharge_w": engine.u32(raw[:2]) * .1,
                "dc_w": engine.s32(client.read(31200, 2, 4)) * .1,
                "owned": False, "night_sleep": False, "command": 0}


def identify(config, root):
    import fcntl
    with (root / "growatt_vpp_state.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        snapshot = engine.probe(engine.Modbus(config["host"], unit=config["unit"], port=config["port"]))
        profile = {"charge_test_passed": True, "hold_test_passed": True, "lease_expiry_passed": True,
                   "dtc": 3725, "firmware_words": [22849,12590,12288,23108,16705,8], "rated_bdc_w": 10000}
        engine.validate_profile(profile, snapshot)
        return snapshot


def owned(root):
    data = native_status(root)
    return bool(data["owned"] or data["night_sleep"])


def native_status(root):
    path = root / "growatt_vpp_native_state.json"
    if not path.exists():
        return {"owned": False, "night_sleep": False, "command": 0}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"owned": bool(data.get("owned")), "night_sleep": bool(data.get("night_sleep_owned")), "command": data.get("command", 0)}
