"""Async HTTP client wrapping KPN's three public developer-portal endpoints.

Each call raises KpnApiError on a non-2xx response; the tools layer maps
that to the structured error envelope (see tools/network.py, tools/identity.py
and the error-mapping table in docs/tickets/PRD-21262.md).
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx

from kpn_mcp.auth import KpnAuthError, get_access_token
from kpn_mcp.config import settings

_CONNECT_TIMEOUT_SECONDS = 5.0
_READ_TIMEOUT_SECONDS = 30.0

# 429/5xx get a short bounded retry; everything else is not retried here --
# the tools layer decides retryability for the caller via the error envelope.
_MAX_RETRIES = 2
_RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class KpnApiError(Exception):
    """Carries KPN's status code and parsed error body for the tools layer to map."""

    def __init__(self, status_code: int, body: dict | str | None, message: str, sent: bool = True) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.body = body
        self.message = message
        # False when the failure happened before the request itself left (OAuth token step).
        self.sent = sent


class KpnApiClient:
    """One instance per request; holds the request's own KPN credentials.

    Never shared across requests and never stored outside the request's
    ContextVar-scoped lifetime (see server.py) -- this is what gives
    per-tenant isolation (AC5).
    """

    def __init__(self, client_id: str, client_secret: str) -> None:
        self._client_id = client_id
        self._client_secret = client_secret
        self._http = httpx.AsyncClient(
            base_url=settings.kpn_base_url,
            timeout=httpx.Timeout(_READ_TIMEOUT_SECONDS, connect=_CONNECT_TIMEOUT_SECONDS),
        )

    async def aclose(self) -> None:
        await self._http.aclose()

    async def __aenter__(self) -> "KpnApiClient":
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self.aclose()

    async def _bearer_headers(self) -> dict[str, str]:
        token = await get_access_token(self._http, self._client_id, self._client_secret)
        return {"Authorization": f"Bearer {token}"}

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        last_response: httpx.Response | None = None
        # Only a GET is repeated; a POST is sent exactly once, whatever the outcome.
        retry = method.upper() == "GET"
        for attempt in range(_MAX_RETRIES + 1):
            try:
                headers = await self._bearer_headers()
            except KpnAuthError as exc:
                raise KpnApiError(exc.status_code, exc.body, exc.message, sent=False) from exc

            try:
                response = await self._http.request(method, path, headers=headers, follow_redirects=False, **kwargs)
            except httpx.HTTPError as exc:
                if retry and attempt < _MAX_RETRIES:
                    await asyncio.sleep(_backoff_seconds(attempt))
                    continue
                raise KpnApiError(0, None, f"Request to KPN failed: {type(exc).__name__}: {exc}") from exc

            if retry and response.status_code in _RETRYABLE_STATUS_CODES and attempt < _MAX_RETRIES:
                retry_after = response.headers.get("Retry-After")
                await asyncio.sleep(_retry_delay(retry_after, attempt))
                last_response = response
                continue

            last_response = response
            break

        assert last_response is not None
        if last_response.status_code >= 300:  # redirects are never followed
            body = _safe_json(last_response)
            raise KpnApiError(last_response.status_code, body, f"KPN returned {last_response.status_code}")
        return last_response

    @staticmethod
    def _json(response: httpx.Response) -> dict:
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise KpnApiError(502, None, "KPN answered with an empty or unreadable body")
        return data

    async def check_disturbance(self, zip_code: str, house_number: int) -> dict:
        response = await self._request(
            "GET",
            "/network/kpn/disturbance-check/address",
            params={"zip_code": zip_code, "house_number": house_number},
        )
        return self._json(response)

    async def check_internet_speed(
        self, zip_code: str, house_number: int, house_number_extension: str
    ) -> dict:
        service_address: dict[str, object] = {
            "house_number": house_number,
            "zip_code": zip_code,
        }
        if house_number_extension:
            service_address["house_number_extension"] = house_number_extension
        response = await self._request(
            "POST",
            "/network/kpn/internet-speed-check/offer",
            json={"service_address": service_address},
        )
        return self._json(response)

    async def check_sim_swap(self, phone_number: str) -> dict:
        response = await self._request(
            "POST",
            "/kpn/sim-swap",
            json={"phoneNumber": phone_number},
        )
        return self._json(response)


def _retry_delay(retry_after: str | None, attempt: int) -> float:
    try:
        return min(float(retry_after), 30.0) if retry_after else _backoff_seconds(attempt)
    except ValueError:  # an HTTP-date
        return _backoff_seconds(attempt)


def _backoff_seconds(attempt: int) -> float:
    return 0.5 * (2**attempt)


def _safe_json(response: httpx.Response) -> dict | str | None:
    try:
        return response.json()
    except ValueError:
        return response.text or None


class GeneratedClient:
    """Adapter for the spec-generated tools (tools/generated.py).

    Wraps a per-request KpnApiClient, closes it after each call and returns only the response body.
    Only GET is supported (every operation of the disturbance-check spec is a read); anything else is
    refused with 405 instead of being sent, so a write can never be replayed by the retry loop.
    """

    def __init__(self, client: KpnApiClient) -> None:
        self._client = client

    async def request(self, method: str, path: str, *, params: dict | None = None,
                      headers: dict[str, str] | None = None, **_unused: Any) -> Any:
        if method.upper() != "GET" or _unused or not path.startswith("/"):
            raise KpnApiError(405, None, "Unsupported request shape")
        async with self._client:
            response = await self._client._request("GET", path, params=params or None)
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            raise KpnApiError(502, None, "KPN answered with an unreadable body") from exc
