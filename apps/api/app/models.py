"""Model registry.

Import every module's `models` here so `Base.metadata` is complete for
Alembic autogenerate and for test database setup.
"""

from app.core.db import Base
from app.modules.access.models import Role, RoleGrant
from app.modules.applications.models import Application, ApplicationDocument
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit.models import AuditEvent
from app.modules.billing.models import (
    CatalogItem,
    Invoice,
    InvoiceLine,
    Payment,
    PaymentAllocation,
    Receipt,
    StatementImport,
    StatementLine,
)
from app.modules.events.models import (
    Attendee,
    Event,
    EventSession,
    Registration,
    Speaker,
    Sponsor,
    TicketType,
)
from app.modules.files.models import StoredFile
from app.modules.identity.models import ActionToken, User, UserSession
from app.modules.membership.models import (
    Member,
    MemberImport,
    MembershipCategory,
    MembershipPeriod,
    Organisation,
)
from app.modules.portal.models import (
    Notice,
    NoticeRead,
    ProfileChangeRequest,
    SupportMessage,
    SupportRequest,
)
from app.modules.settings.models import DocumentSequence, OrganisationSettings

__all__ = [
    "ActionToken",
    "Application",
    "ApplicationDocument",
    "ApprovalRequest",
    "Attendee",
    "AuditEvent",
    "Base",
    "CatalogItem",
    "DocumentSequence",
    "Event",
    "EventSession",
    "Invoice",
    "InvoiceLine",
    "Member",
    "MemberImport",
    "MembershipCategory",
    "MembershipPeriod",
    "Notice",
    "NoticeRead",
    "Organisation",
    "OrganisationSettings",
    "Payment",
    "PaymentAllocation",
    "ProfileChangeRequest",
    "Receipt",
    "Registration",
    "Role",
    "RoleGrant",
    "Speaker",
    "Sponsor",
    "StatementImport",
    "StatementLine",
    "StoredFile",
    "SupportMessage",
    "SupportRequest",
    "TicketType",
    "User",
    "UserSession",
]
