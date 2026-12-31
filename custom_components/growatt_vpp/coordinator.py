"""Single serialized ten-second loop, independent of enabled entities."""
import asyncio
import logging
import hashlib
import json
import math
from homeassistant.helpers.storage import Store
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
        self.preferences = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.preferences")
        config = json.dumps(self.settings, sort_keys=True).encode()
        self.signature = hashlib.sha256(config).hexdigest()
        self.resume_identity = None
        self.resume_reason = None

    async def save(self, enabled=None):
        active = self.enabled if enabled is None else enabled
        await self.preferences.async_save({
            "mode": self.mode, "target": self.target,
            "signature": self.signature,
            "identity": self.identity if active else None,
        })

    async def restore(self):
        saved = await self.preferences.async_load()
        if not saved:
            return
        if not isinstance(saved, dict) or saved.get("signature") != self.signature:
            await self.save(False)
            self.resume_reason = "Konfiguration geändert. Bitte erneut freigeben."
            return
        mode, target = saved.get("mode"), saved.get("target")
        if (not isinstance(mode, str) or mode not in MODES
                or type(target) not in (int, float) or not math.isfinite(target)
                or not 0 <= target <= self.settings["max_charge_w"]):
            self.resume_reason = "Ungültige Einstellungen. Bitte erneut freigeben."
            return
        self.mode, self.target = mode, target
        self.resume_identity = saved.get("identity")

    async def change(self, *, mode=None, target=None):
        async with self.lock:
            if self.stopping:
                raise HomeAssistantError("Integration wird beendet")
            previous = self.mode, self.target
            if mode is not None:
                self.mode = mode
            if target is not None:
                self.target = target
            try:
                await self.save()
            except Exception:
                self.mode, self.target = previous
                raise
            self.resume_identity = None
        await self.async_request_refresh()

    async def resume(self):
        # Called under the same lock as explicit changes and shutdown.
        try:
            self.interlock()
            self.inputs()
            snapshot = await self.executor(session.identify, self.settings, self.root)
            if snapshot != self.resume_identity:
                self.resume_identity = None
                self.resume_reason = "Geräteprofil geändert. Bitte erneut freigeben."
                await self.save(False)
                return
            await self.executor(session.check_installation, self.settings, self.root)
        except Exception as exc:
            self.resume_reason = f"Wiederanlauf wartet: {exc}"
            return
        self.identity = snapshot
        self.resume_identity = self.resume_reason = None
        self.enabled = True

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
                if self.resume_identity and self.hass.is_running and not pending:
                    await self.resume()
                was_enabled = self.enabled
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
                if was_enabled and not self.enabled:
                    self.resume_reason = result.get("status", "Regelung angehalten")
                    await self.save(False)
                if self.resume_reason and not self.enabled and not pending:
                    result["status"] = self.resume_reason
                result["requested_mode"] = self.mode
                result["resume_pending"] = bool(self.resume_identity)
                result["enabled"] = self.enabled
                return result
            except Exception as exc:
                if self.enabled:
                    self.enabled = False
                    await self.save(False)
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
            await self.save(True)
            self.resume_identity = self.resume_reason = None
            self.enabled = True
        await self.async_request_refresh()

    async def async_disable(self, *, shutdown=False):
        async with self.lock:
            if shutdown:
                self.stopping = True
            else:
                self.resume_identity = self.resume_reason = None
                self.enabled = False
                await self.save(False)
            self.enabled = False
            if await self.executor(session.owned, self.root):
                try:
                    self.interlock()
                    result = await self.execute("off")
                    if not result.get("ok"):
                        raise HomeAssistantError(result.get("status", "Freigabe fehlgeschlagen"))
                except Exception as exc:
                    raise HomeAssistantError(str(exc)) from exc
        if not shutdown:
            await self.async_request_refresh()

    async def async_stop(self):
        # Serialize with any executor operation before allowing unload/reload.
        await self.async_disable(shutdown=True)
