from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.app.auth import hash_token, utc_now
from backend.app.config import Settings
from backend.app.main import create_app
from backend.app.models import DemoSession, Profile


@pytest.fixture
def settings(tmp_path):
    return Settings(database_url=f"sqlite:///{tmp_path / 'test.sqlite3'}")


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as client:
        yield client


@pytest.fixture
def payload():
    # Synthetic adults only; no real profile data or external services.
    return dict(name="Demo Kullanıcı", birthDate="1990-04-15", heightCm=175.5,
                weightKg=72.5, goal="general_fitness", additionalGoals=["endurance"],
                level="beginner", days=["mon", "wed"], durationMinutes=30,
                location="home", equipment=["none"], notes="Synthetic demo note.",
                injuryAreas=[], healthConditions=[])


def session(client):
    response = client.post("/sessions")
    assert response.status_code == 201
    data = response.json()
    assert data["tokenType"] == "bearer" and len(data["accessToken"]) == 43
    assert data["expiresAt"].endswith("Z")
    return {"Authorization": f"Bearer {data['accessToken']}"}


def test_health_and_docs(client):
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200


def test_crud_and_idempotent_upsert(client, payload):
    headers = session(client)
    assert client.get("/profile", headers=headers).json()["error"]["code"] == "profile_not_found"
    response = client.put("/profile", headers=headers, json=payload)
    assert response.status_code == 200
    assert response.json()["profile"] == payload
    assert response.headers["cache-control"] == "no-store"
    assert client.get("/profile", headers=headers).json()["profile"] == payload
    payload["weightKg"] = 75
    for _ in range(2):
        assert client.put("/profile", headers=headers, json=payload).json()["profile"]["weightKg"] == 75
    with client.app.state.database.sessions() as db:
        assert len(db.scalars(select(Profile)).all()) == 1
    assert client.delete("/profile", headers=headers).status_code == 204
    assert client.get("/profile", headers=headers).status_code == 404
    assert client.delete("/profile", headers=headers).status_code == 404
    # Deleting a profile does not destroy the anonymous session.
    assert client.put("/profile", headers=headers, json=payload).status_code == 200


@pytest.mark.parametrize("method", ["get", "put", "delete"])
@pytest.mark.parametrize("authorization", [None, "Bearer invalid", "Bearer " + "a" * 43, "Basic abc"])
def test_auth_required(client, payload, method, authorization):
    kwargs = {"headers": {"Authorization": authorization}} if authorization else {}
    if method == "put":
        kwargs["json"] = payload
    response = getattr(client, method)("/profile", **kwargs)
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["code"] in ("session_required", "invalid_session")


def test_session_isolation(client, payload):
    a, b = session(client), session(client)
    assert a != b
    assert client.put("/profile", headers=a, json=payload).status_code == 200
    assert client.get("/profile", headers=b).status_code == 404
    assert client.delete("/profile", headers=b).status_code == 404
    other = {**payload, "name": "Other Demo", "weightKg": 85}
    assert client.put("/profile", headers=b, json=other).status_code == 200
    assert client.get("/profile", headers=a).json()["profile"] == payload
    assert client.delete("/profile", headers=a).status_code == 204
    assert client.get("/profile", headers=b).json()["profile"] == other


@pytest.mark.parametrize("patch", [
    {"birthDate": "2015-01-01"}, {"birthDate": "1800-01-01"},
    {"birthDate": "2999-01-01"}, {"birthDate": "1990-02-30"},
    {"birthDate": "15.04.1990"}, {"birthDate": 0},
    {"heightCm": 99}, {"heightCm": 251}, {"heightCm": "175"}, {"heightCm": True},
    {"weightKg": 29}, {"weightKg": 301},
    {"goal": "unknown"}, {"level": "unknown"}, {"location": "unknown"},
    {"days": []}, {"days": ["mon", "mon"]}, {"days": ["invalid"]},
    {"durationMinutes": 999}, {"durationMinutes": 30.0}, {"durationMinutes": "30"},
    {"additionalGoals": ["general_fitness"]}, {"additionalGoals": ["endurance", "endurance"]},
    {"additionalGoals": ["unknown"]}, {"equipment": ["none", "mat"]},
    {"equipment": ["gym"]}, {"equipment": ["mat", "mat"]}, {"equipment": []},
    {"location": "gym", "equipment": ["mat"]}, {"equipment": ["unknown"]},
    {"notes": "x" * 1001}, {"name": "x" * 101}, {"name": "123"}, {"name": "   "},
    {"sessionId": "someone-else"}, {"userId": "someone-else"},
])
def test_invalid_profiles_never_persist(client, payload, patch):
    headers = session(client)
    invalid = {**payload, **patch}
    response = client.put("/profile", headers=headers, json=invalid)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert response.json()["error"]["fields"]
    assert "input" not in response.text and payload["name"] not in response.text
    assert client.get("/profile", headers=headers).status_code == 404


def test_gym_and_numeric_boundaries(client, payload):
    headers = session(client)
    payload.update(location="gym", equipment=["gym"], heightCm=100, weightKg=300)
    assert client.put("/profile", headers=headers, json=payload).status_code == 200


def test_invalid_update_preserves_saved_profile(client, payload):
    headers = session(client)
    client.put("/profile", headers=headers, json=payload)
    assert client.put("/profile", headers=headers, json={**payload, "days": []}).status_code == 422
    assert client.get("/profile", headers=headers).json()["profile"] == payload


def test_token_hash_and_expiry(client):
    headers = session(client)
    token = headers["Authorization"].removeprefix("Bearer ")
    with client.app.state.database.sessions() as db:
        row = db.get(DemoSession, hash_token(token))
        assert row is not None and row.token_hash != token
        row.expires_at = utc_now() - timedelta(seconds=1)
        db.commit()
    assert client.get("/profile", headers=headers).json()["error"]["code"] == "invalid_session"


def test_persistence_after_engine_and_app_restart(settings, payload):
    with TestClient(create_app(settings)) as first:
        headers = session(first)
        assert first.put("/profile", headers=headers, json=payload).status_code == 200
    # A fresh app and engine, same file; no in-memory session fixture reused.
    with TestClient(create_app(settings)) as second:
        assert second.get("/profile", headers=headers).json()["profile"] == payload


def test_explicit_cors(client):
    response = client.options("/profile", headers={
        "Origin": "http://localhost:8081", "Access-Control-Request-Method": "PUT",
        "Access-Control-Request-Headers": "authorization,content-type",
    })
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:8081"
    denied = client.options("/profile", headers={
        "Origin": "https://untrusted.example", "Access-Control-Request-Method": "PUT",
    })
    assert denied.status_code == 400 and "access-control-allow-origin" not in denied.headers


def test_prepare_is_repeatable(client, payload):
    headers = session(client)
    client.put("/profile", headers=headers, json=payload)
    client.app.state.database.prepare()
    assert client.get("/profile", headers=headers).json()["profile"] == payload
