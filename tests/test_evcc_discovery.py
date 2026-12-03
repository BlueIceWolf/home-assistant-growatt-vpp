"""Read-only discovery, API validation and mDNS filtering with mocked I/O."""
import asyncio
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from custom_components.growatt_vpp import evcc_discovery as module
from zeroconf import ServiceStateChange


def state(devices=None):
    return {"optimizer":True,"loadpoints":[],"battery":{"devices":devices if devices is not None else [{"name":"actual-id","title":"Growatt"}]}}


class ParsingTests(unittest.TestCase):
    def test_base_urls_and_state_urls(self):
        for value in ("http://evcc.invalid:7070", "evcc.invalid:7070", "http://evcc.invalid:7070/api", "http://evcc.invalid:7070/api/state/"):
            self.assertEqual(module.state_url(value),"http://evcc.invalid:7070/api/state")
        self.assertEqual(module.state_url("https://evcc.invalid/prefix"),"https://evcc.invalid/prefix/api/state")

    def test_credentials_filters_and_invalid_schemes_are_rejected(self):
        for value in ("", "file:///etc/passwd", "http://user:secret@evcc.invalid", "http://evcc.invalid/api/state?token=secret", "http://evcc.invalid:99999", "http://evcc.invalid/#fragment"):
            with self.subTest(value=value), self.assertRaises(module.EvccDiscoveryError):
                module.state_url(value)

    def test_actual_battery_names_come_from_api(self):
        self.assertEqual(module.batteries_from_state(state()),{"actual-id":"Growatt (actual-id)"})

    def test_duplicate_or_missing_battery_names_rejected(self):
        for devices in ([{"name":"same"},{"name":"same"}], [{"title":"unnamed"}], [None]):
            with self.subTest(devices=devices), self.assertRaises(module.EvccDiscoveryError):
                module.batteries_from_state(state(devices))

    def test_non_evcc_and_empty_battery_lists(self):
        for value in ({}, [], {"battery":{"devices":[]}}, state([])):
            with self.subTest(value=value), self.assertRaises(module.EvccDiscoveryError):
                module.batteries_from_state(value)

    def test_announcement_uses_local_endpoint(self):
        info = SimpleNamespace(server="evcc-test.local.",port=7070,properties={b"external_url":b"https://external.invalid"})
        self.assertEqual(module.url_from_service(info),"http://evcc-test.local:7070/api/state")
        info.properties[b"internal_url"] = b"https://evcc-test.local/prefix"
        self.assertEqual(module.url_from_service(info),"https://evcc-test.local/prefix/api/state")

    def test_foreign_internal_url_cannot_redirect_discovery(self):
        info = SimpleNamespace(server="evcc-test.local.",port=7070,properties={b"internal_url":b"http://foreign.invalid"})
        self.assertEqual(module.url_from_service(info),"http://evcc-test.local:7070/api/state")

    def test_http_endpoint_uses_mdns_resolved_address(self):
        from ipaddress import IPv4Address
        address = str(IPv4Address(3221225985))  # documentation-only test address
        info = SimpleNamespace(server="evcc-test.local.",port=7070,properties={},parsed_addresses=lambda version:[address])
        self.assertEqual(module.url_from_service(info),f"http://{address}:7070/api/state")
        info.properties[b"internal_url"] = b"http://evcc-test.local:7070/prefix"
        self.assertEqual(module.url_from_service(info),f"http://{address}:7070/prefix/api/state")


class Response:
    def __init__(self,status,body):
        self.status = status
        self.body = body
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self,*args):
        pass

    async def iter_chunked(self,size):
        for index in range(0,len(self.body),size):
            yield self.body[index:index+size]


class DiscoveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_api_uses_only_get_and_disables_redirects(self):
        session = SimpleNamespace(get=MagicMock(return_value=Response(200,json.dumps(state()).encode())))
        with patch.object(module,"async_get_clientsession",return_value=session):
            found = await module.async_load_batteries(None,"http://evcc.invalid")
        self.assertIn("actual-id",found)
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])

    async def test_auth_failure_and_redirect_are_not_accepted(self):
        for status,code in ((401,"evcc_auth_required"),(403,"evcc_auth_required"),(302,"cannot_connect_evcc")):
            session = SimpleNamespace(get=MagicMock(return_value=Response(status,b"{}")))
            with self.subTest(status=status), patch.object(module,"async_get_clientsession",return_value=session), self.assertRaises(module.EvccDiscoveryError) as error:
                await module.async_load_batteries(None,"http://evcc.invalid")
            self.assertEqual(error.exception.code,code)

    async def test_invalid_json_and_large_responses_are_rejected(self):
        for body in (b"{broken", b"x"*(4*1024*1024+1)):
            session = SimpleNamespace(get=MagicMock(return_value=Response(200,body)))
            with patch.object(module,"async_get_clientsession",return_value=session), self.assertRaises(module.EvccDiscoveryError):
                await module.async_load_batteries(None,"http://evcc.invalid")

    async def test_timeout_remains_recoverable_manual_input(self):
        session = SimpleNamespace(get=MagicMock(side_effect=TimeoutError("unreachable")))
        with patch.object(module,"async_get_clientsession",return_value=session), self.assertRaises(module.EvccDiscoveryError) as error:
            await module.async_load_batteries(None,"http://evcc.invalid")
        self.assertEqual(error.exception.code,"cannot_connect_evcc")

    async def test_only_advertised_valid_evcc_is_returned(self):
        async def load(hass,url):
            if "invalid-app" in url:
                raise module.EvccDiscoveryError("invalid_evcc")
            return {"actual":"Battery"}
        with patch.object(module,"async_advertised_urls",AsyncMock(return_value=["http://evcc.invalid/api/state","http://invalid-app.invalid/api/state"])), patch.object(module,"async_load_batteries",side_effect=load):
            found = await module.async_find_evcc(None)
        self.assertEqual([item["url"] for item in found],["http://evcc.invalid/api/state"])

    async def test_discovery_unavailable_returns_empty_for_manual_fallback(self):
        with patch.object(module,"async_advertised_urls",AsyncMock(side_effect=OSError("mDNS blocked"))):
            self.assertEqual(await module.async_find_evcc(None),[])

    async def test_mdns_filters_services_and_uses_shared_instance(self):
        shared = SimpleNamespace(zeroconf=object(),async_close=AsyncMock())
        browser = SimpleNamespace(async_cancel=AsyncMock())
        service = SimpleNamespace(server="evcc-test.local.",port=7070,properties={},async_request=AsyncMock(return_value=True))
        def browse(zc,kind,handlers):
            self.assertIs(zc,shared.zeroconf)
            self.assertEqual(kind,module.SERVICE)
            for name in ("other._http._tcp.local.","evcc-test._http._tcp.local.","evcc-test._http._tcp.local."):
                handlers[0](zc,kind,name,ServiceStateChange.Added)
            return browser
        with patch.object(module.zeroconf,"async_get_async_instance",AsyncMock(return_value=shared)), patch.object(module,"AsyncServiceBrowser",side_effect=browse), patch.object(module,"AsyncServiceInfo",return_value=service) as info:
            urls = await module.async_advertised_urls(None,duration=0)
        self.assertEqual(urls,["http://evcc-test.local:7070/api/state"])
        info.assert_called_once()
        browser.async_cancel.assert_awaited_once()
        shared.async_close.assert_not_called()


if __name__ == "__main__":
    unittest.main()
