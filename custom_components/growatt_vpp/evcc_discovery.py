"""Find advertised EVCC instances and read their battery list without writes."""
import asyncio
import json
from urllib.parse import urlsplit, urlunsplit

import aiohttp
from homeassistant.components import zeroconf
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from zeroconf import IPVersion, ServiceStateChange
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

SERVICE = "_http._tcp.local."
MAX_INSTANCES = 8


class EvccDiscoveryError(ValueError):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def state_url(value):
    value = value.strip()
    if not value:
        raise EvccDiscoveryError("invalid_evcc_url")
    if "://" not in value:
        value = "http://" + value
    parsed = urlsplit(value)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise EvccDiscoveryError("invalid_evcc_url")
    try:
        if parsed.port is not None and not 1 <= parsed.port <= 65535:
            raise ValueError("port")
    except ValueError as exc:
        raise EvccDiscoveryError("invalid_evcc_url") from exc
    path = parsed.path.rstrip("/")
    if not path.endswith("/api/state"):
        path += "/state" if path.endswith("/api") else "/api/state"
    return urlunsplit((parsed.scheme, parsed.netloc, path, "", ""))


def batteries_from_state(data):
    if not isinstance(data, dict) or not isinstance(data.get("loadpoints"), list) or not isinstance(data.get("optimizer"), bool):
        raise EvccDiscoveryError("invalid_evcc")
    battery = data.get("battery")
    devices = battery.get("devices") if isinstance(battery, dict) else None
    if not isinstance(devices, list) or not devices:
        raise EvccDiscoveryError("no_batteries")
    found = {}
    for device in devices:
        if not isinstance(device, dict) or not isinstance(device.get("name"), str) or not device["name"].strip() or device["name"] in found:
            raise EvccDiscoveryError("invalid_batteries")
        name = device["name"]
        title = device.get("title")
        found[name] = f"{title} ({name})" if isinstance(title, str) and title.strip() else name
    return found


async def async_load_batteries(hass, url):
    session = async_get_clientsession(hass)
    try:
        async with session.get(state_url(url), timeout=aiohttp.ClientTimeout(total=5), allow_redirects=False) as response:
            if response.status in (401, 403):
                raise EvccDiscoveryError("evcc_auth_required")
            if response.status != 200:
                raise EvccDiscoveryError("cannot_connect_evcc")
            # Keep configuration reads bounded even if an endpoint is not EVCC.
            body = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > 4 * 1024 * 1024:
                    raise EvccDiscoveryError("invalid_evcc")
            data = json.loads(body)
    except (aiohttp.ClientError, OSError, TimeoutError) as exc:
        raise EvccDiscoveryError("cannot_connect_evcc") from exc
    except (ValueError, UnicodeError) as exc:
        if isinstance(exc, EvccDiscoveryError):
            raise
        raise EvccDiscoveryError("invalid_evcc") from exc
    return batteries_from_state(data)


def url_from_service(info):
    host = (info.server or "").rstrip(".")
    if not host or not isinstance(info.port, int) or not 1 <= info.port <= 65535:
        raise EvccDiscoveryError("invalid_evcc_url")
    # Store a resolved HTTP endpoint so the original urllib-based control loop
    # does not depend on OS-level .local resolution after configuration.
    local_host = host
    if hasattr(info, "parsed_addresses"):
        addresses = info.parsed_addresses(IPVersion.V4Only)
        if not addresses:
            addresses = info.parsed_scoped_addresses(IPVersion.V6Only)
        if addresses:
            local_host = addresses[0]
    bracketed = f"[{local_host}]" if ":" in local_host else local_host
    # Use the announced local endpoint, never the advertised external_url.
    base = f"http://{bracketed}:{info.port}"
    internal = (info.properties or {}).get(b"internal_url")
    if isinstance(internal, bytes):
        try:
            internal = internal.decode("utf-8")
        except UnicodeError:
            internal = None
    if isinstance(internal, str):
        try:
            parsed = urlsplit(state_url(internal))
            if parsed.hostname and parsed.hostname.rstrip(".").lower() == host.lower():
                # HTTPS must retain its hostname for certificate verification.
                # For HTTP keep path/port but use the resolved local address.
                if parsed.scheme == "https":
                    base = internal
                else:
                    netloc = bracketed + (f":{parsed.port}" if parsed.port is not None else "")
                    base = urlunsplit((parsed.scheme, netloc, parsed.path, "", ""))
        except (ValueError, TypeError):
            pass
    return state_url(base)


async def async_advertised_urls(hass, duration=2):
    aiozc = await zeroconf.async_get_async_instance(hass)
    seen = set()
    urls = set()
    tasks = []

    async def resolve(name):
        info = AsyncServiceInfo(SERVICE, name)
        if await info.async_request(aiozc.zeroconf, 1000):
            try:
                urls.add(url_from_service(info))
            except EvccDiscoveryError:
                pass

    def changed(zeroconf, service_type, name, state_change):
        if state_change == ServiceStateChange.Removed or not name.lower().startswith("evcc") or name in seen or len(seen) >= MAX_INSTANCES:
            return
        seen.add(name)
        tasks.append(asyncio.create_task(resolve(name)))

    browser = AsyncServiceBrowser(aiozc.zeroconf, SERVICE, handlers=[changed])
    try:
        await asyncio.sleep(duration)
    finally:
        await browser.async_cancel()
        if tasks:
            # Resolutions have a one-second timeout. Always collect them, also
            # when the user aborts the flow, without closing HA's shared instance.
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
    return sorted(urls)


async def async_find_evcc(hass):
    try:
        urls = await async_advertised_urls(hass)
    except (OSError, RuntimeError):
        return []

    async def validate(url):
        try:
            batteries = await async_load_batteries(hass, url)
        except EvccDiscoveryError:
            return None
        return {"url": url, "batteries": batteries}

    results = await asyncio.gather(*(validate(url) for url in urls[:MAX_INSTANCES]))
    return [result for result in results if result is not None]
