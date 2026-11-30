"""The authenticated staff/member user for the current request."""

from dataclasses import dataclass

from app.core.permissions import Permission
from app.modules.identity.models import User, UserSession


@dataclass(frozen=True)
class Principal:
    user: User
    session: UserSession
    permissions: frozenset[str]

    def has(self, *permissions: Permission) -> bool:
        return all(p in self.permissions for p in permissions)
