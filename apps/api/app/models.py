"""Model registry.

Import every module's `models` here so `Base.metadata` is complete for
Alembic autogenerate and for test database setup.
"""

from app.core.db import Base

__all__ = ["Base"]
