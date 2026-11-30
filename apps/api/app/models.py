"""Model registry.

Import every module's `models` here so `Base.metadata` is complete for
Alembic autogenerate and for test database setup.
"""

from app.core.db import Base
from app.modules.access.models import Role, RoleGrant
from app.modules.approvals.models import ApprovalRequest
from app.modules.audit.models import AuditEvent
from app.modules.identity.models import ActionToken, User, UserSession

__all__ = [
    "ActionToken",
    "ApprovalRequest",
    "AuditEvent",
    "Base",
    "Role",
    "RoleGrant",
    "User",
    "UserSession",
]
