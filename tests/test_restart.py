"""Isolate the coordinator from HA and Modbus for restart tests."""
import ast
from pathlib import Path
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock
import asyncio
import math

path = Path(__file__).resolve().parents[1] / "custom_components/growatt_vpp/coordinator.py"
tree = ast.parse(path.read_text(encoding="utf-8"))
tree.body = [node for node in tree.body if isinstance(node, ast.ClassDef)]
ns = dict(DataUpdateCoordinator=object, MODES={"EVCC-Empfehlung": "evcc"},
          session=SimpleNamespace(identify=1, check_installation=2, owned=3),
          math=math, UpdateFailed=RuntimeError)
exec(compile(tree, str(path), "exec"), ns)
Coordinator = ns["GrowattCoordinator"]


class Restart(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        c = self.c = object.__new__(Coordinator)
        c.signature = "site"
        c.settings = {"max_charge_w": 500}
        c.root = None
        c.hass = SimpleNamespace(is_running=True)
        c.lock = asyncio.Lock()
        c.enabled = c.stopping = False
        c.resume_identity = c.resume_reason = None
        c.interlock = Mock()
        c.inputs = Mock(return_value={})
        c.executor = AsyncMock(side_effect=lambda fn, *args: {1: {"dtc": 3601}, 2: None, 3: False}[fn])
        c.execute = AsyncMock(return_value={"ok": True})
        c.async_request_refresh = AsyncMock()
        c.preferences = AsyncMock()
        self.saved = dict(signature="site", identity={"dtc": 3601},
                          mode="EVCC-Empfehlung", target=400)
        c.preferences.async_load.return_value = self.saved
        await c.restore()

    async def test_restart(self):
        c = self.c
        await c._async_update_data()
        c.execute.assert_awaited_once_with("evcc", 400, {})
        await c.async_stop()
        c.preferences.async_save.assert_not_awaited()

    async def test_manual_off(self):
        await self.c.async_disable()
        self.assertIsNone(self.c.preferences.async_save.call_args.args[0]["identity"])
        self.assertIsNone(self.c.resume_identity)

    async def test_other_device(self):
        self.c.resume_identity = {"dtc": 99}
        await self.c.resume()
        self.assertFalse(self.c.enabled)
        self.assertIsNone(self.c.resume_identity)

    async def test_sensor_wait(self):
        self.c.inputs.side_effect = ValueError("PV")
        await self.c.resume()
        self.assertFalse(self.c.enabled)
        self.c.executor.assert_not_awaited()
        self.c.inputs.side_effect = None
        await self.c.resume()
        self.assertTrue(self.c.enabled)

    async def test_stop(self):
        self.c.execute.return_value = {"stop_required": True}
        await self.c._async_update_data()
        self.assertFalse(self.c.enabled)
        self.assertIsNone(self.c.preferences.async_save.call_args.args[0]["identity"])

    async def test_interlock(self):
        self.c.interlock.side_effect = ValueError("legacy")
        await self.c.resume()
        self.c.executor.assert_not_awaited()
        self.assertFalse(self.c.enabled)
