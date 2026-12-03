"""Offline regression tests. Socket and HTTP access is forbidden by the fixture."""
import importlib.util
import io
import json
from pathlib import Path
import socket
import struct
import sys
import tempfile
import types
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ported_engine", ROOT / "custom_components/growatt_vpp/engine.py")
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)


class Client:
    host = "test-inverter.invalid"
    unit = 3
    allow_write = True
    expected_host = host
    expected_unit = unit

    def __init__(self):
        self.writes = []
        self.values = {0: 1, 30000: 3725, 30100: 0, 30155: 0, 30407: 0, 30408: 0, 30409: 0, 30410: 0, 30411: 0, 30474: 0}
        self.soc = 60
        self.charge = 0
        self.discharge = 0
        self.status = [6, 0, 0, 0, 0, 0, 0, 0, 0]

    def read(self, address, count=1, fc=3):
        if address == 9:
            return [22849,12590,12288,23108,16705,8]
        if address == 30026:
            return [1,34464]
        if address == 31000:
            return self.status
        if address == 1009:
            return [0, int(self.discharge * 10), 0, int(self.charge * 10), 4800, self.soc]
        return [self.values.get(address + i, 0) for i in range(count)]

    def write(self, address, values):
        for i, value in enumerate(values):
            self.values[address + i] = value
            self.writes.append((address + i, value))
        if address == 30409:
            self.values[30474] = values[0]

    def request(self, payload):
        fc, address, value = struct.unpack(">BHH", payload)
        assert fc == 6 and address == 0
        self.write(0, [value])
        return payload


def plan(now, action="normal", pv=0, charge_at=None):
    times = [now - 10, charge_at or now + 300]
    return {"optimizer": True, "optimizerAutomatic": "off", "batteryDischargeControl": False,
            "batteryMode": "unknown", "pvPower": pv, "grid": {"power": 0},
            "battery": {"devices": [{"name": "db:2", "suggestion": {"action": action, "charge": 500}}]},
            "evopt": {"updated": datetime.fromtimestamp(now, timezone.utc).isoformat(),
                      "details": {"batteryDetails": [{"name": "db:2"}], "timestamp": [datetime.fromtimestamp(t, timezone.utc).isoformat() for t in times]},
                      "res": {"status": "Optimal", "batteries": [{"charging_power": [0, 100 if charge_at else 0]}]},
                      "req": {"time_series": {"dt": [300, 300]}}}}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.client = Client()
        self.now = datetime.now(timezone.utc).timestamp()
        self.data = plan(self.now)
        self.config = dict(host=self.client.host, unit=3, port=1502, evcc_url="http://evcc.invalid/api/state", device="db:2", max_charge_w=10000, min_soc=10, max_soc=90)
        fake = types.SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a: None)
        patches = [patch.dict(sys.modules, {"fcntl": fake}),
                   patch.object(engine, "Modbus", return_value=self.client),
                   patch.object(engine.time, "time", side_effect=lambda: self.now),
                   patch.object(socket, "create_connection", side_effect=AssertionError("Real network forbidden")),
                   patch.object(engine, "urlopen", side_effect=lambda *a, **k: io.BytesIO(json.dumps(self.data).encode()))]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def run_step(self, mode="evcc", target=0):
        return engine.run(mode, target, self.config, self.root)

    def saved(self):
        return json.loads((self.root / "growatt_vpp_native_state.json").read_text())

    def asleep(self):
        self.client.values[0] = 0
        (self.root / "growatt_vpp_native_state.json").write_text(json.dumps({"night_sleep_owned": True, "owned": False, "night_last_seen": self.now, "control_last_seen": self.now}))

    def test_native_consumption_performs_no_writes(self):
        with patch.object(engine, "urlopen", side_effect=AssertionError("HTTP not needed")):
            self.assertTrue(self.run_step("normal")["ok"])
        self.assertEqual(self.client.writes, [])

    def test_sph_charge_cannot_exceed_commissioned_500w(self):
        self.client.values[30000] = 3601
        result = self.run_step('charge', 9000)
        self.assertTrue(result['ok'], result)
        self.assertEqual(result['target_w'], 500)
        self.assertEqual(self.client.values[30409], 5)
        self.client.charge = 400
        self.now += 20
        self.assertTrue(self.run_step('charge', 9000)['ok'])
        self.assertLessEqual(self.client.values[30409], 5)

    def test_sph_evcc_reserve_can_sleep_after_hardware_commissioning(self):
        self.client.values[30000] = 3601
        self.client.soc = 10
        result = self.run_step()
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['night_sleep'])
        self.assertEqual(self.client.writes, [(0, 0)])

    def test_sph_nine_to_thirteen_reserve_recovery_and_resleep(self):
        self.client.values[30000] = 3601
        self.asleep()
        self.client.soc = 9
        self.assertFalse(self.run_step()['night_sleep'])
        self.assertEqual(self.client.writes, [(0, 1)])
        self.now += 10
        self.client.soc = 12
        self.assertFalse(self.run_step()['night_sleep'])
        self.now += 10
        self.client.soc = 13
        self.client.charge = 150
        self.assertFalse(self.run_step()['night_sleep'])
        self.now += 200
        self.client.charge = 0
        self.assertTrue(self.run_step()['night_sleep'])
        self.assertEqual(self.client.writes[-1], (0, 0))

    def test_sph_ready_state_five_finishes_waking(self):
        self.client.values[30000] = 3601
        self.asleep()
        self.client.soc = 9
        self.run_step()
        self.now += 10
        self.client.status[0] = 5
        self.run_step()
        self.assertNotIn('night_waking_since', self.saved())

    def test_sph_manual_hold_is_rejected_without_writes(self):
        self.client.values[30000] = 3601
        result = self.run_step('hold')
        self.assertFalse(result['ok'])
        self.assertEqual(self.client.writes, [])

    def test_sph_reaching_charge_ceiling_releases_instead_of_entering_hold(self):
        self.client.values[30000] = 3601
        self.assertTrue(self.run_step('charge', 500)['ok'])
        self.now += 10
        self.client.soc = self.config['max_soc']
        result = self.run_step('charge', 500)
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['owned'])
        self.assertEqual(self.client.values[30100], 0)
        self.assertEqual([self.client.values[a] for a in range(30407, 30411)], [0, 0, 0, 0])
        self.assertIn('Ladegrenze', result['status'])

    def test_sph_zero_charge_request_releases_existing_control(self):
        self.client.values[30000] = 3601
        self.run_step('charge', 500)
        self.now += 10
        result = self.run_step('charge', 0)
        self.assertTrue(result['ok'], result)
        self.assertFalse(result['owned'])
        self.assertEqual(self.client.values[30407], 0)
        self.assertIn('kein Ladeauftrag', result['status'])

    def test_sph_charge_at_ceiling_starts_no_control(self):
        self.client.values[30000] = 3601
        self.client.soc = self.config['max_soc']
        result = self.run_step('charge', 500)
        self.assertTrue(result['ok'], result)
        self.assertEqual(self.client.writes, [])

    def test_uncommissioned_family_cannot_write_from_runtime(self):
        self.client.values[30000] = 5400
        result = self.run_step('charge', 500)
        self.assertFalse(result['ok'])
        self.assertFalse(result['hardware']['control_verified'])
        self.assertEqual(self.client.writes, [])

    def test_hold_preserves_energy_at_high_soc(self):
        self.data = plan(self.now, "hold")
        self.assertTrue(self.run_step()["night_sleep"])
        self.assertEqual(self.client.writes, [(0, 0)])
        self.assertEqual(self.saved()["standby_kind"], "hold")

    def test_normal_wakes_reserved_energy(self):
        self.data = plan(self.now, "hold")
        self.run_step()
        self.now += 10
        self.data = plan(self.now, "normal")
        self.run_step()
        self.assertEqual(self.client.writes, [(0,0), (0,1)])

    def test_pv_wakes_and_releases_hold(self):
        self.asleep()
        self.data = plan(self.now, "hold", pv=500)
        result = self.run_step()
        self.assertIn("PV-Laden freigegeben", result["status"])
        self.assertEqual(self.client.writes, [(0,1)])

    def test_minimum_reserve_sleeps(self):
        self.client.soc = 10
        self.assertTrue(self.run_step()["night_sleep"])

    def test_nine_percent_wakes_for_native_protection(self):
        self.asleep()
        self.client.soc = 9
        self.assertIn("Reserve-Nachladung", self.run_step()["status"])
        self.assertEqual(self.client.writes, [(0,1)])

    def test_imminent_charge_wakes_early(self):
        self.asleep()
        self.data = plan(self.now, "hold", charge_at=self.now+80)
        result = self.run_step()
        self.assertEqual(self.client.writes[0], (0,1))
        self.assertFalse(result["night_sleep"])

    def test_off_wakes_without_evcc(self):
        self.asleep()
        with patch.object(engine, "urlopen", side_effect=AssertionError("HTTP not needed")):
            self.assertTrue(self.run_step("off")["ok"])
        self.assertEqual(self.client.writes, [(0,1)])

    def test_recoverable_timeout_wakes_without_latching(self):
        self.asleep()
        with patch.object(engine, "urlopen", side_effect=TimeoutError("EVCC unavailable")):
            result = self.run_step()
        self.assertTrue(result["recoverable"])
        self.assertFalse(result["stop_required"])
        self.assertNotIn("fault", self.saved())
        self.assertEqual(self.client.writes, [(0,1)])

    def test_restart_recovery_waits_for_evcc(self):
        self.asleep()
        self.now += 90
        with patch.object(engine, "urlopen", side_effect=TimeoutError("starting")):
            self.assertIn("Wiederanlauf", self.run_step()["status"])
        self.assertEqual(self.client.writes, [(0,1)])

    def test_competing_evcc_writer_latches_fault(self):
        self.data["optimizerAutomatic"] = "battery"
        self.assertTrue(self.run_step()["stop_required"])
        self.assertIn("fault", self.saved())

    def test_stale_plan_is_recoverable_and_cannot_start(self):
        self.data = plan(self.now-1300, "charge")
        self.assertTrue(self.run_step()["recoverable"])
        self.assertEqual(self.client.writes, [])

    def test_legacy_ownership_blocks_before_any_io(self):
        for key in ("owned", "night_sleep_owned"):
            (self.root / "growatt_vpp_state.json").write_text(json.dumps({key: True}))
            with self.assertRaises(RuntimeError):
                self.run_step("charge", 500)
        self.assertEqual(self.client.writes, [])

    def test_charge_starts_with_bounded_ramp_and_two_minute_lease(self):
        result = self.run_step("charge", 3000)
        self.assertTrue(result["ok"], result)
        self.assertEqual(self.client.values[30409], 5)
        self.assertEqual(self.client.values[30408], 2)
        self.assertEqual(self.client.values[30100], 1)

    def test_high_battery_power_waits_without_takeover(self):
        self.client.discharge = 2500
        result = self.run_step("charge", 3000)
        self.assertIn("warte", result["status"])
        self.assertEqual(self.client.writes, [])

    def test_firmware_mismatch_never_enables(self):
        original = self.client.read
        self.client.read = lambda a, n=1, fc=3: [0]*n if a == 9 else original(a,n,fc)
        self.assertTrue(self.run_step("charge", 3000)["stop_required"])
        self.assertEqual(self.client.writes, [])

    def test_foreign_register_change_triggers_release(self):
        self.run_step("charge", 3000)
        self.client.values[30409] = 25
        self.now += 10
        self.assertTrue(self.run_step("charge", 3000)["stop_required"])
        self.assertEqual(self.client.values[30100], 0)

    def test_lease_is_renewed_even_when_value_unchanged(self):
        self.run_step("charge", 500)
        self.client.charge = 500
        self.client.writes.clear()
        self.now += 30
        self.assertTrue(self.run_step("charge", 500)["ok"])
        self.assertIn((30408, 2), self.client.writes)
        self.assertIn((30407, 1), self.client.writes)

    def test_tiny_solver_residual_is_zero(self):
        self.data["evopt"]["res"]["batteries"][0]["charging_power"][0] = -1.5933142e-12
        self.assertIsNone(engine.next_charge_time(self.data, "db:2", self.now))

    def test_real_negative_energy_is_rejected(self):
        self.data["evopt"]["res"]["batteries"][0]["charging_power"][0] = -.01
        with self.assertRaises(ValueError):
            engine.next_charge_time(self.data, "db:2", self.now)


class ProtocolTests(unittest.TestCase):
    def test_default_client_cannot_write(self):
        with self.assertRaises(RuntimeError):
            engine.Modbus("unused").write(30409, [5])

    def test_write_allowlist_and_limits(self):
        client = engine.Modbus("unused", allow_write=True)
        for address, value in [(0,0),(1092,1),(30409,101),(30408,1441),(30100,2)]:
            with self.subTest(address=address), self.assertRaises(ValueError):
                client.write(address,[value])

    def test_fc6_acknowledgement_and_readback(self):
        client = engine.Modbus("unused", allow_write=True)
        client.request = lambda pdu: pdu
        client.read = lambda *a: [5]
        client.write(30409,[5])
        client.read = lambda *a: [0]
        with self.assertRaises(RuntimeError):
            client.write(30409,[5])

    def test_partial_frames_are_assembled(self):
        sock = types.SimpleNamespace(recv=lambda count: parts.pop(0))
        parts = [b'a', b'bc']
        self.assertEqual(engine.Modbus.receive(sock,3), b'abc')

    def test_truncated_frame_is_rejected(self):
        with self.assertRaises(ConnectionError):
            engine.Modbus.receive(types.SimpleNamespace(recv=lambda count:b''),3)


if __name__ == "__main__":
    unittest.main()
