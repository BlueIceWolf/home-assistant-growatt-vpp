import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ported_safety", ROOT / "custom_components/growatt_vpp/safety.py")
safety = importlib.util.module_from_spec(spec)
spec.loader.exec_module(safety)


class SafetyTests(unittest.TestCase):
    def setUp(self):
        self.config = dict(host="inverter.invalid", port=502, unit=3, evcc_url="http://evcc.invalid:7070/api/state", device="db:2", max_charge_w=10000, max_soc=90,
                           migration_confirmed=True, legacy_automation="automation.old_growatt", legacy_enable="input_boolean.old_growatt")
        self.states = {"automation.old_growatt": "off", "input_boolean.old_growatt": "off"}

    def test_valid_config(self):
        safety.validate_config(self.config)

    def test_new_installation_needs_no_legacy_entities_or_confirmation(self):
        safety.assert_interlock({"installation_mode":"new"}, {})
        safety.assert_interlock({**self.config,"installation_mode":"new","migration_confirmed":False}, {})

    def test_new_installation_still_blocks_known_active_legacy_controls(self):
        for state in ("on","unknown","unavailable"):
            with self.subTest(state=state), self.assertRaises(ValueError):
                safety.assert_interlock({"installation_mode":"new"}, {"input_boolean.old":state})

    def test_unknown_installation_mode_is_not_a_bypass(self):
        with self.assertRaises(ValueError):
            safety.assert_interlock({"installation_mode":"unsupported"}, {})

    def test_interlock_requires_every_old_writer_disabled(self):
        for value in ("on", "unknown", "unavailable", None):
            for entity in self.states:
                with self.subTest(entity=entity, value=value), self.assertRaises(ValueError):
                    safety.assert_interlock(self.config, {**self.states, entity: value})

    def test_missing_entity_never_means_off(self):
        with self.assertRaises(ValueError):
            safety.assert_interlock(self.config, {})

    def test_no_migration_confirmation_no_writes(self):
        with self.assertRaises(ValueError):
            safety.assert_interlock({**self.config, "migration_confirmed": False}, self.states)

    def test_explicit_disabled_interlocks(self):
        safety.assert_interlock(self.config, self.states)

    def test_url_credentials_and_other_protocols_rejected(self):
        for url in ("file:///etc/passwd", "http://user:secret@evcc.invalid/api/state", "ftp://evcc.invalid/x"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                safety.validate_config({**self.config,"evcc_url":url})

    def test_invalid_limits_and_nan_rejected(self):
        for key,value in (("unit",0),("unit",1.5),("port",70000),("max_charge_w",float("nan")),("max_charge_w",10001),("max_soc",101),("min_soc",15)):
            with self.subTest(key=key,value=value), self.assertRaises(ValueError):
                safety.validate_config({**self.config,key:value})

    def test_units_are_converted(self):
        self.assertEqual(safety.sensor_watts("1.5","kW",20),1500)
        self.assertEqual(safety.sensor_watts("-500","W",0),-500)

    def test_invalid_sensors_never_become_zero(self):
        for state,unit,age in (("unavailable","W",0),("NaN","W",0),("1","Wh",0),("1","W",31),("1","W",-2)):
            with self.subTest(state=state,unit=unit,age=age), self.assertRaises(ValueError):
                safety.sensor_watts(state,unit,age)


if __name__ == "__main__":
    unittest.main()
