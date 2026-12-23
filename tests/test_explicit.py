# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""Tools shipped switched off, over HTTP as a gateway or the Context Engine calls this server."""
import json

import httpx
import pytest
from starlette.testclient import TestClient

from kpn_mcp import __main__ as entry
from kpn_mcp.tools import explicit
from kpn_mcp.tools.generated_ops import OPS

OPEN = {explicit.HEADER: "1"}
CREDS = {"X-Kpn-Client-Id": "id", "X-Kpn-Client-Secret": "secret"}
READ = {op["name"] for op in OPS if op["cls"] == "read"}


@pytest.fixture
def rpc(monkeypatch):
    sent = []
    real = httpx.AsyncClient

    def handler(request):
        sent.append(request)
        if request.url.path.endswith("accesstoken"):
            return httpx.Response(200, json={"access_token": "T", "expires_in": 300})
        return httpx.Response(200, json={"broadband": [], "fixed": []})

    def factory(*a, **kw):
        kw["transport"] = httpx.MockTransport(handler)
        return real(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", factory)
    app = entry.build_app(check_grant=explicit.opened)
    with TestClient(app) as client:

        def call(method, params=None, headers=None):
            r = client.post(
                "/mcp",
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}},
                headers={"Accept": "application/json, text/event-stream", **CREDS, **(headers or {})},
            )
            assert r.status_code == 200, r.text
            data = next(l[6:] for l in r.text.splitlines() if l.startswith("data: ")) if r.text.startswith("event:") else r.text
            return json.loads(data)["result"]

        call.sent = sent
        yield call


def tools(result):
    return {t["name"]: t for t in result["tools"]}


@pytest.mark.asyncio
async def test_listed_only_with_the_header(rpc):
    before = tools(rpc("tools/list"))
    after = tools(rpc("tools/list", headers=OPEN))
    new = set(after) - set(before)
    assert new == READ and new
    assert all(after[n]["_meta"][explicit.MARK] is True for n in new)
    assert {n: after[n] for n in before} == before
    assert set(before) == {t.name for t in await entry.build_mcp().list_tools()}  # same as without any grant
    assert set(tools(rpc("tools/list"))) == set(before)


def test_a_generated_tool_is_refused_without_the_header(rpc):
    name = next(iter(READ))
    args = {"zip_code": "1234AB", "house_number": "1"}
    res = rpc("tools/call", {"name": name, "arguments": args})
    assert res["isError"] and "Unknown tool" in res["content"][0]["text"]
    assert not rpc.sent
    res = rpc("tools/call", {"name": name, "arguments": args}, OPEN)
    assert not res.get("isError")
    assert any(r.url.path.endswith("/address") for r in rpc.sent)


@pytest.mark.parametrize("cls", ["write", "high_risk", "restricted_read"])
def test_the_header_does_not_open_writes_or_secrets(rpc, cls):
    names = [op["name"] for op in OPS if op["cls"] == cls]
    for name in names:
        assert rpc("tools/call", {"name": name, "arguments": {"confirm": True}}, OPEN)["isError"]
    assert not rpc.sent
    assert not set(names) & set(tools(rpc("tools/list", headers=OPEN)))


def test_production_entry_passes_the_gate(monkeypatch):
    seen = {}
    monkeypatch.setattr(entry, "build_app", lambda check_grant=None: seen.setdefault("grant", check_grant))
    monkeypatch.setattr(entry.uvicorn, "run", lambda app, **kw: None)
    entry.main()
    assert seen["grant"] is explicit.opened
