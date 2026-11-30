import uuid
from collections.abc import Sequence

from sqlalchemy.orm import Session

from app.modules.approvals.models import ApprovalRequest
from app.modules.approvals.schemas import ApprovalOut
from app.modules.identity.schemas import UserRef
from app.modules.identity.service import users_by_id


def present_approvals(db: Session, requests: Sequence[ApprovalRequest]) -> list[ApprovalOut]:
    ids = {r.requested_by_id for r in requests}
    ids |= {r.decided_by_id for r in requests if r.decided_by_id}
    ids |= {r.target_user_id for r in requests if r.target_user_id}
    users = users_by_id(db, ids)

    def ref(user_id: uuid.UUID | None) -> UserRef | None:
        user = users.get(user_id) if user_id else None
        return UserRef.model_validate(user) if user else None

    out: list[ApprovalOut] = []
    for r in requests:
        requested_by = ref(r.requested_by_id)
        assert requested_by is not None  # noqa: S101 - FK guarantees it
        out.append(
            ApprovalOut(
                id=r.id,
                action=r.action,
                status=r.status,
                summary=r.summary,
                payload=r.payload,
                entity_type=r.entity_type,
                entity_id=r.entity_id,
                target_user=ref(r.target_user_id),
                requested_by=requested_by,
                requested_at=r.requested_at,
                request_note=r.request_note,
                decided_by=ref(r.decided_by_id),
                decided_at=r.decided_at,
                decision_note=r.decision_note,
                result=r.result,
            )
        )
    return out
