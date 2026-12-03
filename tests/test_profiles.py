"""Family recognition must never turn protocol coverage into write permission."""
import sys
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from custom_components.growatt_vpp import engine, session


class Client:
    def __init__(self, dtc=3601, rating=100000, firmware=None):
        self.dtc, self.rating = dtc, rating
        self.firmware = firmware or engine.TESTED_FIRMWARE.copy()
        self.calls = []

    def read(self, address, count=1, fc=3):
        self.calls.append((address, count, fc))
        return {30000: [self.dtc], 9: self.firmware,
                30026: [self.rating >> 16, self.rating & 65535],
                31217: [9], 31200: [65535, 64511],
                1009: [0, 0, 0, 0, 5129, 9]}[address]


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.network = patch('socket.create_connection', side_effect=AssertionError('No live network'))
        self.network.start()
        self.addCleanup(self.network.stop)

    def test_all_documented_dtc_families_are_recognized_but_not_implicitly_enabled(self):
        for dtc, family in engine.FAMILIES.items():
            with self.subTest(dtc=dtc):
                identity = engine.read_identity(Client(dtc))
                info = engine.hardware_details(identity)
                self.assertEqual(info['family'], family)
                self.assertEqual(info['control_verified'], dtc in (3725, 3601))
                self.assertEqual(info['sleep_verified'], dtc in (3725, 3601))

    def test_sph_charge_is_limited_sleep_approved_and_hold_still_gated(self):
        identity = engine.read_identity(Client())
        profile = engine.profile_for(identity)
        engine.validate_profile(profile, identity, mode='charge')
        self.assertEqual(profile['max_charge_w'], 500)
        self.assertTrue(profile['sleep_test_passed'])
        with self.assertRaisesRegex(RuntimeError, 'Entladesperre'):
            engine.validate_profile(profile, identity, mode='hold')

    def test_changed_firmware_cannot_reuse_same_family_approval(self):
        identity = engine.read_identity(Client(firmware=[1, 2, 3, 4, 5, 6]))
        self.assertFalse(engine.hardware_details(identity)['control_verified'])
        with self.assertRaisesRegex(RuntimeError, 'Firmware'):
            engine.validate_profile(engine.profile_for(identity), identity, mode='charge')

    def test_different_power_rating_is_not_approved(self):
        info = engine.hardware_details(engine.read_identity(Client(rating=60000)))
        self.assertFalse(info['control_verified'])
        self.assertIn('6000', info['issue'])

    def test_unknown_dtc_is_explicitly_named_and_read_only(self):
        info = engine.hardware_details(engine.read_identity(Client(dtc=9999)))
        self.assertIn('9999', info['model'])
        self.assertFalse(info['control_verified'])

    def test_non_tl3_family_uses_vpp_telemetry_and_never_legacy_layout(self):
        client = Client(dtc=5100)
        fcntl = SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a: None)
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {'fcntl': fcntl}), patch.object(engine, 'Modbus', return_value=client):
            result = session.observe({'host': 'unused', 'unit': 3, 'port': 502}, Path(directory))
        self.assertEqual(result['soc'], 9)
        self.assertAlmostEqual(result['dc_w'], -102.5)
        self.assertNotIn((1009, 6, 4), client.calls)
        self.assertNotIn('charge_w', result)
        self.assertFalse(result['hardware']['control_verified'])

    def test_unavailable_vpp_preserves_identification_for_diagnostics(self):
        client = Client(dtc=5100)
        original = client.read
        def read(address, count=1, fc=3):
            if address == 31217:
                raise RuntimeError('Modbus exception')
            return original(address, count, fc)
        client.read = read
        fcntl = SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a: None)
        with tempfile.TemporaryDirectory() as directory, patch.dict(sys.modules, {'fcntl': fcntl}), patch.object(engine, 'Modbus', return_value=client):
            result = session.observe({'host': 'unused', 'unit': 3, 'port': 502}, Path(directory))
        self.assertEqual(result['hardware']['dtc'], 5100)
        self.assertFalse(result['ok'])

    def test_switching_owned_charge_to_unvalidated_hold_does_not_write(self):
        client = SimpleNamespace(write=lambda *a: self.fail('Unexpected write'))
        profile = engine.profile_for(engine.read_identity(Client()))
        controller = engine.Controller(client, {'owned': True}, lambda s: None,
                                       {'max_charge_w': 500, 'min_soc': 10, 'max_soc': 90}, profile)
        with self.assertRaisesRegex(RuntimeError, 'Entladesperre'):
            controller.step('hold', 0, {'soc': 50, 'charge_w': 0, 'discharge_w': 0})


if __name__ == '__main__':
    unittest.main()
