from datetime import UTC
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError

from backend.storage import score_policies


PolicyScore = Annotated[int, Field(strict=True, ge=1, le=100)]


class PolicyChange(BaseModel):
    expected_id: Annotated[int, Field(strict=True, ge=1)]
    signal: PolicyScore
    auth: PolicyScore
    block: PolicyScore
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]

    @model_validator(mode="after")
    def validate_order(self):
        if not self.signal < self.auth < self.block:
            raise ValueError("Thresholds must satisfy signal < auth < block")
        return self


def policies_query(limit):
    return select(score_policies).order_by(score_policies.c.id.desc()).limit(limit)


def policy_version(policy):
    return f"v{policy.id}-{policy.signal}-{policy.auth}-{policy.block}"


def serialize_policy(policy):
    return {
        "id": policy.id,
        "policy_version": policy_version(policy),
        "signal": policy.signal,
        "auth": policy.auth,
        "block": policy.block,
        "changed_by": policy.changed_by,
        "reason": policy.reason,
        "created_at": policy.created_at.replace(tzinfo=UTC).isoformat(),
    }


def policy_history(engine):
    with engine.connect() as db:
        rows = db.execute(policies_query(25)).mappings().all()
    if not rows:
        raise HTTPException(503, "Score policy is unavailable")
    history = [serialize_policy(row) for row in rows]
    return {"current": history[0], "history": history}


def require_current_policy(db):
    policy = db.execute(policies_query(1)).mappings().one_or_none()
    if policy is None:
        raise HTTPException(503, "Score policy is unavailable")
    return policy


def change_policy(store, key, actor, change):
    by_key = select(score_policies).where(score_policies.c.request_key == key)
    values = change.model_dump(exclude={"expected_id"})
    values.update(previous_id=change.expected_id, changed_by=actor)

    def replay(db):
        existing = db.execute(by_key).mappings().one_or_none()
        if existing is not None and any(existing[field] != value for field, value in values.items()):
            raise HTTPException(409, "Idempotency key already has a different policy change")
        return existing

    with store.engine.connect() as db:
        existing = replay(db)
        if existing is not None:
            return serialize_policy(existing)
        current = require_current_policy(db)
        if current.id != change.expected_id:
            raise HTTPException(409, "Score policy has changed")
        if (current.signal, current.auth, current.block) == (change.signal, change.auth, change.block):
            raise HTTPException(422, "Thresholds match the current policy")

    try:
        with store.engine.begin() as db:
            db.execute(insert(score_policies).values(**values, request_key=key, created_at=store.clock()))
            return serialize_policy(db.execute(by_key).mappings().one())
    except IntegrityError:
        # The unique predecessor also protects appends from different FastAPI instances.
        with store.engine.connect() as db:
            existing = replay(db)
            if existing is not None:
                return serialize_policy(existing)
            if require_current_policy(db).id != change.expected_id:
                raise HTTPException(409, "Score policy has changed") from None
        raise
