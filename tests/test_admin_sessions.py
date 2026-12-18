from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.pool import StaticPool

from backend.admin_sessions import AdminSessions, COOKIE_NAME
from backend.main import create_app
from backend.scoring import DemoScorer, MLflowScorer
from backend.storage import Store, schema


ORIGIN = "http://192.168.0.34:8000"
CREDENTIALS = {"username": "test-admin", "password": "fixture-password"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "legacy-test-key")
    monkeypatch.setenv("FRAUDOPS_AUTH_METHOD", "PASS_MOCK")
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    schema.create_all(engine)
    sessions = AdminSessions(CREDENTIALS["username"], CREDENTIALS["password"],
                             origins={ORIGIN}, secure_cookie=False)
    app = create_app(store=Store(engine), scorer=DemoScorer(), admin_sessions=sessions)
    with TestClient(app, base_url=ORIGIN) as http:
        yield http


def test_lan_login_unlocks_admin_routes_and_logout_revokes_cookie(client):
    assert client.get("/admin/me").status_code == 401
    assert client.get("/admin/dashboard", headers={"X-API-Key": "legacy-test-key"}).status_code == 401
    assert client.post("/admin/login", json={**CREDENTIALS, "password": "wrong"}).status_code == 401
    login = client.post("/admin/login", json=CREDENTIALS, headers={"Origin": ORIGIN})
    assert login.json() == {"username": CREDENTIALS["username"]}
    assert "httponly" in login.headers["set-cookie"].lower()
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    assert client.get("/admin/me").json() == login.json()
    dashboard = client.get("/admin/dashboard")
    assert dashboard.status_code == 200
    assert dashboard.headers["cache-control"] == "no-store"
    cookie = client.cookies.get(COOKIE_NAME)
    assert client.post("/admin/logout", headers={"Origin": ORIGIN}).status_code == 204
    assert client.get("/admin/me", headers={"Cookie": f"{COOKIE_NAME}={cookie}"}).status_code == 401


def test_cross_origin_login_and_admin_mutations_are_denied(client):
    foreign = {"Origin": "http://untrusted.example"}
    assert client.post("/admin/login", json=CREDENTIALS, headers=foreign).status_code == 403
    assert client.post("/admin/login", json=CREDENTIALS).status_code == 200
    assert client.post("/admin/alerts/1/read", headers=foreign).status_code == 403
    assert client.post("/admin/logout", headers=foreign).status_code == 403
    assert client.get("/admin/me").status_code == 200


def test_current_model_reports_the_loaded_version_independently_of_the_registry(monkeypatch):
    monkeypatch.setenv("FRAUDOPS_ADMIN_KEY", "model-test-key")
    scorer = MLflowScorer("http://registry.test", ".")
    scorer.predictor = SimpleNamespace(
        model_version="1", fb=SimpleNamespace(feature_names=["amount"]),
        meta={"algorithm": "lightgbm", "valid_metrics": {"pr_auc": 0.67}},
    )
    monkeypatch.setattr(scorer, "_registry_version", lambda: "2")
    app = create_app(store=Store(create_engine("sqlite://")), scorer=scorer)
    headers = {"X-API-Key": "model-test-key"}
    path = "/admin/models/current"
    with TestClient(app) as http:
        assert http.get(path).status_code == 401
        first = http.get(path, headers=headers).json()
        assert first["registry_version"] == "2"
        assert first["serving"]["version"] == "1"
        assert first["serving"]["feature_count"] == 1
        assert first["serving"]["validation_ap"] == 0.67
        assert first["serving"]["trained_at"] is None

        def unavailable():
            raise ConnectionError("registry unavailable")

        monkeypatch.setattr(scorer, "_registry_version", unavailable)
        second = http.get(path, headers=headers).json()
        assert second["registry_version"] is None
        assert second["serving"] == first["serving"]
