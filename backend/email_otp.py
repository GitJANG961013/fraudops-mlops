import hmac
import logging
import os
import secrets
import smtplib
import ssl
from contextlib import closing
from email.headerregistry import Address
from email.message import EmailMessage

from fastapi import HTTPException
from sqlalchemy import insert, select, update

from backend.storage import EMAIL_DEMO_ACCOUNT, email_payment_codes

LOGGER = logging.getLogger(__name__)
MAX_ATTEMPTS = 5


class EmailOTP:
    def __init__(self, store):
        self.store = store
        token = os.environ.get("FRAUDOPS_EMAIL_DEMO_TOKEN", "")
        if len(token) < 32 or any(char.isspace() for char in token):
            raise ValueError("Set a randomly generated FRAUDOPS_EMAIL_DEMO_TOKEN")
        self.token = token.encode()
        self.recipient = Address(addr_spec=os.environ["FRAUDOPS_EMAIL_DEMO_ADDRESS"])
        self.sender = Address(addr_spec=os.environ["FRAUDOPS_SMTP_FROM"])
        if not all(address.username and address.domain and address.addr_spec.isascii()
                   for address in (self.recipient, self.sender)):
            raise ValueError("Set valid ASCII email addresses for the sender and demo account")
        self.host = os.environ["FRAUDOPS_SMTP_HOST"]
        self.port = int(os.getenv("FRAUDOPS_SMTP_PORT", "465"))
        self.username = os.environ["FRAUDOPS_SMTP_USER"]
        self.password = os.environ["FRAUDOPS_SMTP_PASSWORD"]

    @property
    def email_hint(self):
        return f"{self.recipient.username[0]}***@{self.recipient.domain}"

    def account(self, authorization):
        scheme, _, token = (authorization or "").partition(" ")
        if scheme.casefold() != "bearer" or not secrets.compare_digest(token.encode(), self.token):
            raise HTTPException(401, "Demo account authentication required")
        return EMAIL_DEMO_ACCOUNT

    def _digest(self, challenge_id, code):
        return hmac.digest(self.token, f"email-payment:{challenge_id}:{code}".encode(), "sha256")

    def _deliver(self, transaction_id, code):
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = self.recipient
        message["Subject"] = "FraudOps 결제 인증번호"
        message.set_content(f"거래 {transaction_id}의 인증번호는 {code}입니다. 결제 화면의 남은 시간 안에 입력하세요.")
        connection = smtplib.SMTP_SSL(self.host, self.port, timeout=5, context=ssl.create_default_context())
        with closing(connection) as smtp:
            smtp.login(self.username, self.password)
            smtp.send_message(message)

    def send(self, transaction_id, account_id, *, retry=False):
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id, account_id)
            if retry:
                if snapshot.decision.response_status != "AUTH_RETRY_AVAILABLE":
                    return snapshot
                snapshot = self.store.retry_payment_auth(db, transaction_id, snapshot)
            if snapshot.decision.response_status != "AUTH_REQUIRED":
                return snapshot
            challenge_id = snapshot.attempts[-1].challenge_id
            records = email_payment_codes.c
            if db.scalar(select(records.challenge_id).where(records.challenge_id == challenge_id)) is not None:
                return snapshot
            previous_id = snapshot.attempts[0].challenge_id
            previous_digest = db.scalar(select(records.code_digest).where(records.challenge_id == previous_id))
            code = f"{secrets.randbelow(1_000_000):06d}"
            while previous_digest is not None and hmac.compare_digest(previous_digest, self._digest(previous_id, code)):
                code = f"{secrets.randbelow(1_000_000):06d}"
            db.execute(insert(email_payment_codes).values(
                challenge_id=challenge_id, code_digest=self._digest(challenge_id, code), failed_attempts=0,
            ))
            if previous_id != challenge_id:
                db.execute(update(email_payment_codes).where(records.challenge_id == previous_id).values(code_digest=None))
            try:
                self._deliver(transaction_id, code)
            except OSError as error:
                LOGGER.warning("email_otp_delivery_failed transaction_id=%s error_type=%s",
                               transaction_id, type(error).__name__)
                raise HTTPException(503, "Email delivery unavailable") from error
            return self.store.lock_payment_auth(db, transaction_id, account_id)

    def verify(self, transaction_id, account_id, challenge_id, code):
        attempts_remaining = None
        with self.store.engine.begin() as db:
            snapshot = self.store.lock_payment_auth(db, transaction_id, account_id)
            if not snapshot.attempts or snapshot.attempts[-1].challenge_id != challenge_id:
                raise HTTPException(409, "Email challenge does not match this transaction")
            if snapshot.decision.response_status != "AUTH_REQUIRED":
                return snapshot
            records = email_payment_codes.c
            record = db.execute(select(email_payment_codes).where(records.challenge_id == challenge_id)).mappings().one_or_none()
            if record is None or record.code_digest is None:
                raise HTTPException(409, "Send the email code first")
            verified = hmac.compare_digest(record.code_digest, self._digest(challenge_id, code))
            failed_attempts = record.failed_attempts + int(not verified)
            if verified or failed_attempts >= MAX_ATTEMPTS:
                snapshot = self.store.resolve_email_payment(db, transaction_id, snapshot, verified=verified)
                db.execute(update(email_payment_codes).where(records.challenge_id == challenge_id)
                           .values(code_digest=None, failed_attempts=failed_attempts))
            else:
                db.execute(update(email_payment_codes).where(records.challenge_id == challenge_id)
                           .values(failed_attempts=failed_attempts))
                attempts_remaining = MAX_ATTEMPTS - failed_attempts
        if attempts_remaining is not None:
            raise HTTPException(422, {"code": "INVALID_EMAIL_OTP", "attempts_remaining": attempts_remaining})
        return snapshot
