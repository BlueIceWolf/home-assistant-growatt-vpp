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
        identity = engine.read_identity(client)
        hardware = engine.hardware_details(identity)
        # VPP telemetry is shared by the documented families. Legacy AC
        # measurements are only decoded for the commissioned TL3 BH-UP pair.
        result = {"ok": True, "status": hardware['issue'] or "Beobachtung: keine Schreibfreigabe",
                  "hardware": hardware, "owned": False, "night_sleep": False, "command": 0}
        if identity['dtc'] not in engine.FAMILIES:
            return result
        try:
            soc = client.read(31217, 1, 4)[0]
            if not 0 <= soc <= 100:
                raise RuntimeError('Ungültiger Batterie-SoC')
            result.update(soc=soc, dc_w=engine.s32(client.read(31200, 2, 4)) * .1)
            if identity['dtc'] in (3725, 3601):
                raw = client.read(1009, 6, 4)
                result.update(charge_w=engine.u32(raw[2:4]) * .1, discharge_w=engine.u32(raw[:2]) * .1)
        except (OSError, RuntimeError) as exc:
            result.update(ok=False, status='Identifiziert; VPP-Batteriemesswerte nicht verfügbar: ' + str(exc))
        return result


def identify(config, root):
    import fcntl
    with (root / "growatt_vpp_state.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        snapshot = engine.read_identity(engine.Modbus(config["host"], unit=config["unit"], port=config["port"]))
        engine.validate_profile(engine.profile_for(snapshot), snapshot, mode='charge')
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
