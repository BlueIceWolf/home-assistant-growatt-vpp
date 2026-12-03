"""Exercise native HA 2026.12 flows, coordinator, interlocks and entities offline."""
import asyncio
from pathlib import Path
import sys
import tempfile
from types import MappingProxyType
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from homeassistant.core import HomeAssistant
from homeassistant.config_entries import ConfigEntry
from custom_components.growatt_vpp import config_flow, coordinator as module
from custom_components.growatt_vpp.const import DEFAULTS
from custom_components.growatt_vpp.number import GrowattTarget
from custom_components.growatt_vpp.select import GrowattMode
from custom_components.growatt_vpp.switch import GrowattEnable
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed


class HATests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.hass = HomeAssistant(self.tmp.name)
        self.hass.config.config_dir = self.tmp.name
        data = dict(host="inverter.invalid", port=502, unit=3, evcc_url="http://evcc.invalid/api/state", device="db:2")
        self.entry = ConfigEntry(data=data, domain="growatt_vpp", title="Test", version=1, minor_version=1,
                                 options={}, source="user", unique_id=None, discovery_keys=MappingProxyType({}), subentries_data=[])
        self.coordinator = module.GrowattCoordinator(self.hass, self.entry)
        self.c = self.coordinator
        self.network = patch("socket.create_connection", side_effect=AssertionError("Real network forbidden"))
        self.network.start()
        self.addCleanup(self.network.stop)
        self.c.async_request_refresh = AsyncMock()
        self.api = patch.object(config_flow, "async_load_batteries", AsyncMock(return_value={"db:2":"Test battery"}))
        self.discovery = patch.object(config_flow, "async_find_evcc", AsyncMock(return_value=[]))
        self.api.start()
        self.discovery.start()
        self.addCleanup(self.api.stop)
        self.addCleanup(self.discovery.stop)

    def migrated(self):
        self.c.settings.update(migration_confirmed=True, legacy_automation="automation.old", legacy_enable="input_boolean.old")
        self.hass.states.async_set("automation.old", "off")
        self.hass.states.async_set("input_boolean.old", "off")

    async def test_config_form_and_create(self):
        flow = config_flow.GrowattFlow()
        flow.hass = self.hass
        flow.context = {"source": "user"}
        with patch.object(flow, "_async_current_entries", return_value=[]):
            form = await flow.async_step_user()
            self.assertEqual(form["type"], "form")
            self.assertEqual(form["step_id"], "user")
            result = await flow.async_step_user(dict(self.entry.data))
            self.assertEqual(result["type"], "create_entry")
            self.assertNotIn("migration_confirmed", result["data"])
            self.assertEqual(result["data"]["installation_mode"], "new")
            self.assertNotIn("legacy_automation", form["data_schema"].schema)

    async def test_invalid_config_stays_in_form(self):
        flow = config_flow.GrowattFlow()
        flow.hass = self.hass
        with patch.object(flow, "_async_current_entries", return_value=[]):
            result = await flow.async_step_user({**self.entry.data, "unit": 0})
        self.assertEqual(result["errors"], {"base": "invalid_config"})

    def flow(self):
        flow = config_flow.GrowattFlow()
        flow.hass = self.hass
        flow.context = {"source":"user"}
        flow._async_current_entries = lambda: []
        return flow

    async def test_single_evcc_and_battery_are_detected_without_ids(self):
        flow = self.flow()
        data = {key:value for key,value in self.entry.data.items() if key not in ("evcc_url","device")}
        with patch.object(config_flow,"async_find_evcc",AsyncMock(return_value=[{"url":"http://detected.invalid:7070/api/state","batteries":{"actual-battery":"Growatt"}}])):
            result = await flow.async_step_user(data)
        self.assertEqual(result["type"],"create_entry")
        self.assertEqual(result["data"]["device"],"actual-battery")
        self.assertEqual(result["data"]["evcc_url"],"http://detected.invalid:7070/api/state")

    async def test_multiple_instances_require_selection(self):
        flow = self.flow()
        data = {key:value for key,value in self.entry.data.items() if key not in ("evcc_url","device")}
        instances = [{"url":"http://first.invalid:7070/api/state","batteries":{"first":"First"}},
                     {"url":"http://second.invalid:7070/api/state","batteries":{"second":"Second"}}]
        with patch.object(config_flow,"async_find_evcc",AsyncMock(return_value=instances)):
            result = await flow.async_step_user(data)
        self.assertEqual(result["step_id"],"evcc")
        result = await flow.async_step_evcc({"instance":instances[1]["url"],"evcc_url":"http://stale-manual.invalid"})
        self.assertEqual(result["data"]["device"],"second")

    async def test_multiple_batteries_are_not_guessed(self):
        flow = self.flow()
        with patch.object(config_flow,"async_load_batteries",AsyncMock(return_value={"one":"First","two":"Second"})):
            result = await flow.async_step_user(dict(self.entry.data))
        self.assertEqual(result["step_id"],"battery")
        bad = await flow.async_step_battery({"device":"missing"})
        self.assertEqual(bad["errors"]["base"],"invalid_battery")
        result = await flow.async_step_battery({"device":"two"})
        self.assertEqual(result["data"]["device"],"two")

    async def test_no_discovery_keeps_manual_address_available(self):
        flow = self.flow()
        data = {key:value for key,value in self.entry.data.items() if key not in ("evcc_url","device")}
        result = await flow.async_step_user(data)
        self.assertEqual(result["step_id"],"evcc")
        self.assertEqual(result["errors"]["base"],"no_evcc")
        result = await flow.async_step_evcc({"evcc_url":"manual.invalid:7070"})
        self.assertEqual(result["data"]["evcc_url"],"http://manual.invalid:7070/api/state")

    async def test_bad_manual_endpoint_stays_in_evcc_step(self):
        flow = self.flow()
        with patch.object(config_flow,"async_load_batteries",AsyncMock(side_effect=config_flow.EvccDiscoveryError("no_batteries"))):
            result = await flow.async_step_user(dict(self.entry.data))
        self.assertEqual(result["step_id"],"evcc")
        self.assertEqual(result["errors"]["base"],"no_batteries")

    async def test_existing_installation_discovers_evcc_before_legacy_step(self):
        flow = self.flow()
        data = {key:value for key,value in self.entry.data.items() if key not in ("evcc_url","device")}
        with patch.object(config_flow,"async_find_evcc",AsyncMock(return_value=[{"url":"http://detected.invalid/api/state","batteries":{"actual":"Battery"}}])):
            result = await flow.async_step_user({**data,"installation_mode":"existing"})
        self.assertEqual(result["step_id"],"legacy")
        self.assertEqual(flow._pending["device"],"actual")

    async def test_options_can_rediscover_evcc(self):
        flow = config_flow.GrowattOptions()
        flow.hass = self.hass
        with patch.object(config_flow.GrowattOptions,"config_entry",property(lambda s:self.entry)), patch.object(config_flow,"async_find_evcc",AsyncMock(return_value=[{"url":"http://new.invalid/api/state","batteries":{"new-device":"Battery"}}])):
            result = await flow.async_step_init({**DEFAULTS,**self.entry.data,"installation_mode":"new","evcc_url":""})
        self.assertEqual(result["type"],"create_entry")
        self.assertEqual(result["data"]["device"],"new-device")

    async def test_single_instance(self):
        flow = config_flow.GrowattFlow()
        flow.hass = self.hass
        with patch.object(flow, "_async_current_entries", return_value=[self.entry]):
            self.assertEqual((await flow.async_step_user())["reason"], "single_instance_allowed")

    async def test_options_form_and_validation(self):
        flow = config_flow.GrowattOptions()
        flow.hass = self.hass
        with patch.object(config_flow.GrowattOptions, "config_entry", property(lambda s: self.entry)):
            self.assertEqual((await flow.async_step_init())["step_id"], "init")
            result = await flow.async_step_init({**DEFAULTS, **self.entry.data})
            self.assertEqual(result["step_id"], "legacy")
            result = await flow.async_step_legacy({"migration_confirmed":True})
            self.assertEqual(result["errors"]["base"], "invalid_legacy")
            result = await flow.async_step_legacy({"legacy_automation":"automation.old", "legacy_enable":"input_boolean.old", "migration_confirmed":True})
            self.assertEqual(result["type"], "create_entry")

    async def test_new_options_skip_legacy_form_and_clear_old_choices(self):
        flow = config_flow.GrowattOptions()
        flow.hass = self.hass
        with patch.object(config_flow.GrowattOptions, "config_entry", property(lambda s:self.entry)):
            result = await flow.async_step_init({**DEFAULTS, **self.entry.data,"installation_mode":"new"})
        self.assertEqual(result["type"],"create_entry")
        self.assertNotIn("legacy_enable",result["data"])
        self.assertNotIn("migration_confirmed",result["data"])

    async def test_existing_setup_has_separate_legacy_step(self):
        flow = config_flow.GrowattFlow()
        flow.hass = self.hass
        flow.context = {"source":"user"}
        with patch.object(flow, "_async_current_entries", return_value=[]):
            result = await flow.async_step_user({**self.entry.data,"installation_mode":"existing"})
            self.assertEqual(result["step_id"],"legacy")
            result = await flow.async_step_legacy({"legacy_automation":"automation.old","legacy_enable":"input_boolean.old","migration_confirmed":False})
        self.assertEqual(result["type"],"create_entry")
        self.assertFalse(result["data"]["migration_confirmed"])

    async def test_new_installation_can_enable_after_hardware_check(self):
        self.c.settings["installation_mode"] = "new"
        with patch.object(module.session, "identify", return_value={"dtc":3725}):
            await self.c.async_enable()
        self.assertTrue(self.c.enabled)

    async def test_new_installation_still_rejects_wrong_firmware(self):
        self.c.settings["installation_mode"] = "new"
        with patch.object(module.session,"identify",side_effect=RuntimeError("firmware mismatch")), self.assertRaises(HomeAssistantError):
            await self.c.async_enable()
        self.assertFalse(self.c.enabled)

    async def test_new_installation_rejects_existing_runtime_file(self):
        self.c.settings["installation_mode"] = "new"
        (self.c.root / "growatt_vpp_runtime.py").write_text("# legacy runtime")
        with patch.object(module.session,"identify",return_value={"dtc":3725}), self.assertRaises(HomeAssistantError):
            await self.c.async_enable()
        self.assertFalse(self.c.enabled)

    async def test_new_installation_rejects_legacy_ownership_before_writes(self):
        import json
        self.c.settings["installation_mode"] = "new"
        (self.c.root / "growatt_vpp_state.json").write_text(json.dumps({"owned":True}))
        with patch.object(module.engine,"run") as run, self.assertRaises(RuntimeError):
            await self.c.execute("charge",500)
        run.assert_not_called()

    async def test_old_entries_do_not_automatically_become_new_installations(self):
        self.assertEqual(self.c.settings["installation_mode"],"existing")
        with self.assertRaises(HomeAssistantError):
            await self.c.async_enable()

    async def test_installation_only_observes(self):
        with patch.object(module.session, "observe", return_value={"ok": True, "soc": 50}) as observe, patch.object(module.engine, "run") as run:
            data = await self.c._async_update_data()
        self.assertFalse(data["enabled"])
        observe.assert_called_once()
        run.assert_not_called()

    async def test_enable_requires_migration(self):
        with patch.object(module.session, "identify") as identify, self.assertRaises(HomeAssistantError):
            await self.c.async_enable()
        self.assertFalse(self.c.enabled)
        identify.assert_not_called()

    async def test_enable_validates_hardware_after_interlocks(self):
        self.migrated()
        with patch.object(module.session, "identify", return_value={"dtc":3725}), patch.object(module.engine, "check_legacy"):
            await self.c.async_enable()
        self.assertTrue(self.c.enabled)

    async def test_hardware_mismatch_does_not_enable(self):
        self.migrated()
        with patch.object(module.session, "identify", side_effect=RuntimeError("firmware mismatch")), self.assertRaises(HomeAssistantError):
            await self.c.async_enable()
        self.assertFalse(self.c.enabled)

    async def test_competing_automation_blocks_cycle_before_run(self):
        self.migrated()
        self.c.enabled = True
        self.hass.states.async_set("automation.old", "on")
        with patch.object(module.engine, "run") as run, self.assertRaises(UpdateFailed):
            await self.c._async_update_data()
        run.assert_not_called()
        self.assertFalse(self.c.enabled)

    async def test_stale_selected_sensor_cleans_up_and_disables(self):
        self.migrated()
        self.c.enabled = True
        self.c.settings["grid_sensor"] = "sensor.missing"
        self.c.execute = AsyncMock(return_value={"ok":True})
        data = await self.c._async_update_data()
        self.assertFalse(self.c.enabled)
        self.assertTrue(data["stop_required"])
        self.c.execute.assert_awaited_once_with("off")

    async def test_pending_native_ownership_is_released_without_reenable(self):
        self.migrated()
        self.c.execute = AsyncMock(return_value={"ok":True})
        with patch.object(module.session, "owned", return_value=True):
            await self.c._async_update_data()
        self.c.execute.assert_awaited_once_with("off")
        self.assertFalse(self.c.enabled)

    async def test_shutdown_waits_for_inflight_cycle(self):
        self.migrated()
        await self.c.lock.acquire()
        task = asyncio.create_task(self.c.async_stop())
        await asyncio.sleep(0)
        self.assertFalse(task.done())
        self.c.lock.release()
        await task
        self.assertTrue(self.c.stopping)

    async def test_cleanup_error_reports_retained_ownership(self):
        with patch.object(module.engine, "run", return_value={"ok":False,"status":"offline"}), patch.object(module.session, "native_status", return_value={"owned":True,"night_sleep":True,"command":5}):
            data = await self.c.execute("off")
        self.assertTrue(data["owned"])
        self.assertTrue(data["night_sleep"])

    async def test_cancellation_keeps_lock_until_worker_finished(self):
        future = asyncio.get_running_loop().create_future()
        with patch.object(self.hass, "async_add_executor_job", return_value=future):
            task = asyncio.create_task(self.c._async_update_data())
            await asyncio.sleep(0)
            self.assertTrue(self.c.lock.locked())
            task.cancel()
            await asyncio.sleep(0)
            self.assertFalse(task.done())
            self.assertTrue(self.c.lock.locked())
            self.assertFalse(future.cancelled())
            future.set_result(False)
            with self.assertRaises(asyncio.CancelledError):
                await task
        self.assertFalse(self.c.lock.locked())

    async def test_native_setup_and_unload_register_and_remove_platforms(self):
        from types import SimpleNamespace
        import custom_components.growatt_vpp as integration
        manager = SimpleNamespace(async_forward_entry_setups=AsyncMock(), async_unload_platforms=AsyncMock(return_value=True))
        self.c.async_config_entry_first_refresh = AsyncMock()
        with patch.object(self.hass, "config_entries", manager, create=True), patch.object(integration, "GrowattCoordinator", return_value=self.c):
            self.assertTrue(await integration.async_setup_entry(self.hass, self.entry))
            self.assertIs(self.entry.runtime_data, self.c)
            manager.async_forward_entry_setups.assert_awaited_once()
            self.assertTrue(await integration.async_unload_entry(self.hass, self.entry))
            manager.async_unload_platforms.assert_awaited_once()
        await self.entry._async_process_on_unload(self.hass)

    async def test_entity_controls_and_limits(self):
        target = GrowattTarget(self.c, self.entry, "target", "Target")
        mode = GrowattMode(self.c, self.entry, "mode", "Mode")
        switch = GrowattEnable(self.c, self.entry, "enable", "Enable")
        await target.async_set_native_value(1200)
        await mode.async_select_option("Laden")
        self.assertEqual(self.c.target, 1200)
        self.assertEqual(self.c.mode, "Laden")
        self.assertFalse(switch.is_on)
        for value in (float("nan"), 10001, -1):
            with self.assertRaises(HomeAssistantError):
                await target.async_set_native_value(value)
        with self.assertRaises(HomeAssistantError):
            await mode.async_select_option("Invented")


if __name__ == "__main__":
    unittest.main()
