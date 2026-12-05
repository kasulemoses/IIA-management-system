"""FastAPI application factory."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.core.config import Settings, get_settings
from app.core.errors import ErrorResponse, register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, CSRFHeaderMiddleware, RequestContextMiddleware
from app.modules.access.router import router as access_router
from app.modules.applications.router import public_router as public_applications_router
from app.modules.applications.router import router as applications_router
from app.modules.approvals.router import router as approvals_router
from app.modules.audit.router import router as audit_router
from app.modules.billing.router import router as billing_router
from app.modules.cpd.router import portal_router as portal_cpd_router
from app.modules.cpd.router import public_router as public_cpd_router
from app.modules.cpd.router import router as cpd_router
from app.modules.events.checkin_router import public_router as public_tickets_router
from app.modules.events.checkin_router import router as checkin_router
from app.modules.events.router import public_router as public_events_router
from app.modules.events.router import router as events_router
from app.modules.health.router import router as health_router
from app.modules.identity.router import router as auth_router
from app.modules.membership.router import router as membership_router
from app.modules.messaging.router import router as messaging_router
from app.modules.messaging.worker import BackgroundWorker
from app.modules.notifications.router import router as notifications_router
from app.modules.portal.membership_router import router as portal_membership_router
from app.modules.portal.router import public_router as public_portal_router
from app.modules.portal.router import router as portal_router
from app.modules.portal.router import staff_router as portal_staff_router
from app.modules.renewals.router import router as renewals_router
from app.modules.reports.router import router as reports_router
from app.modules.settings.router import router as settings_router
from app.modules.staff.router import router as staff_router
from app.modules.standing.router import public_router as public_verify_router
from app.modules.standing.router import router as standing_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        worker = BackgroundWorker(settings) if settings.background_worker_enabled else None
        if worker is not None:
            worker.start()
        try:
            yield
        finally:
            if worker is not None:
                worker.stop()

    app = FastAPI(
        lifespan=lifespan,
        title=settings.app_name,
        version=__version__,
        openapi_url=f"{settings.api_prefix}/openapi.json",
        docs_url=f"{settings.api_prefix}/docs",
        redoc_url=None,
        responses={
            400: {"model": ErrorResponse},
            401: {"model": ErrorResponse},
            403: {"model": ErrorResponse},
            422: {"model": ErrorResponse},
            500: {"model": ErrorResponse},
        },
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(
        CSRFHeaderMiddleware,
        api_prefix=settings.api_prefix,
        exempt_paths=settings.csrf_exempt_paths,
    )
    # Added last so it runs first: every response (even CSRF rejections) gets a request ID.
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)

    api = APIRouter(prefix=settings.api_prefix)
    for router in (
        health_router,
        auth_router,
        staff_router,
        access_router,
        approvals_router,
        audit_router,
        settings_router,
        billing_router,
        membership_router,
        events_router,
        public_events_router,
        checkin_router,
        public_tickets_router,
        public_portal_router,
        portal_router,
        portal_membership_router,
        portal_staff_router,
        public_applications_router,
        applications_router,
        renewals_router,
        standing_router,
        public_verify_router,
        messaging_router,
        reports_router,
        cpd_router,
        portal_cpd_router,
        public_cpd_router,
        notifications_router,
    ):
        api.include_router(router)
    app.include_router(api)

    return app


app = create_app()
