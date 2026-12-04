import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.dev_cors import configure_dev_cors

FRONTEND_ORIGIN = "http://127.0.0.1:5173"


@pytest.fixture
def app():
    application = FastAPI()

    @application.get("/probe")
    def probe():
        return {"status": "ok"}

    return application


def test_cors_is_disabled_without_dev_origin(app, monkeypatch):
    monkeypatch.delenv("IPO_DEV_ORIGIN", raising=False)
    configure_dev_cors(app)

    with TestClient(app) as client:
        response = client.get("/probe", headers={"Origin": FRONTEND_ORIGIN})

    assert response.status_code == 200
    assert "access-control-allow-origin" not in response.headers


@pytest.mark.parametrize("method", ["GET", "POST", "PUT"])
def test_dev_origin_can_preflight_api_requests(app, monkeypatch, method):
    monkeypatch.setenv("IPO_DEV_ORIGIN", FRONTEND_ORIGIN)
    configure_dev_cors(app)

    with TestClient(app) as client:
        response = client.options(
            "/probe",
            headers={
                "Origin": FRONTEND_ORIGIN,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": "authorization, content-type",
            },
        )

    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    assert "access-control-allow-credentials" not in response.headers


def test_dev_origin_must_match_exactly(app, monkeypatch):
    monkeypatch.setenv("IPO_DEV_ORIGIN", FRONTEND_ORIGIN)
    configure_dev_cors(app)
    other_origin = "http://localhost:5173"

    with TestClient(app) as client:
        allowed = client.get("/probe", headers={"Origin": FRONTEND_ORIGIN})
        denied = client.get("/probe", headers={"Origin": other_origin})
        denied_preflight = client.options(
            "/probe",
            headers={
                "Origin": other_origin,
                "Access-Control-Request-Method": "POST",
            },
        )

    assert allowed.headers["access-control-allow-origin"] == FRONTEND_ORIGIN
    assert "access-control-allow-origin" not in denied.headers
    assert denied_preflight.status_code == 400
    assert "access-control-allow-origin" not in denied_preflight.headers


@pytest.mark.parametrize(
    "origin",
    ["*", "null", "http://example.test:5173", "http://127.0.0.1:5173/"],
)
def test_dev_cors_rejects_invalid_origin(app, monkeypatch, origin):
    monkeypatch.setenv("IPO_DEV_ORIGIN", origin)

    with pytest.raises(ValueError, match="IPO_DEV_ORIGIN"):
        configure_dev_cors(app)
