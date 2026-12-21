import hashlib
import logging
import os
import secrets
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta, timezone
from decimal import ROUND_DOWN, Decimal
from pathlib import Path
from typing import Annotated, Any, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi import Path as PathParameter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictFloat, StrictInt, StrictStr, field_validator
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from backend.email_otp import EmailOTP
from backend import model_rollout
from backend.passkeys import Passkeys
from backend.retraining import AirflowRetraining, KEY_PATTERN, RetrainingRequest
from backend.score_policy import PolicyChange, change_policy, policy_history, policy_version, require_current_policy
from backend.scoring import DemoScorer, MLflowScorer
from backend.storage import (
    AlertMissing, Store, TransactionConflict, TransactionMissing, alert_reads, challenges,
    email_payment_codes, fraud_labels, mysql_engine, passkey_credentials, passkey_registrations, passkey_transactions,
    transaction_review_signals,
)

LOGGER = logging.getLogger(__name__)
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


class PasskeyRegistration(BaseModel):
    request_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    credential: dict[str, Any]


class PasskeyResponse(BaseModel):
    challenge_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    credential: dict[str, Any]


class EmailOTPResponse(BaseModel):
    challenge_id: Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
    code: Annotated[StrictStr, Field(pattern=r"^[0-9]{6}$")]


def choose_action(score, policy):
    if score.value is None:
        return "HELD", score.reason
    points = score.value * 100
    if points >= policy.block:
        return "BLOCKED", "HIGH_RISK"
    if points >= policy.auth:
        return "AUTH_REQUIRED", "PASS_REQUIRED"
    if points >= policy.signal:
        return "PROCEED", "RISK_SIGNAL"
    return "PROCEED", "LOW_RISK"


def serialize(transaction_id, snapshot, *, show_challenge=True, email_hint=None):
    prediction, decision, attempts, _ = snapshot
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
            "method": snapshot.authentication_method,
            "status": latest.status,
            "attempt": latest.attempt,
            "expires_at": latest.expires_at.replace(tzinfo=UTC).isoformat(),
            **({"challenge_id": latest.challenge_id} if active and show_challenge else {}),
            **({"email_hint": email_hint} if email_hint is not None else {}),
        } if latest else None,
    }


def serialize_alert(alert):
    return {
        **alert,
        "risk_score": float(alert.risk_score * 100) if alert.risk_score is not None else None,
        "created_at": alert.created_at.replace(tzinfo=UTC).isoformat(),
        "read_at": alert.read_at.replace(tzinfo=UTC).isoformat() if alert.read_at else None,
    }


def serialize_review(row):
    confirmed = row is not None and row.is_fraud in (0, 1) and row.labeled_at is not None
    return {
        "review_reasons": row.reasons if row is not None else [],
        "review_model_version": row.review_model_version if row is not None else None,
        "review_detected_at": row.detected_at.replace(tzinfo=UTC).isoformat()
        if row is not None and row.detected_at is not None else None,
        "label_status": "confirmed" if confirmed else "pending",
        "is_fraud": bool(row.is_fraud) if confirmed else None,
        "labeled_at": row.labeled_at.replace(tzinfo=UTC).isoformat() if confirmed else None,
    }


def create_app(*, store=None, scorer=None, admin_sessions=None, retraining=None):
    store = store if store is not None else Store(mysql_engine())
    retraining = retraining if retraining is not None else AirflowRetraining()
    passkeys = Passkeys.from_env(store)
    email_otp = EmailOTP(store) if os.getenv("FRAUDOPS_AUTH_METHOD") == "EMAIL_OTP" else None
    checkout_auth = email_otp or passkeys
    if scorer is None:
        if os.getenv("FRAUDOPS_DEMO_SCORER") == "1":
            scorer = DemoScorer()
        else:
            scorer = MLflowScorer(
                os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000"),
                Path(os.getenv("FRAUDOPS_MODEL_ARTIFACTS", "ml/artifacts/models")),
                timeout=float(os.getenv("FRAUDOPS_MODEL_TIMEOUT_SECONDS", "3")),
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
    if admin_sessions is None:
        admin = Depends(require_key("FRAUDOPS_ADMIN_KEY"))
    else:
        admin = Depends(admin_sessions.require_session)
        admin_sessions.install(app)

        @app.middleware("http")
        async def prevent_admin_caching(request: Request, call_next):
            response = await call_next(request)
            if request.url.path.startswith("/admin/"):
                response.headers["Cache-Control"] = "no-store"
            return response

    def passkey_account(authorization: Annotated[str | None, Header()] = None):
        if passkeys is None:
            raise HTTPException(404, "Passkey authentication is disabled")
        return passkeys.account(authorization)

    def payment_account(authorization: Annotated[str | None, Header()] = None):
        return None if checkout_auth is None else checkout_auth.account(authorization)

    def policy_admin(request: Request):
        if admin_sessions is None:
            raise HTTPException(401, "Admin session required")
        return admin_sessions.require_session(request)

    def email_account(authorization: Annotated[str | None, Header()] = None):
        if email_otp is None:
            raise HTTPException(404, "Email authentication is disabled")
        return email_otp.account(authorization)

    def checkout_response(transaction_id, snapshot):
        email_hint = email_otp.email_hint if email_otp is not None else None
        return serialize(transaction_id, snapshot, email_hint=email_hint)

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
            require_current_policy(db)
            db.execute(select(challenges.c.challenge_id).limit(1))
            db.execute(select(alert_reads.c.alert_id).limit(1))
            db.execute(select(fraud_labels.c.transaction_id, fraud_labels.c.is_fraud, fraud_labels.c.labeled_at).limit(1))
            db.execute(select(transaction_review_signals.c.transaction_id).limit(1))
            db.execute(select(passkey_transactions.c.transaction_id).limit(1))
            if passkeys is not None:
                db.execute(select(passkey_credentials.c.credential_hash).limit(1))
                db.execute(select(passkey_registrations.c.request_id).limit(1))
            if email_otp is not None:
                db.execute(select(email_payment_codes.c.challenge_id).limit(1))
        return {"database": "ready"}

    @app.post("/transactions", dependencies=[pg])
    def submit(
        request: Request, payment: Payment,
        idempotency_key: Annotated[str, Header(min_length=1, max_length=128)],
        account_id: Annotated[str | None, Depends(payment_account)],
    ):
        request.state.request_id = uuid4().hex
        scope = idempotency_key if account_id is None else f"{account_id}\0{idempotency_key}"
        key = hashlib.sha256(scope.encode()).hexdigest()
        payload = (payment.amount, payment.currency, payment.features)
        transaction_id = store.find(key, payload)
        if transaction_id is None:
            with store.engine.connect() as db:
                policy = require_current_policy(db)
            version = policy_version(policy)
            score = scorer.score(payment.amount, payment.features, currency=payment.currency)
            if score.value is not None:
                score = replace(score, value=score.value.quantize(Decimal("0.000000001"), rounding=ROUND_DOWN))
            status, reason = choose_action(score, policy)
            if status == "AUTH_REQUIRED" and account_id is not None:
                reason = "EMAIL_OTP_REQUIRED" if email_otp is not None else "PASSKEY_REQUIRED"
            transaction_id = store.create(key, payload, score, status, reason, version, account_id)
            if status == "HELD":
                LOGGER.warning("prediction_held request_id=%s transaction_id=%s reason=%s version=%s policy=%s",
                               request.state.request_id, transaction_id, reason, score.version, version)
        return checkout_response(transaction_id, store.get(transaction_id, account_id))

    @app.get("/transactions/{transaction_id}", dependencies=[pg])
    def status(transaction_id: int, account_id: Annotated[str | None, Depends(payment_account)]):
        return checkout_response(transaction_id, store.get(transaction_id, account_id))

    @app.post("/transactions/{transaction_id}/pass/retry", dependencies=[pg])
    def retry(transaction_id: int):
        if checkout_auth is not None:
            raise HTTPException(404, "Mock PASS authentication is disabled")
        return serialize(transaction_id, store.retry(transaction_id))

    @app.post("/demo/pass/{transaction_id}/{challenge_id}",
              dependencies=[Depends(require_key("FRAUDOPS_PASS_DEMO_KEY"))])
    def pass_result(transaction_id: int, challenge_id: str, outcome: PassResult):
        if checkout_auth is not None:
            raise HTTPException(404, "Mock PASS authentication is disabled")
        return serialize(transaction_id, store.complete(
            transaction_id, challenge_id, outcome.result,
        ), show_challenge=False)

    @app.post("/transactions/{transaction_id}/email/send", dependencies=[pg])
    def send_email_code(transaction_id: int, account_id: Annotated[str, Depends(email_account)]):
        return checkout_response(transaction_id, email_otp.send(transaction_id, account_id))

    @app.post("/transactions/{transaction_id}/email/verify", dependencies=[pg])
    def verify_email_code(
        transaction_id: int, response: EmailOTPResponse, account_id: Annotated[str, Depends(email_account)],
    ):
        return checkout_response(transaction_id, email_otp.verify(
            transaction_id, account_id, response.challenge_id, response.code,
        ))

    @app.post("/transactions/{transaction_id}/email/retry", dependencies=[pg])
    def resend_email_code(transaction_id: int, account_id: Annotated[str, Depends(email_account)]):
        return checkout_response(transaction_id, email_otp.send(transaction_id, account_id, retry=True))

    @app.post("/passkeys/register/options")
    def passkey_registration_options(account_id: Annotated[str, Depends(passkey_account)]):
        return passkeys.registration_options(account_id)

    @app.post("/passkeys/register/verify")
    def register_passkey(registration: PasskeyRegistration, account_id: Annotated[str, Depends(passkey_account)]):
        return passkeys.register(account_id, registration.request_id, registration.credential)

    @app.post("/transactions/{transaction_id}/passkey/options", dependencies=[pg])
    def payment_passkey_options(transaction_id: int, account_id: Annotated[str, Depends(passkey_account)]):
        return passkeys.payment_options(transaction_id, account_id)

    @app.post("/transactions/{transaction_id}/passkey/verify", dependencies=[pg])
    def verify_payment_passkey(
        transaction_id: int, response: PasskeyResponse, account_id: Annotated[str, Depends(passkey_account)],
    ):
        return serialize(transaction_id, passkeys.verify_payment(
            transaction_id, account_id, response.challenge_id, response.credential,
        ))

    @app.post("/transactions/{transaction_id}/passkey/retry", dependencies=[pg])
    def retry_payment_passkey(transaction_id: int, account_id: Annotated[str, Depends(passkey_account)]):
        return serialize(transaction_id, store.retry(transaction_id, account_id))

    @app.get("/admin/policy", dependencies=[Depends(policy_admin)])
    def admin_score_policy():
        return policy_history(store.engine)

    @app.post("/admin/policy")
    def admin_change_policy(
        payload: PolicyChange,
        idempotency_key: Annotated[str, Header(pattern=KEY_PATTERN)],
        actor: Annotated[dict[str, str], Depends(policy_admin)],
    ):
        return change_policy(store, idempotency_key, actor["username"], payload)

    @app.post("/admin/retraining/requests", status_code=202, dependencies=[admin])
    def request_retraining(payload: RetrainingRequest, idempotency_key: Annotated[str, Header(pattern=KEY_PATTERN)]):
        def validate_selection(ids):
            reviews = store.review_details(ids)
            if any(serialize_review(reviews.get(tx_id))["label_status"] != "confirmed" for tx_id in ids):
                raise HTTPException(422, "Select only confirmed transactions")

        return retraining.submit(idempotency_key, payload, validate_selection)

    @app.get("/admin/retraining/requests", dependencies=[admin])
    def retraining_requests():
        return retraining.list_runs()

    @app.get("/admin/retraining/requests/{key}", dependencies=[admin])
    def retraining_request(key: Annotated[str, PathParameter(pattern=KEY_PATTERN)]):
        return retraining.get_run(key)

    @app.get("/admin/monitoring/drift", dependencies=[admin])
    def admin_drift_report():
        return retraining.get_drift_report()

    @app.get("/admin/models/current", dependencies=[admin])
    def admin_current_model():
        if isinstance(scorer, MLflowScorer):
            return scorer.model_info()
        return {"model_name": "fraud-model", "registry_version": None, "challenger_version": None, "serving": None}

    rollout_enabled = os.getenv("FRAUDOPS_MODEL_ROLLOUT_ENABLED") == "1" and admin_sessions is not None

    @app.get("/admin/models/transitions", dependencies=[admin])
    def admin_model_transitions():
        if not rollout_enabled:
            return {"enabled": False, "items": []}
        with store.engine.connect() as db:
            return {"enabled": True, "items": model_rollout.history(db)}

    @app.post("/admin/models/transitions", status_code=202)
    def admin_request_model_transition(request: Request, payload: model_rollout.TransitionRequest,
                                       idempotency_key: Annotated[str, Header(pattern=KEY_PATTERN)]):
        if not rollout_enabled:
            raise HTTPException(503, "Model transitions are disabled")
        actor = admin_sessions.require_session(request)["username"]
        return model_rollout.submit(store.engine, idempotency_key, actor, payload)

    @app.get("/admin/transactions", dependencies=[admin])
    def list_transactions(
        limit: Annotated[int, Query(ge=1, le=100)] = 25,
        before_id: int | None = None,
        review_only: bool = False,
    ):
        ids = store.list_ids(limit, before_id, review_only=review_only)
        reviews = store.review_details(ids) if review_only else {}
        return {
            "items": [
                {**serialize(tx_id, store.get(tx_id, as_admin=True), show_challenge=False),
                 **(serialize_review(reviews.get(tx_id)) if review_only else {})}
                for tx_id in ids
            ],
            "next_before_id": ids[-1] if len(ids) == limit else None,
        }

    @app.get("/admin/transactions/{transaction_id}", dependencies=[admin])
    def admin_transaction(transaction_id: int, include_review: bool = False):
        snapshot = store.get(transaction_id, as_admin=True)
        payload = serialize(transaction_id, snapshot, show_challenge=False)
        if not include_review:
            return payload
        review = store.review_details([transaction_id]).get(transaction_id)
        return {**payload, **serialize_review(review)}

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
