"""Who/where a request came from, for the audit log."""

from dataclasses import dataclass

from fastapi import Request


@dataclass(frozen=True)
class RequestMeta:
    ip_address: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def get_request_meta(request: Request) -> RequestMeta:
    """FastAPI dependency."""
    user_agent = request.headers.get("user-agent")
    return RequestMeta(
        ip_address=request.client.host if request.client else None,
        user_agent=user_agent[:500] if user_agent else None,
        request_id=getattr(request.state, "request_id", None),
    )
