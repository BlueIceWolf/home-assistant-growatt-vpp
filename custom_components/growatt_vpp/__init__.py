"""Native Home Assistant port of the installed Growatt VPP controller."""
from datetime import timedelta
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.helpers.event import async_track_time_interval
from .const import PLATFORMS
from .coordinator import GrowattCoordinator


async def async_setup_entry(hass, entry):
    coordinator = GrowattCoordinator(hass, entry)
    await coordinator.restore()
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    async def tick(_now):
        await coordinator.async_request_refresh()

    async def shutdown(_event):
        await coordinator.async_stop()

    entry.async_on_unload(async_track_time_interval(hass, tick, timedelta(seconds=10)))
    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, shutdown))
    entry.async_on_unload(entry.add_update_listener(async_reload))
    return True


async def async_reload(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass, entry):
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
