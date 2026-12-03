"""Single serialized ten-second loop, independent of enabled entities."""
import asyncio
import logging
from pathlib import Path
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util
from .const import DOMAIN, DEFAULTS, MODES
from .safety import assert_interlock, sensor_watts, validate_config
from . import engine, session

_LOGGER = logging.getLogger(__name__)


class GrowattCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        # A separate interval in __init__.py also runs when entities are disabled.
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=None)
        self.settings = {**DEFAULTS, **entry.data, **entry.options}
        validate_config(self.settings)
        self.root = Path(hass.config.path())
        self.enabled = False
        self.mode = "Eigenverbrauch"
        self.target = min(500.0, self.settings["max_charge_w"])
        self.lock = asyncio.Lock()
        self.stopping = False
        self.identity = None

    def interlock(self):
        keys = (self.settings.get("legacy_automation"), self.settings.get("legacy_enable"))
        states = {key: (state.state if (state := self.hass.states.get(key)) else None) for key in keys if key}
        assert_interlock(self.settings, states)

    def inputs(self):
        values = {}
        for key, field in (("grid_sensor", "grid"), ("pv_sensor", "pvPower")):
            entity = self.settings.get(key)
            if not entity:
                continue
            state = self.hass.states.get(entity)
            if state is None:
                raise ValueError(f"Sensor fehlt: {entity}")
            # last_reported advances on unchanged reports; last_updated does not.
            reported = getattr(state, "last_reported", state.last_updated)
            watts = sensor_watts(state.state, state.attributes.get("unit_of_measurement"), (dt_util.utcnow() - reported).total_seconds())
            if key == "pv_sensor" and watts < -100:
                raise ValueError("Ungueltige PV-Leistung")
            values[field] = {"power": watts} if field == "grid" else watts
        return values

    async def executor(self, function, *args):
        # Cancelling an asyncio wait does not stop its worker thread. Keep our
        # serialization lock until that bounded Modbus operation really ends.
        future = self.hass.async_add_executor_job(function, *args)
        try:
            return await asyncio.shield(future)
        except asyncio.CancelledError:
            await future
            raise

    async def execute(self, mode, target=0, values=None):
        await self.executor(session.check_installation, self.settings, self.root)
        result = await self.executor(engine.run, mode, target, self.settings, self.root, values)
        # A failed cleanup may retain ownership. Never display it as released merely
        # because an error result does not contain success-path telemetry.
        result.update(await self.executor(session.native_status, self.root))
        return result

    async def _async_update_data(self):
        async with self.lock:
            try:
                if self.stopping:
                    return self.data or {}
                pending = await self.executor(session.owned, self.root)
                if self.enabled or pending:
                    # Interlock failures never produce a write from the new controller.
                    self.interlock()
                    if pending and not self.enabled:
                        result = await self.execute("off")
                    else:
                        try:
                            values = self.inputs()
                        except (ValueError, TypeError) as exc:
                            self.enabled = False
                            result = await self.execute("off")
                            result.update(ok=False, status=str(exc), stop_required=True)
                        else:
                            result = await self.execute(MODES[self.mode], self.target, values)
                    if result.get("stop_required"):
                        self.enabled = False
                else:
                    result = await self.executor(session.observe, self.settings, self.root)
                result["enabled"] = self.enabled
                return result
            except Exception as exc:
                self.enabled = False
                raise UpdateFailed(str(exc)) from exc

    async def async_enable(self):
        async with self.lock:
            if self.stopping:
                raise HomeAssistantError("Integration wird beendet")
            try:
                self.interlock()
                self.identity = await self.executor(session.identify, self.settings, self.root)
                await self.executor(session.check_installation, self.settings, self.root)
            except Exception as exc:
                raise HomeAssistantError(str(exc)) from exc
            self.enabled = True
        await self.async_request_refresh()

    async def async_disable(self):
        async with self.lock:
            self.enabled = False
            if await self.executor(session.owned, self.root):
                try:
                    self.interlock()
                    result = await self.execute("off")
                    if not result.get("ok"):
                        raise HomeAssistantError(result.get("status", "Freigabe fehlgeschlagen"))
                except Exception as exc:
                    raise HomeAssistantError(str(exc)) from exc
        await self.async_request_refresh()

    async def async_stop(self):
        # Serialize with any executor operation before allowing unload/reload.
        await self.async_disable()
        async with self.lock:
            self.stopping = True
