from hashlib import pbkdf2_hmac, sha256
from secrets import compare_digest, token_bytes, token_urlsafe
from threading import Lock
from time import monotonic
from typing import Annotated

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr


COOKIE_NAME = "fraudops_admin_session"
SESSION_SECONDS = 3600
LOGIN_WINDOW_SECONDS = 60
LOGIN_ATTEMPTS = 8
MAX_SESSIONS = 64


class AdminLogin(BaseModel):
    username: Annotated[str, Field(max_length=64)]
    password: Annotated[SecretStr, Field(max_length=128)]


class MemoryAdminState:
    """Administrator state for the single-process team test API."""

    def __init__(self):
        self.lock = Lock()
        self.sessions: dict[bytes, float] = {}
        self.attempts: list[float] = []

    def record_attempt(self):
        with self.lock:
            now = monotonic()
            self.attempts = [attempt for attempt in self.attempts if now - attempt < LOGIN_WINDOW_SECONDS]
            if len(self.attempts) >= LOGIN_ATTEMPTS:
                return False
            self.attempts.append(now)
            return True

    def contains(self, digest):
        with self.lock:
            if self.sessions.get(digest, 0) > monotonic():
                return True
            self.sessions.pop(digest, None)
            return False

    def create(self, digest, prior):
        with self.lock:
            now = monotonic()
            self.sessions = {key: expires for key, expires in self.sessions.items() if expires > now}
            self.sessions.pop(prior, None)
            if len(self.sessions) >= MAX_SESSIONS:
                self.sessions.pop(next(iter(self.sessions)))
            self.sessions[digest] = now + SESSION_SECONDS

    def revoke(self, digest):
        with self.lock:
            self.sessions.pop(digest, None)


class AdminSessions:
    def __init__(self, username: str, password: str, *, origins: set[str], secure_cookie: bool, state=None):
        self.username = username
        self.salt = token_bytes(16)
        self.password_hash = self.hash_password(password)
        self.origins = frozenset(origins)
        self.secure_cookie = secure_cookie
        self.state = state if state is not None else MemoryAdminState()

    def hash_password(self, password: str) -> bytes:
        return pbkdf2_hmac("sha256", password.encode(), self.salt, 600_000)

    def verify_origin(self, request: Request) -> None:
        origin = request.headers.get("origin")
        if origin is not None and origin not in self.origins:
            raise HTTPException(403, "Untrusted request origin")
        if origin is None and request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Untrusted request origin")

    def require_session(self, request: Request) -> dict[str, str]:
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            self.verify_origin(request)
        digest = sha256(request.cookies.get(COOKIE_NAME, "").encode()).digest()
        if not self.state.contains(digest):
            raise HTTPException(401, "Admin session required")
        return {"username": self.username}

    def install(self, app: FastAPI) -> None:
        @app.post("/admin/login")
        def login(credentials: AdminLogin, request: Request, response: Response):
            self.verify_origin(request)
            if not self.state.record_attempt():
                raise HTTPException(429, "Too many login attempts",
                                    headers={"Retry-After": str(LOGIN_WINDOW_SECONDS)})

            valid_user = compare_digest(credentials.username.encode(), self.username.encode())
            valid_password = compare_digest(self.hash_password(credentials.password.get_secret_value()), self.password_hash)
            if not (valid_user and valid_password):
                raise HTTPException(401, "Invalid username or password")

            token = token_urlsafe(32)
            digest = sha256(token.encode()).digest()
            prior = sha256(request.cookies.get(COOKIE_NAME, "").encode()).digest()
            self.state.create(digest, prior)
            response.set_cookie(COOKIE_NAME, token, max_age=SESSION_SECONDS, httponly=True,
                                secure=self.secure_cookie, samesite="strict")
            return {"username": self.username}

        @app.get("/admin/me")
        def me(request: Request):
            return self.require_session(request)

        @app.post("/admin/logout", status_code=204)
        def logout(request: Request, response: Response):
            self.verify_origin(request)
            digest = sha256(request.cookies.get(COOKIE_NAME, "").encode()).digest()
            self.state.revoke(digest)
            response.delete_cookie(COOKIE_NAME, httponly=True, secure=self.secure_cookie, samesite="strict")
