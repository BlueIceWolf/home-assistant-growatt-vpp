"""GUI setup and options; validation never writes to the inverter."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from .const import DOMAIN, DEFAULTS
from .safety import validate_config


def schema(values, options=False):
    fields = {
        vol.Required("installation_mode", default=values.get("installation_mode", "new")): selector.SelectSelector(
            selector.SelectSelectorConfig(options=["new", "existing"], translation_key="installation_mode", mode=selector.SelectSelectorMode.DROPDOWN)),
        vol.Required("host", default=values.get("host", "")): str,
        vol.Required("port", default=values.get("port", 502)): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Required("unit", default=values.get("unit", 3)): vol.All(vol.Coerce(int), vol.Range(min=1, max=247)),
        vol.Required("evcc_url", default=values.get("evcc_url", "")): str,
        vol.Required("device", default=values.get("device", "db:2")): str,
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


class GrowattFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            user_input = {"installation_mode": "new", **user_input}
            try:
                validate_config({**DEFAULTS, **user_input})
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_config"
            else:
                if user_input["installation_mode"] == "existing":
                    self._pending = user_input
                    return await self.async_step_legacy()
                return self.async_create_entry(title="Growatt SPA VPP", data=clean_new_installation(user_input))
        return self.async_show_form(step_id="user", data_schema=schema(user_input or {**DEFAULTS, "installation_mode": "new"}), errors=errors)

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


class GrowattOptions(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        values = {**DEFAULTS, **self.config_entry.data, **self.config_entry.options}
        errors = {}
        if user_input is not None:
            try:
                validate_config({**DEFAULTS, **user_input})
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_config"
            else:
                if user_input.get("installation_mode", "existing") == "existing":
                    self._pending = user_input
                    return await self.async_step_legacy()
                return self.async_create_entry(title="", data=clean_new_installation(user_input))
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema(values, True), values), errors=errors)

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
