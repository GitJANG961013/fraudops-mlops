import hashlib
import logging
import os
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictFloat, StrictInt, StrictStr, field_validator
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend.scoring import DemoScorer, MLflowScorer, Score
from backend.storage import (
    AlertMissing, Store, TransactionConflict, TransactionMissing, alert_reads, challenges,
    fraud_labels, mysql_engine,
)

LOGGER = logging.getLogger(__name__)
BLOCK_THRESHOLD = Decimal("0.81")
POLICY_VERSION = "draft-v1-block-81"
KST = timezone(timedelta(hours=9), name="KST")
FeatureValue = StrictInt | StrictFloat | StrictStr | None


class Payment(BaseModel):
    amount: Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=6, allow_inf_nan=False)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    features: dict[str, FeatureValue] = Field(default_factory=dict)

    @field_validator("features")
    @classmethod
    def validate_features(cls, features):
        excluded = {"isfraud", "fraud_label", "label_status", "transactionid", "transactionamt"}
        if any(key.casefold() in excluded for key in features):
            raise ValueError("Send scoring features only; amount belongs in the amount field")
        if any(isinstance(value, float) and not (-float("inf") < value < float("inf")) for value in features.values()):
            raise ValueError("Use null for unavailable features")
        return features


class PassResult(BaseModel):
    result: Literal["verified", "failed", "unavailable"]


def choose_action(score):
    if score.value is None:
        return "HELD", score.reason
    if score.value >= BLOCK_THRESHOLD:
        return "BLOCKED", "HIGH_RISK"
    if score.value >= Decimal("0.71"):
        return "AUTH_REQUIRED", "PASS_REQUIRED"
    if score.value >= Decimal("0.51"):
        return "PROCEED", "RISK_SIGNAL"
    return "PROCEED", "LOW_RISK"


def serialize(transaction_id, snapshot, *, show_challenge=True):
    prediction, decision, attempts = snapshot
    latest = attempts[-1] if attempts else None
    active = latest is not None and latest.status == "PENDING"
    return {
        "transaction_id": transaction_id,
        "risk_score": float(prediction.risk_score * 100) if prediction.risk_score is not None else None,
        "status": decision.response_status,
        "reason": decision.reason,
        "model_version": prediction.model_version if prediction.model_version != "unresolved" else None,
        "policy_version": decision.policy_version,
        "authentication": {
            "method": "PASS_MOCK",
            "status": latest.status,
            "attempt": latest.attempt,
            "expires_at": latest.expires_at.replace(tzinfo=UTC).isoformat(),
            **({"challenge_id": latest.challenge_id} if active and show_challenge else {}),
        } if latest else None,
    }


def serialize_alert(alert):
    return {
        **alert,
        "risk_score": float(alert.risk_score * 100) if alert.risk_score is not None else None,
        "created_at": alert.created_at.replace(tzinfo=UTC).isoformat(),
        "read_at": alert.read_at.replace(tzinfo=UTC).isoformat() if alert.read_at else None,
    }


def create_app(*, store=None, scorer=None):
    store = store if store is not None else Store(mysql_engine())
    if scorer is None:
        if os.getenv("FRAUDOPS_DEMO_SCORER") == "1":
            scorer = DemoScorer()
        else:
            scorer = MLflowScorer(
                os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000"),
                Path(os.getenv("FRAUDOPS_MODEL_ARTIFACTS", "ml/artifacts")),
            )

    @asynccontextmanager
    async def lifespan(_):
        yield
        if hasattr(scorer, "close"):
            scorer.close()
        store.engine.dispose()

    app = FastAPI(title="FraudOps backend", lifespan=lifespan)

    def require_key(variable):
        def check(x_api_key: Annotated[str | None, Header()] = None):
            expected = os.getenv(variable)
            if not expected:
                raise HTTPException(503, "Integration key is not configured")
            if x_api_key is None or not secrets.compare_digest(x_api_key.encode(), expected.encode()):
                raise HTTPException(401, "Invalid integration key")
        return check

    pg = Depends(require_key("FRAUDOPS_PG_KEY"))
    admin = Depends(require_key("FRAUDOPS_ADMIN_KEY"))

    @app.exception_handler(TransactionMissing)
    async def missing(_, __):
        return JSONResponse(status_code=404, content={"detail": "Transaction or challenge not found"})

    @app.exception_handler(TransactionConflict)
    async def conflict(_, error):
        return JSONResponse(status_code=409, content={"detail": str(error)})

    @app.exception_handler(AlertMissing)
    async def missing_alert(_, __):
        return JSONResponse(status_code=404, content={"detail": "Alert not found"})

    @app.exception_handler(SQLAlchemyError)
    async def database_failure(request: Request, error):
        request_id = getattr(request.state, "request_id", uuid4().hex)
        LOGGER.error("database_failed request_id=%s error_type=%s", request_id, type(error).__name__)
        return JSONResponse(status_code=503, content={"detail": "Database unavailable", "request_id": request_id})

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready():
        with store.engine.connect() as db:
            db.execute(select(challenges.c.challenge_id).limit(1))
            db.execute(select(alert_reads.c.alert_id).limit(1))
            db.execute(select(fraud_labels.c.is_fraud, fraud_labels.c.labeled_at).limit(1))
        return {"database": "ready"}

    @app.post("/transactions", dependencies=[pg])
    def submit(
        request: Request, payment: Payment,
        idempotency_key: Annotated[str, Header(min_length=1, max_length=128)],
    ):
        request.state.request_id = uuid4().hex
        key = hashlib.sha256(idempotency_key.encode()).hexdigest()
        payload = (payment.amount, payment.currency, payment.features)
        transaction_id = store.find(key, payload)
        if transaction_id is None:
            score = scorer.score(payment.amount, payment.features)
            if score.value is not None:
                score = Score(score.value.quantize(Decimal("0.000000001"), rounding=ROUND_DOWN),
                              score.version, score.reason)
            status, reason = choose_action(score)
            transaction_id = store.create(key, payload, score, status, reason, POLICY_VERSION)
            if status == "HELD":
                LOGGER.warning("prediction_held request_id=%s transaction_id=%s reason=%s version=%s policy=%s",
                               request.state.request_id, transaction_id, reason, score.version, POLICY_VERSION)
        return serialize(transaction_id, store.get(transaction_id))

    @app.get("/transactions/{transaction_id}", dependencies=[pg])
    def status(transaction_id: int):
        return serialize(transaction_id, store.get(transaction_id))

    @app.post("/transactions/{transaction_id}/pass/retry", dependencies=[pg])
    def retry(transaction_id: int):
        return serialize(transaction_id, store.retry(transaction_id))

    @app.post("/demo/pass/{transaction_id}/{challenge_id}",
              dependencies=[Depends(require_key("FRAUDOPS_PASS_DEMO_KEY"))])
    def pass_result(transaction_id: int, challenge_id: str, outcome: PassResult):
        return serialize(transaction_id, store.complete(
            transaction_id, challenge_id, outcome.result,
        ), show_challenge=False)

    @app.get("/admin/transactions", dependencies=[admin])
    def list_transactions(limit: Annotated[int, Query(ge=1, le=100)] = 25, before_id: int | None = None):
        ids = store.list_ids(limit, before_id)
        return {"items": [serialize(tx_id, store.get(tx_id), show_challenge=False) for tx_id in ids],
                "next_before_id": ids[-1] if len(ids) == limit else None}

    @app.get("/admin/transactions/{transaction_id}", dependencies=[admin])
    def admin_transaction(transaction_id: int):
        return serialize(transaction_id, store.get(transaction_id), show_challenge=False)

    @app.get("/admin/alerts", dependencies=[admin])
    def admin_alerts(
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: int | None = None,
        unread_only: bool = True,
    ):
        alerts = store.list_alerts(limit, before_id, unread_only)
        return {
            "items": [serialize_alert(alert) for alert in alerts],
            "next_before_id": alerts[-1].alert_id if len(alerts) == limit else None,
        }

    @app.post("/admin/alerts/{alert_id}/read", dependencies=[admin])
    def read_admin_alert(alert_id: int):
        return serialize_alert(store.read_alert(alert_id))

    @app.get("/admin/dashboard", dependencies=[admin])
    def admin_dashboard(day: Annotated[date | None, Query(gt=date.min, lt=date.max)] = None):
        if day is None:
            day = store.clock().replace(tzinfo=UTC).astimezone(KST).date()
        start_utc = datetime.combine(day, time.min, KST).astimezone(UTC).replace(tzinfo=None)
        return {
            "date": day.isoformat(),
            "timezone": "Asia/Seoul",
            **store.dashboard(start_utc, start_utc + timedelta(days=1)),
        }

    return app


app = create_app()
