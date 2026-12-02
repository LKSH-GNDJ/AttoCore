"""Optional bearer-token auth (ATTOSPIKE_TOKEN)."""
from fastapi.testclient import TestClient
from backend.api import app

client = TestClient(app)
BODY = {"weighted_inputs": [1, 2, 3], "width": 6, "shift_n": 2}


def test_open_when_no_token_configured(monkeypatch):
    monkeypatch.delenv("ATTOSPIKE_TOKEN", raising=False)
    assert client.post("/api/simulate/fixed", json=BODY).status_code == 200
    assert client.get("/api/health").json()["auth_required"] is False


def test_token_required_when_configured(monkeypatch):
    monkeypatch.setenv("ATTOSPIKE_TOKEN", "s3cret")
    assert client.post("/api/simulate/fixed", json=BODY).status_code == 401
    assert client.get("/api/runs").status_code == 401
    r = client.post("/api/simulate/fixed", json=BODY, headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"
    ok = client.post("/api/simulate/fixed", json=BODY, headers={"Authorization": "Bearer s3cret"})
    assert ok.status_code == 200


def test_health_stays_open_and_reports_auth(monkeypatch):
    monkeypatch.setenv("ATTOSPIKE_TOKEN", "s3cret")
    h = client.get("/api/health")
    assert h.status_code == 200 and h.json()["auth_required"] is True


def test_gui_page_is_not_behind_the_token(monkeypatch):
    monkeypatch.setenv("ATTOSPIKE_TOKEN", "s3cret")
    assert client.get("/").status_code in (200, 404)   # 404 only if the GUI is not built; never 401
