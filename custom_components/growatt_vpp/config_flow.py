"""GUI setup and options; validation never writes to the inverter."""
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector
from .const import DOMAIN, DEFAULTS
from .safety import validate_config


def schema(values, options=False):
    fields = {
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
            vol.Optional("legacy_automation"): selector.EntitySelector(selector.EntitySelectorConfig(domain="automation")),
            vol.Optional("legacy_enable"): selector.EntitySelector(selector.EntitySelectorConfig(domain="input_boolean")),
            vol.Required("migration_confirmed", default=values.get("migration_confirmed", False)): bool,
        })
    return vol.Schema(fields)


class GrowattFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if self._async_current_entries():
            return self.async_abort(reason="single_instance_allowed")
        errors = {}
        if user_input is not None:
            try:
                validate_config({**DEFAULTS, **user_input})
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_config"
            else:
                # First data refresh is read-only and handles unavailable hardware via setup retry.
                return self.async_create_entry(title="Growatt SPA VPP", data=user_input)
        return self.async_show_form(step_id="user", data_schema=schema(user_input or DEFAULTS), errors=errors)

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
                if user_input["migration_confirmed"] and not all(user_input.get(k) for k in ("legacy_automation", "legacy_enable")):
                    raise ValueError("Missing interlocks")
            except (ValueError, KeyError, TypeError):
                errors["base"] = "invalid_config"
            else:
                return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=self.add_suggested_values_to_schema(schema(values, True), values), errors=errors)
