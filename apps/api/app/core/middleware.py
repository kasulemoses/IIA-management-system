"""HTTP middleware: request IDs and access logging."""

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

logger = logging.getLogger("app.access")

REQUEST_ID_HEADER = "X-Request-ID"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request ID (reusing a safe inbound one) and log each request."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        inbound = request.headers.get(REQUEST_ID_HEADER, "")
        request_id = inbound if _VALID_REQUEST_ID.match(inbound) else uuid.uuid4().hex
        request.state.request_id = request_id

        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000

        response.headers[REQUEST_ID_HEADER] = request_id
        logger.info(
            "%s %s -> %s (%.1f ms)",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            extra={"request_id": request_id},
        )
        return response


UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
CSRF_HEADER = "X-Requested-With"


class CSRFHeaderMiddleware(BaseHTTPMiddleware):
    """Require a custom header on state-changing API requests.

    Browsers cannot add custom headers to cross-site form posts, and a
    cross-origin `fetch` with one triggers a CORS preflight that we reject.
    Together with SameSite=Lax session cookies this blocks CSRF.
    """

    def __init__(self, app: ASGIApp, *, api_prefix: str, exempt_paths: list[str]) -> None:
        super().__init__(app)
        self._api_prefix = api_prefix
        self._exempt = tuple(exempt_paths)

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        path = request.url.path
        if (
            request.method in UNSAFE_METHODS
            and path.startswith(self._api_prefix)
            and not path.startswith(self._exempt or ("\0",))
            and not request.headers.get(CSRF_HEADER)
        ):
            return JSONResponse(
                status_code=403,
                content={
                    "error": {
                        "code": "csrf_header_missing",
                        "message": f"Missing required {CSRF_HEADER} header.",
                        "details": None,
                        "request_id": getattr(request.state, "request_id", None),
                    }
                },
            )
        return await call_next(request)
