"""Maps KPN HTTP status codes to the fixed error-envelope vocabulary.

Table source: docs/tickets/PRD-21262.md, Tech design "Data & API contract".
Applied uniformly to all three tools (Decisions made by DEV01, item 5):
only SIM Swap's documentation published an explicit error-code table, so
the same table is assumed for the two Network-product endpoints too.
"""

from __future__ import annotations

from kpn_mcp.api_client import KpnApiError

_STATUS_TO_CODE: dict[int, tuple[str, bool]] = {
    400: ("invalid_argument", False),
    401: ("unauthorized", False),
    403: ("unauthorized", False),
    404: ("not_found", False),
    409: ("upstream_error", True),  # concurrent request for the same MSISDN; safe to retry shortly
    429: ("rate_limited", True),
    500: ("upstream_error", True),
    502: ("upstream_error", True),
    503: ("upstream_error", True),
    504: ("upstream_error", True),
}

_DEFAULT = ("upstream_error", True)

UNKNOWN = ("Result unknown: the request may already have been carried out. "
           "Check first; do not send it again before that.")
NOT_RUN = ("Not carried out: KPN is rate limiting (HTTP 429). Nothing was done. "
           "Wait a moment, then it can be sent again.")


def _reason(body: object) -> str:
    """KPN's own explanation from an error body, if it gave one (only well-known message keys)."""
    if isinstance(body, str):
        return body.strip()[:200] if not body.lstrip().startswith("<") else ""
    if isinstance(body, dict):
        for key in ("error_description", "message", "detail", "title", "description", "error", "errorMessage"):
            v = body.get(key)
            if isinstance(v, dict):
                v = v.get("message") or v.get("description")
            if isinstance(v, str) and v.strip():
                return v.strip()[:200]
    return ""


def map_kpn_error(exc: KpnApiError, post: bool = False) -> tuple[str, str, bool]:
    """Return (code, message, retryable) for a KpnApiError.

    post=True is for calls sent as a POST: they are sent once, and an unclear outcome
    (no answer, redirect, 5xx, unreadable body) is reported as "may have been carried out", not retryable.
    status_code == 0 means the request never got an HTTP response at all.
    """
    status = exc.status_code
    code, retryable = _STATUS_TO_CODE.get(status, _DEFAULT)
    reason = _reason(exc.body)
    sent = getattr(exc, "sent", True)
    if status == 429:
        return "rate_limited", (NOT_RUN if post else exc.message), True
    if not sent:  # failed at the OAuth token step: the call itself was never sent
        text = f"{exc.message}" + (f": {reason}" if reason else "") + ". The request was not sent."
        if 400 <= status < 500:
            return code, text, False
        return "upstream_error", text, True
    if 400 <= status < 500:
        text = f"KPN refused the request (HTTP {status})" + (f": {reason}" if reason else "")
        return code, text, retryable if status == 409 else False
    if post:
        detail = f" (HTTP {status})" if status else ""
        return "upstream_error", UNKNOWN + detail, False
    return code, exc.message, retryable
