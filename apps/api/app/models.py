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
from app.modules.cpd.models import AttendanceCertificate, CpdRecord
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
from app.modules.messaging.models import (
    Announcement,
    JobRun,
    MessageTemplate,
    OutboundAttachment,
    OutboundMessage,
    SentReminder,
)
from app.modules.notifications.models import MemberNotification
from app.modules.portal.models import (
    Notice,
    NoticeRead,
    ProfileChangeRequest,
    SupportMessage,
    SupportRequest,
)
from app.modules.renewals.models import RenewalReminder
from app.modules.settings.models import DocumentSequence, OrganisationSettings
from app.modules.standing.models import GoodStandingLetter

__all__ = [
    "ActionToken",
    "Announcement",
    "Application",
    "ApplicationDocument",
    "ApprovalRequest",
    "AttendanceCertificate",
    "Attendee",
    "AuditEvent",
    "Base",
    "CatalogItem",
    "CpdRecord",
    "DocumentSequence",
    "Event",
    "EventSession",
    "GoodStandingLetter",
    "Invoice",
    "InvoiceLine",
    "JobRun",
    "Member",
    "MemberImport",
    "MemberNotification",
    "MembershipCategory",
    "MembershipPeriod",
    "MessageTemplate",
    "Notice",
    "NoticeRead",
    "Organisation",
    "OrganisationSettings",
    "OutboundAttachment",
    "OutboundMessage",
    "Payment",
    "PaymentAllocation",
    "ProfileChangeRequest",
    "Receipt",
    "Registration",
    "RenewalReminder",
    "Role",
    "RoleGrant",
    "SentReminder",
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
