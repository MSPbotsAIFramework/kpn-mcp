"""Entrypoint: build the Starlette app (health probe + mounted MCP app) and
serve it with uvicorn.

The MCP app returned by `streamable_http_app()` already wires its own
lifespan (`session_manager.run()`); this module adds the health route and
credential middleware directly onto that same Starlette instance instead
of `Mount()`-ing it inside a second outer app, since `Mount()` does not
run a sub-app's lifespan (SOP section 7) -- the symptom is `/mcp` failing
with "Task group is not initialized" while `/health` still returns 200.
"""

from __future__ import annotations

import uvicorn
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from kpn_mcp.config import settings
from kpn_mcp.server import CredentialHeaderMiddleware, client_factory, create_mcp_server
from kpn_mcp.tools import explicit, identity, network


async def health(request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


def build_mcp(check_grant=None):
    mcp = create_mcp_server()
    network.register(mcp, client_factory)
    identity.register(mcp, client_factory)

    # Spec-generated tools: each needs an explicit grant (_meta.requiresExplicitGrant) and none is registered
    # unless the platform supplies check_grant.
    from kpn_mcp.api_client import GeneratedClient
    from kpn_mcp.tools import generated

    def _generated_client() -> GeneratedClient | None:
        c = client_factory()
        return GeneratedClient(c) if c is not None else None

    generated.register(mcp, _generated_client, check_grant=check_grant)
    return mcp


def build_app(check_grant=None) -> CredentialHeaderMiddleware:
    mcp = build_mcp(check_grant)

    app = mcp.streamable_http_app()
    app.router.routes.insert(0, Route("/health", health, methods=["GET"]))

    return CredentialHeaderMiddleware(app, exempt_paths=frozenset({"/health"}))


def main() -> None:
    uvicorn.run(build_app(check_grant=explicit.opened), host=settings.mcp_http_host, port=settings.mcp_http_port)


if __name__ == "__main__":
    main()
