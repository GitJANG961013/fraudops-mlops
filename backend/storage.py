import os
from datetime import UTC, datetime, timedelta
from secrets import token_bytes
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import (
    JSON, BigInteger, CheckConstraint, Column, DateTime, ForeignKey, Integer, LargeBinary, MetaData, Numeric, String,
    Table, UniqueConstraint, create_engine, event, func, insert, select, update,
)
from sqlalchemy.engine import URL
from sqlalchemy.engine.row import RowMapping
from sqlalchemy.dialects.mysql import BIGINT
from sqlalchemy.exc import IntegrityError

schema = MetaData()
score_policies = Table(
    "score_policies", schema,
    Column("id", Integer, primary_key=True),
    Column("signal", Integer, nullable=False, quote=True),
    Column("auth", Integer, nullable=False),
    Column("block", Integer, nullable=False),
    Column("changed_by", String(64), nullable=False),
    Column("reason", String(500), nullable=False),
    Column("created_at", DateTime, nullable=False),
    Column("request_key", String(32), unique=True),
    Column("previous_id", ForeignKey("score_policies.id"), unique=True),
)
score_policies.append_constraint(CheckConstraint(
    (score_policies.c.signal >= 1) & (score_policies.c.signal < score_policies.c.auth)
    & (score_policies.c.auth < score_policies.c.block) & (score_policies.c.block <= 100),
    name="ck_score_policies_thresholds",
))


@event.listens_for(score_policies, "after_create")
def seed_score_policy(table, db, **_):
    db.execute(insert(table).values(id=1, signal=51, auth=71, block=81, changed_by="system",
                                    reason="Initial checkout policy", created_at=datetime.now(UTC).replace(tzinfo=None)))


transactions = Table(
    "transactions", schema,
    Column("transaction_id", Integer, primary_key=True),
    Column("idempotency_key", String(128), unique=True),
    Column("amount", Numeric(20, 6)),
    Column("currency", String(3)),
    Column("model_features", JSON),
)
predictions = Table(
    "predictions", schema,
    Column("prediction_id", Integer, primary_key=True),
    Column("transaction_id", ForeignKey("transactions.transaction_id")),
    Column("risk_score", Numeric(10, 9)),
    Column("model_version", String(128)),
    Column("prediction_status", String(32)),
)
decisions = Table(
    "decisions", schema,
    Column("decision_id", Integer, primary_key=True),
    Column("prediction_id", ForeignKey("predictions.prediction_id")),
    Column("response_status", String(32)),
    Column("policy_version", String(128)),
    Column("reason", String),
    Column("decided_at", DateTime, nullable=False),
)
challenges = Table(
    "pass_challenges", schema,
    Column("challenge_id", String(32), primary_key=True),
    Column("prediction_id", ForeignKey("predictions.prediction_id")),
    Column("attempt", Integer),
    Column("status", String(16)),
    Column("expires_at", DateTime),
    Column("resolved_at", DateTime),
    UniqueConstraint("prediction_id", "attempt"),
)
email_payment_codes = Table(
    "email_payment_codes", schema,
    Column("challenge_id", String(32), ForeignKey("pass_challenges.challenge_id"), primary_key=True),
    Column("code_digest", LargeBinary(32)),
    Column("failed_attempts", Integer, nullable=False),
)
alert_reads = Table(
    "admin_alert_reads", schema,
    Column("alert_id", ForeignKey("decisions.decision_id"), primary_key=True),
    Column("read_at", DateTime, nullable=False),
)
fraud_labels = Table(
    "fraud_labels", schema,
    Column("transaction_id", ForeignKey("transactions.transaction_id"), primary_key=True),
    Column("is_fraud", Integer, nullable=False),
    Column("labeled_at", DateTime, nullable=False),
)
transaction_review_signals = Table(
    "transaction_review_signals", schema,
    Column("transaction_id", Integer().with_variant(BIGINT(unsigned=True), "mysql"),
           ForeignKey("transactions.transaction_id"), primary_key=True),
    Column("model_version", String(128), nullable=False),
    Column("reasons", JSON, nullable=False),
    Column("detected_at", DateTime, nullable=False),
)
passkey_credentials = Table(
    "passkey_credentials", schema,
    Column("credential_hash", String(64), primary_key=True),
    Column("account_id", String(64), nullable=False, index=True),
    Column("credential_id", LargeBinary, nullable=False),
    Column("public_key", LargeBinary, nullable=False),
    Column("sign_count", BigInteger, nullable=False),
)
passkey_registrations = Table(
    "passkey_registrations", schema,
    Column("request_id", String(32), primary_key=True),
    Column("account_id", String(64), nullable=False),
    Column("challenge", LargeBinary(32), nullable=False),
    Column("expires_at", DateTime, nullable=False, index=True),
)
passkey_transactions = Table(
    "passkey_transactions", schema,
    Column("transaction_id", ForeignKey("transactions.transaction_id"), primary_key=True),
    Column("account_id", String(64), nullable=False),
    Column("challenge", LargeBinary(32)),
)
HIGH_RISK_BLOCK = (decisions.c.response_status == "BLOCKED") & (decisions.c.reason == "HIGH_RISK")
TRANSACTION_ALERT = (decisions.c.response_status == "BLOCKED") & decisions.c.reason.in_(
    ("HIGH_RISK", "EMAIL_OTP_FAILED", "EMAIL_OTP_EXPIRED"),
)
EMAIL_DEMO_ACCOUNT = "fraudops-email-demo"


class PaymentSnapshot(NamedTuple):
    prediction: RowMapping
    decision: RowMapping
    attempts: list[RowMapping]
    passkey: RowMapping | None

    @property
    def authentication_method(self):
        if self.passkey is None:
            return "PASS_MOCK"
        return "EMAIL_OTP" if self.passkey.account_id == EMAIL_DEMO_ACCOUNT else "PASSKEY"


class TransactionMissing(Exception):
    pass


class TransactionConflict(Exception):
    pass


class AlertMissing(Exception):
    pass


def mysql_engine():
    url = URL.create(
        "mysql+pymysql",
        username=os.getenv("FRAUDOPS_DB_USER", "fraudops"),
        password=os.getenv("FRAUDOPS_DB_PASSWORD"),
        host=os.getenv("FRAUDOPS_DB_HOST", "127.0.0.1"),
        port=int(os.getenv("FRAUDOPS_DB_PORT", "3306")),
        database="fraudops",
        query={"charset": "utf8mb4"},
    )
    return create_engine(url, pool_pre_ping=True, connect_args={
        "connect_timeout": 3, "read_timeout": 5, "write_timeout": 5,
        "init_command": "SET time_zone = '+00:00'",
    })


class Store:
    def __init__(self, engine, clock=None):
        self.engine = engine
        self.clock = clock or (lambda: datetime.now(UTC).replace(tzinfo=None))

    def _snapshot(self, db, transaction_id):
        prediction = db.execute(
            select(predictions).where(predictions.c.transaction_id == transaction_id)
            .order_by(predictions.c.prediction_id.desc()).limit(1)
        ).mappings().one_or_none()
        if prediction is None:
            raise TransactionMissing()
        decision = db.execute(
            select(decisions).where(decisions.c.prediction_id == prediction.prediction_id)
            .order_by(decisions.c.decision_id.desc()).limit(1)
        ).mappings().one()
        attempts = db.execute(
            select(challenges).where(challenges.c.prediction_id == prediction.prediction_id)
            .order_by(challenges.c.attempt)
        ).mappings().all()
        passkey = db.execute(
            select(passkey_transactions).where(passkey_transactions.c.transaction_id == transaction_id)
        ).mappings().one_or_none()
        return PaymentSnapshot(prediction, decision, attempts, passkey)

    def _decide(self, db, prediction_id, status, reason, policy):
        db.execute(insert(decisions).values(
            prediction_id=prediction_id, response_status=status, reason=reason, policy_version=policy,
            decided_at=self.clock(),
        ))

    def _issue(self, db, prediction_id, attempt, expires_at):
        db.execute(insert(challenges).values(
            challenge_id=uuid4().hex, prediction_id=prediction_id, attempt=attempt,
            status="PENDING", expires_at=expires_at,
        ))

    def _locked(self, db, transaction_id, account_id=None, *, as_admin=False):
        row = db.execute(
            select(transactions.c.transaction_id)
            .where(transactions.c.transaction_id == transaction_id).with_for_update()
        ).one_or_none()
        if row is None:
            raise TransactionMissing()
        snapshot = self._snapshot(db, transaction_id)
        owner = snapshot.passkey.account_id if snapshot.passkey is not None else None
        if not as_admin and owner != account_id:
            raise TransactionMissing()
        return snapshot

    def _expire(self, db, snapshot, now):
        prediction, decision, attempts, _ = snapshot
        if not attempts or decision.response_status not in {"AUTH_REQUIRED", "AUTH_RETRY_AVAILABLE"}:
            return
        latest = attempts[-1]
        if latest.expires_at > now:
            return
        if latest.status == "PENDING":
            db.execute(update(challenges).where(challenges.c.challenge_id == latest.challenge_id)
                       .values(status="EXPIRED", resolved_at=now))
        can_retry = len(attempts) == 1 and now < attempts[0].expires_at + timedelta(minutes=3)
        status = "AUTH_RETRY_AVAILABLE" if can_retry else "BLOCKED"
        if status != decision.response_status:
            reason = {"PASS_MOCK": "PASS_EXPIRED", "PASSKEY": "PASSKEY_EXPIRED",
                      "EMAIL_OTP": "EMAIL_OTP_EXPIRED"}[snapshot.authentication_method]
            if status == "BLOCKED" and snapshot.authentication_method == "EMAIL_OTP":
                db.execute(update(email_payment_codes).where(email_payment_codes.c.challenge_id == latest.challenge_id)
                           .values(code_digest=None))
            self._decide(db, prediction.prediction_id, status, reason, decision.policy_version)

    def get(self, transaction_id, account_id=None, *, as_admin=False):
        with self.engine.begin() as db:
            self._expire(db, self._locked(db, transaction_id, account_id, as_admin=as_admin), self.clock())
            return self._snapshot(db, transaction_id)

    def find(self, key, payload):
        with self.engine.connect() as db:
            row = db.execute(select(transactions).where(transactions.c.idempotency_key == key)).mappings().one_or_none()
            if row is None:
                return None
            if (row.amount, row.currency, row.model_features) != payload:
                raise TransactionConflict("Idempotency key already used for another request")
            return row.transaction_id

    def create(self, key, payload, score, status, reason, policy, account_id=None):
        amount, currency, features = payload
        try:
            with self.engine.begin() as db:
                transaction_id = db.execute(insert(transactions).values(
                    idempotency_key=key, amount=amount, currency=currency, model_features=features,
                )).inserted_primary_key[0]
                prediction_id = db.execute(insert(predictions).values(
                    transaction_id=transaction_id, risk_score=score.value, model_version=score.version,
                    prediction_status=score.reason,
                )).inserted_primary_key[0]
                if score.review_reasons:
                    db.execute(insert(transaction_review_signals).values(
                        transaction_id=transaction_id, model_version=score.version,
                        reasons=list(score.review_reasons), detected_at=self.clock(),
                    ))
                self._decide(db, prediction_id, status, reason, policy)
                if account_id is not None:
                    # The existing ownership table also scopes demo email checkouts.
                    use_passkey = status == "AUTH_REQUIRED" and account_id != EMAIL_DEMO_ACCOUNT
                    db.execute(insert(passkey_transactions).values(
                        transaction_id=transaction_id, account_id=account_id,
                        challenge=token_bytes(32) if use_passkey else None,
                    ))
                if status == "AUTH_REQUIRED":
                    self._issue(db, prediction_id, 1, self.clock() + timedelta(minutes=3))
                return transaction_id
        except IntegrityError:
            existing = self.find(key, payload)
            if existing is None:
                raise
            return existing

    def retry(self, transaction_id, account_id=None):
        with self.engine.begin() as db:
            snapshot = self.lock_payment_auth(db, transaction_id, account_id)
            return self.retry_payment_auth(db, transaction_id, snapshot)

    def retry_payment_auth(self, db, transaction_id, snapshot):
        if snapshot.decision.response_status != "AUTH_RETRY_AVAILABLE":
            return snapshot
        prediction, decision, attempts, _ = snapshot
        now = self.clock()
        expires_at = min(now + timedelta(minutes=3), attempts[0].expires_at + timedelta(minutes=3))
        if expires_at <= now:
            self._expire(db, snapshot, now)
            return self._snapshot(db, transaction_id)
        self._issue(db, prediction.prediction_id, 2, expires_at)
        if snapshot.authentication_method == "PASSKEY":
            db.execute(update(passkey_transactions)
                       .where(passkey_transactions.c.transaction_id == transaction_id)
                       .values(challenge=token_bytes(32)))
        reason = {"PASS_MOCK": "PASS_RETRY", "PASSKEY": "PASSKEY_RETRY",
                  "EMAIL_OTP": "EMAIL_OTP_RETRY"}[snapshot.authentication_method]
        self._decide(db, prediction.prediction_id, "AUTH_REQUIRED", reason, decision.policy_version)
        return self._snapshot(db, transaction_id)

    def complete(self, transaction_id, challenge_id, outcome):
        with self.engine.begin() as db:
            snapshot = self._locked(db, transaction_id)
            attempts = snapshot.attempts
            if not attempts or attempts[-1].challenge_id != challenge_id:
                raise TransactionMissing()
            now = self.clock()
            self._expire(db, snapshot, now)
            prediction, decision, attempts, _ = self._snapshot(db, transaction_id)
            challenge = attempts[-1]
            if challenge.status == "PENDING" and decision.response_status == "AUTH_REQUIRED":
                result = outcome.upper()
                state = {"verified": "PROCEED", "failed": "BLOCKED", "unavailable": "HELD"}[outcome]
                db.execute(update(challenges).where(challenges.c.challenge_id == challenge_id)
                           .values(status=result, resolved_at=now))
                self._decide(db, prediction.prediction_id, state, "PASS_" + result, decision.policy_version)
            return self._snapshot(db, transaction_id)

    def lock_payment_auth(self, db, transaction_id, account_id):
        snapshot = self._locked(db, transaction_id, account_id)
        self._expire(db, snapshot, self.clock())
        return self._snapshot(db, transaction_id)

    def resolve_email_payment(self, db, transaction_id, snapshot, *, verified):
        now = self.clock()
        latest = snapshot.attempts[-1]
        if latest.expires_at <= now:
            self._expire(db, snapshot, now)
        else:
            result, status = ("VERIFIED", "PROCEED") if verified else ("FAILED", "BLOCKED")
            db.execute(update(challenges).where(challenges.c.challenge_id == latest.challenge_id)
                       .values(status=result, resolved_at=now))
            self._decide(db, snapshot.prediction.prediction_id, status, f"EMAIL_OTP_{result}",
                         snapshot.decision.policy_version)
        return self._snapshot(db, transaction_id)

    def verify_passkey_payment(self, db, transaction_id, snapshot):
        now = self.clock()
        latest = snapshot.attempts[-1]
        if latest.expires_at <= now:
            self._expire(db, snapshot, now)
        else:
            db.execute(update(challenges).where(challenges.c.challenge_id == latest.challenge_id)
                       .values(status="VERIFIED", resolved_at=now))
            db.execute(update(passkey_transactions).where(passkey_transactions.c.transaction_id == transaction_id)
                       .values(challenge=None))
            self._decide(db, snapshot.prediction.prediction_id, "PROCEED", "PASSKEY_VERIFIED",
                         snapshot.decision.policy_version)
        return self._snapshot(db, transaction_id)

    def list_ids(self, limit, before_id, *, review_only=False):
        query = select(transactions.c.transaction_id).where(
            select(predictions.c.prediction_id)
            .where(predictions.c.transaction_id == transactions.c.transaction_id).exists()
        )
        if before_id is not None:
            query = query.where(transactions.c.transaction_id < before_id)
        if review_only:
            query = query.where(
                select(transaction_review_signals.c.transaction_id)
                .where(transaction_review_signals.c.transaction_id == transactions.c.transaction_id).exists()
            )
        with self.engine.connect() as db:
            return db.execute(query.order_by(transactions.c.transaction_id.desc()).limit(limit)).scalars().all()

    def review_details(self, transaction_ids):
        if not transaction_ids:
            return {}
        query = select(
            transactions.c.transaction_id, transaction_review_signals.c.reasons,
            transaction_review_signals.c.model_version.label("review_model_version"),
            transaction_review_signals.c.detected_at, fraud_labels.c.is_fraud, fraud_labels.c.labeled_at,
        ).select_from(
            transactions.outerjoin(transaction_review_signals).outerjoin(fraud_labels)
        ).where(transactions.c.transaction_id.in_(transaction_ids))
        with self.engine.connect() as db:
            return {row.transaction_id: row for row in db.execute(query).mappings()}

    def _alert_query(self):
        return (
            select(
                decisions.c.decision_id.label("alert_id"), predictions.c.transaction_id,
                predictions.c.risk_score, decisions.c.reason, decisions.c.response_status.label("status"),
                decisions.c.decided_at.label("created_at"), alert_reads.c.read_at,
            )
            .select_from(decisions.join(predictions).outerjoin(alert_reads))
            .where(TRANSACTION_ALERT)
        )

    def list_alerts(self, limit, before_id, unread_only):
        query = self._alert_query()
        if unread_only:
            query = query.where(alert_reads.c.read_at.is_(None))
        if before_id is not None:
            query = query.where(decisions.c.decision_id < before_id)
        with self.engine.connect() as db:
            return db.execute(query.order_by(decisions.c.decision_id.desc()).limit(limit)).mappings().all()

    def read_alert(self, alert_id):
        query = self._alert_query().where(decisions.c.decision_id == alert_id)
        try:
            with self.engine.begin() as db:
                alert = db.execute(query).mappings().one_or_none()
                if alert is None:
                    raise AlertMissing()
                if alert.read_at is not None:
                    return alert
                db.execute(insert(alert_reads).values(alert_id=alert_id, read_at=self.clock()))
                return db.execute(query).mappings().one()
        except IntegrityError:
            # Another request may have marked this alert as read after our SELECT.
            with self.engine.connect() as db:
                alert = db.execute(query).mappings().one_or_none()
            if alert is None or alert.read_at is None:
                raise
            return alert

    def dashboard(self, start_utc, end_utc):
        decisions_today = (decisions.c.decided_at >= start_utc) & (decisions.c.decided_at < end_utc)
        risk_count = select(func.count(predictions.c.transaction_id.distinct())).select_from(
            decisions.join(predictions)
        ).where(decisions_today, decisions.c.reason.in_(
            ("RISK_SIGNAL", "PASS_REQUIRED", "PASSKEY_REQUIRED", "EMAIL_OTP_REQUIRED", "HIGH_RISK"),
        ))
        confirmed_count = select(func.count(fraud_labels.c.labeled_at)).where(
            fraud_labels.c.is_fraud == 1, fraud_labels.c.labeled_at >= start_utc,
            fraud_labels.c.labeled_at < end_utc,
        )
        blocked_count = select(func.count(predictions.c.transaction_id.distinct())).select_from(
            decisions.join(predictions)
        ).where(decisions_today, HIGH_RISK_BLOCK)
        unread_count = select(func.count()).select_from(decisions.outerjoin(alert_reads)).where(
            TRANSACTION_ALERT, alert_reads.c.read_at.is_(None),
        )
        query = select(
            risk_count.scalar_subquery().label("risk_detected_count"),
            confirmed_count.scalar_subquery().label("confirmed_fraud_count"),
            blocked_count.scalar_subquery().label("high_risk_blocked_count"),
            unread_count.scalar_subquery().label("unread_alert_count"),
        )
        latest_decisions = select(func.max(decisions.c.decision_id).label("decision_id")).select_from(
            decisions.join(predictions)
        ).where(decisions_today).group_by(predictions.c.transaction_id).subquery()
        status_query = select(decisions.c.response_status, func.count()).select_from(
            decisions.join(latest_decisions, decisions.c.decision_id == latest_decisions.c.decision_id)
        ).group_by(decisions.c.response_status)
        with self.engine.connect() as db:
            totals = dict(db.execute(query).mappings().one())
            status_counts = {status: count for status, count in db.execute(status_query)}
        totals["decision_counts"] = {
            "PROCEED": status_counts.get("PROCEED", 0),
            "AUTH_REQUIRED": status_counts.get("AUTH_REQUIRED", 0) + status_counts.get("AUTH_RETRY_AVAILABLE", 0),
            "BLOCKED": status_counts.get("BLOCKED", 0),
            "HELD": status_counts.get("HELD", 0),
        }
        return totals
