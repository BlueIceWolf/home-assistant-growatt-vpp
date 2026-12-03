"""GUI setup and options; validation never writes to the inverter."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from .const import DOMAIN, DEFAULTS
from .safety import validate_config
from .evcc_discovery import EvccDiscoveryError, async_find_evcc, async_load_batteries, state_url


def schema(values, options=False):
    fields = {
        vol.Required("installation_mode", default=values.get("installation_mode", "new")): selector.SelectSelector(
            selector.SelectSelectorConfig(options=["new", "existing"], translation_key="installation_mode", mode=selector.SelectSelectorMode.DROPDOWN)),
        vol.Required("host", default=values.get("host", "")): str,
        vol.Required("port", default=values.get("port", 502)): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Required("unit", default=values.get("unit", 3)): vol.All(vol.Coerce(int), vol.Range(min=1, max=247)),
        vol.Optional("evcc_url", default=values.get("evcc_url", "")): str,
    }
    if options:
        fields.update({
            vol.Required("max_charge_w", default=values.get("max_charge_w", 10000)): vol.All(vol.Coerce(float), vol.Range(min=100, max=10000)),
            vol.Required("max_soc", default=values.get("max_soc", 90)): vol.All(vol.Coerce(float), vol.Range(min=14, max=100)),
            vol.Optional("grid_sensor"): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="power")),
            vol.Optional("pv_sensor"): selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor", device_class="power")),
        })
    return vol.Schema(fields)


def legacy_schema(values):
    return vol.Schema({
        vol.Required("legacy_automation"): selector.EntitySelector(selector.EntitySelectorConfig(domain="automation")),
        vol.Required("legacy_enable"): selector.EntitySelector(selector.EntitySelectorConfig(domain="input_boolean")),
        vol.Required("migration_confirmed", default=values.get("migration_confirmed", False)): bool,
    })


def clean_new_installation(values):
    return {key: value for key, value in values.items() if key not in ("legacy_automation", "legacy_enable", "migration_confirmed")}


def validate_legacy(values):
    if not str(values.get("legacy_automation", "")).startswith("automation.") or not str(values.get("legacy_enable", "")).startswith("input_boolean."):
        raise ValueError("Missing legacy controls")


class EvccSelection:
    """Shared, read-only EVCC discovery and battery selection for both flows."""

    async def _async_connect_evcc(self):
        self._instances = {}
        self._evcc_error = None
        if self._pending.get("evcc_url", "").strip():
            try:
                self._pending["evcc_url"] = state_url(self._pending["evcc_url"])
                self._batteries = await async_load_batteries(self.hass, self._pending["evcc_url"])
            except EvccDiscoveryError as exc:
                self._evcc_error = exc.code
                return await self.async_step_evcc()
            return await self._async_choose_battery()
        instances = await async_find_evcc(self.hass)
        self._instances = {item["url"]: item["batteries"] for item in instances}
        if len(self._instances) == 1:
            self._pending["evcc_url"], self._batteries = next(iter(self._instances.items()))
            return await self._async_choose_battery()
        if not self._instances:
            self._evcc_error = "no_evcc"
        return await self.async_step_evcc()

    async def async_step_evcc(self, user_input=None):
        errors = {}
        if getattr(self, "_evcc_error", None):
            errors["base"] = self._evcc_error
            self._evcc_error = None
        if user_input is not None:
            manual = user_input.get("evcc_url", "").strip()
            chosen = user_input.get("instance")
            if not manual and chosen in self._instances:
                self._pending["evcc_url"] = chosen
                self._batteries = self._instances[chosen]
                return await self._async_choose_battery()
            try:
                self._pending["evcc_url"] = state_url(manual)
                self._batteries = await async_load_batteries(self.hass, self._pending["evcc_url"])
            except EvccDiscoveryError as exc:
                errors["base"] = exc.code
            else:
                return await self._async_choose_battery()
        fields = {}
        if self._instances:
            fields[vol.Required("instance")] = selector.SelectSelector(selector.SelectSelectorConfig(
                options=[*self._instances, "manual"], translation_key="evcc_instance", mode=selector.SelectSelectorMode.DROPDOWN))
        default = (user_input or {}).get("evcc_url", self._pending.get("evcc_url", ""))
        fields[vol.Optional("evcc_url", default=default)] = str
        return self.async_show_form(step_id="evcc", data_schema=vol.Schema(fields), errors=errors)

    async def _async_choose_battery(self):
        if len(self._batteries) == 1:
            self._pending["device"] = next(iter(self._batteries))
            return await self._async_complete()
        return await self.async_step_battery()

    async def async_step_battery(self, user_input=None):
        errors = {}
        if user_input is not None:
            if user_input.get("device") not in self._batteries:
                errors["base"] = "invalid_battery"
            else:
                self._pending["device"] = user_input["device"]
                return await self._async_complete()
        options = [{"value": name, "label": label} for name, label in self._batteries.items()]
        fields = vol.Schema({vol.Required("device"): selector.SelectSelector(
            selector.SelectSelectorConfig(options=options, mode=selector.SelectSelectorMode.DROPDOWN))})
        return self.async_show_form(step_id="battery", data_schema=fields, errors=errors)


class GrowattFlow(EvccSelection, config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            user_input = {"installation_mode": "new", **user_input}
            try:
                validate_config({**DEFAULTS, **user_input}, require_evcc=False)
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_config"
            else:
                self._pending = user_input
                return await self._async_connect_evcc()
        return self.async_show_form(step_id="user", data_schema=schema(user_input or {**DEFAULTS, "installation_mode": "new"}), errors=errors)

    async def _async_complete(self):
        validate_config({**DEFAULTS, **self._pending})
        if self._pending["installation_mode"] == "existing":
            return await self.async_step_legacy()
        return self.async_create_entry(title="Growatt SPA VPP", data=clean_new_installation(self._pending))

    async def async_step_legacy(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                validate_legacy(user_input)
            except ValueError:
                errors["base"] = "invalid_legacy"
            else:
                return self.async_create_entry(title="Growatt SPA VPP", data={**self._pending, **user_input})
        return self.async_show_form(step_id="legacy", data_schema=legacy_schema(user_input or {}), errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return GrowattOptions()


class GrowattOptions(EvccSelection, config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            try:
                validate_config({**DEFAULTS, **user_input}, require_evcc=False)
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_config"
            else:
                self._pending = user_input
                return await self._async_connect_evcc()
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema(values, True), values), errors=errors)

    async def _async_complete(self):
        validate_config({**DEFAULTS, **self._pending})
        if self._pending.get("installation_mode", "existing") == "existing":
            return await self.async_step_legacy()
        return self.async_create_entry(title="", data=clean_new_installation(self._pending))

    async def async_step_legacy(self, user_input=None):
        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            try:
                validate_legacy(user_input)
            except ValueError:
                errors["base"] = "invalid_legacy"
            else:
                return self.async_create_entry(title="", data={**self._pending, **user_input})
        return self.async_show_form(step_id="legacy", data_schema=self.add_suggested_values_to_schema(legacy_schema(values), values), errors=errors)
