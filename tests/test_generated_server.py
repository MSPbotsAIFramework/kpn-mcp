"""Wiring tests for the spec-generated KPN tools on the real server object: default-off, grant gating,
bearer from the cached OAuth token, never a write."""
import json

import httpx
import pytest

from kpn_mcp.__main__ import build_mcp
from kpn_mcp.api_client import GeneratedClient, KpnApiClient, KpnApiError
from kpn_mcp.server import _credentials


@pytest.fixture(autouse=True)
def _cred():
    t = _credentials.set(("id", "secret"))
    yield
    _credentials.reset(t)


def _patch(monkeypatch, handler):
    real = httpx.AsyncClient

    def factory(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", factory)

    async def _nosleep(*_a, **_k):
        return None

    monkeypatch.setattr("kpn_mcp.api_client.asyncio.sleep", _nosleep)


async def _call(mcp, name, args):
    res = await mcp.call_tool(name, args)
    content = res[0] if isinstance(res, tuple) else res
    return json.loads(content[0].text)


NAME = "kpn_get_disturbance_check_by_address"


@pytest.mark.asyncio
async def test_default_registers_no_generated_tool_and_grant_registers_it():
    assert NAME not in {t.name for t in await build_mcp().list_tools()}
    gen = [t for t in await build_mcp(check_grant=lambda n: True).list_tools() if t.name == NAME]
    assert len(gen) == 1 and gen[0].meta["requiresExplicitGrant"] is True


@pytest.mark.asyncio
async def test_denied_grant_does_not_call_vendor(monkeypatch):
    calls = []
    _patch(monkeypatch, lambda r: calls.append(r) or httpx.Response(200, json={}))
    out = await _call(build_mcp(check_grant=lambda n: False), NAME, {"zip_code": "1234AB", "house_number": "1"})
    assert out["error"]["code"] == "unauthorized" and calls == []


@pytest.mark.asyncio
async def test_query_params_bearer_and_slim(monkeypatch):
    seen = {}

    def handler(request):
        if request.url.path.endswith("accesstoken"):
            return httpx.Response(200, json={"access_token": "T", "expires_in": 300})
        seen["url"], seen["auth"] = request.url, request.headers["authorization"]
        return httpx.Response(200, json={"broadband": [{"id": 1, "cause": None}], "fixed": []})

    _patch(monkeypatch, handler)
    out = await _call(build_mcp(check_grant=lambda n: True), NAME,
                      {"zip_code": "1234AB", "house_number": "12", "house_number_extension": "A"})
    assert seen["url"].path == "/network/kpn/disturbance-check/address"
    assert dict(seen["url"].params) == {"zip_code": "1234AB", "house_number": "12", "house_number_extension": "A"}
    assert seen["auth"] == "Bearer T" and out == {"broadband": [{"id": 1}]}


@pytest.mark.asyncio
async def test_error_envelope(monkeypatch):
    def handler(request):
        if request.url.path.endswith("accesstoken"):
            return httpx.Response(200, json={"access_token": "T"})
        return httpx.Response(404, json={"message": "nope"})

    _patch(monkeypatch, handler)
    out = await _call(build_mcp(check_grant=lambda n: True), NAME, {"zip_code": "1234AB", "house_number": "1"})
    assert out["error"]["code"] == "not_found"


@pytest.mark.asyncio
async def test_adapter_refuses_writes():
    with pytest.raises(KpnApiError) as e:
        await GeneratedClient(KpnApiClient("id", "secret")).request("POST", "/x", json_body={})
    assert e.value.status_code == 405


def test_drop_pattern_forms_and_untested_note():
    from kpn_mcp.tools import generated as g

    out = g.slim({"apiKey": "x", "api-key": "x", "Phone Number": "1", "userName": "u", "customField1": 1,
                  "externalLink": "l", "costCentre": "c", "ok": 1, "nested": [{"E-Mail": "a", "kept": 2}]})
    assert out == {"costCentre": "c", "ok": 1, "nested": [{"kept": 2}]}


@pytest.mark.asyncio
async def test_description_marks_untested_and_header_gate():
    tools = [t for t in await build_mcp(check_grant=lambda n: True).list_tools() if t.name == NAME]
    assert "[not yet tested with a live account]" in tools[0].description
    assert "confirm" not in json.dumps(tools[0].inputSchema)


def test_mobile_disturbance_array_is_kept():
    from kpn_mcp.tools import generated

    raw = {"broadband": [], "mobile": [{"id": "2", "state": "open", "mobile_number": "+31612345678",
                                         "communicated_customers_email_count": 3}], "fixed": [], "generic": []}
    out = generated.slim(raw)
    assert out["mobile"][0]["state"] == "open"
    assert "mobile_number" not in out["mobile"][0]
    assert out["mobile"][0]["communicated_customers_email_count"] == 3
