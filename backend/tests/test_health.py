"""Profile health answers and reported pain. Groq is never called here."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from backend.app.config import Settings
from backend.app.exercises import (AREA_TAGS, area_movement_tags, infer_note_health_conditions,
                                   infer_note_movement_tags, load_catalog, search_exercises)
from backend.app.main import create_app
from backend.app.workouts import PAIN_MEMORY_DAYS

CATALOG = {item.id: item for item in load_catalog()}
WEEK = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'h.sqlite3'}"))) as client:
        yield client


def start(client, **changes):
    auth = {"Authorization": "Bearer " + client.post("/sessions").json()["accessToken"]}
    profile = dict(name="Demo Kullanıcı", birthDate="1990-04-15", heightCm=175.5, weightKg=72.5,
                   goal="general_fitness", additionalGoals=[], level="beginner", days=WEEK,
                   durationMinutes=30, location="home", equipment=["none"], notes="") | changes
    assert client.put("/profile", headers=auth, json=profile).status_code == 200
    return auth


def generate(client, auth, mode="rule_based"):
    return client.post("/plans/generate", headers=auth, json={"mode": mode})


def used_tags(plan):
    return {tag for day in plan["days"] for item in day["exercises"]
            for tag in CATALOG[item["exercise_id"]].movement_tags}


def report_pain(client, auth, plan, areas, days_ago=0):
    today = datetime.now(timezone.utc).date()
    when = today - timedelta(days=days_ago)
    identifier = f"{plan['id']}:{WEEK[when.weekday()]}:{when.isoformat()}"
    return client.post(f"/workouts/{identifier}/feedback", headers=auth,
                       json={"status": "completed", "pain_reported": bool(areas), "pain_areas": areas})


@pytest.mark.parametrize("area", sorted(AREA_TAGS))
def test_every_body_area_yields_a_plan_that_avoids_it(client, area):
    response = generate(client, start(client, injuryAreas=[area]))
    assert response.status_code == 201, response.text
    plan = response.json()
    assert not used_tags(plan) & set(AREA_TAGS[area]) and plan["protected_areas"] == [area]


@pytest.mark.parametrize("changes", [
    {"healthConditions": ["heart"]}, {"healthConditions": ["pregnancy"]},
    {"notes": "Tansiyon hastasıyım."}, {"notes": "Kalp rahatsızlığım var."}, {"notes": "Hamileyim."},
])
@pytest.mark.parametrize("mode", ["rule_based", "groq"])
def test_health_conditions_block_generation(client, changes, mode):
    response = generate(client, start(client, **changes), mode)
    assert response.status_code == 422 and response.json()["error"]["code"] == "medical_clearance_required"


def test_health_note_interpretation():
    assert infer_note_health_conditions("Tansiyon sorunum yok.") == []
    assert infer_note_health_conditions("Kalp atışımı hızlandıran kardiyo istiyorum.") == []
    assert infer_note_movement_tags("Hafta boyunca çalışabilirim.") == []
    assert "brace" in infer_note_movement_tags("Boynum ağrıyor.")


def test_reported_pain_protects_the_area_in_the_next_plan(client):
    auth = start(client)
    first = generate(client, auth).json()
    saved = report_pain(client, auth, first, ["shoulder"])
    assert saved.status_code == 200 and saved.json()["pain_areas"] == ["shoulder"]
    second = generate(client, auth).json()
    assert second["protected_areas"] == ["shoulder"] and not used_tags(second) & set(AREA_TAGS["shoulder"])
    # Correcting the report removes the restriction.
    assert report_pain(client, auth, first, []).json()["pain_areas"] == []
    assert generate(client, auth).json()["protected_areas"] == []


def test_pain_memory_expires_and_is_private(client):
    auth, other = start(client), start(client)
    plan = generate(client, auth).json()
    assert report_pain(client, auth, plan, ["knee"]).status_code == 200
    assert generate(client, other).json()["protected_areas"] == []
    with client.app.state.database.sessions() as db:
        from backend.app.models import WorkoutFeedbackRecord
        row = db.query(WorkoutFeedbackRecord).one()
        row.workout_date -= timedelta(days=PAIN_MEMORY_DAYS)
        db.commit()
    assert generate(client, auth).json()["protected_areas"] == []


def test_new_table_is_added_to_an_old_database(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'old.sqlite3'}")
    with TestClient(create_app(settings)) as client:
        auth = start(client)
        plan = generate(client, auth).json()
        from sqlalchemy import text
        with client.app.state.database.engine.begin() as connection:
            connection.execute(text("DROP TABLE workout_pain_areas"))
    with TestClient(create_app(settings)) as client:
        assert "workout_pain_areas" in inspect(client.app.state.database.engine).get_table_names()
        assert client.get(f"/plans/{plan['id']}", headers=auth).status_code == 200


@pytest.mark.parametrize("areas", [[a] for a in sorted(AREA_TAGS)] + [["knee", "shoulder", "lower_back"]])
def test_enough_exercises_remain_at_home_without_equipment(areas):
    items = search_exercises(load_catalog(), location="home", level="beginner", equipment=["none"],
                             avoid_movement_tags=area_movement_tags(areas), limit=None)
    assert len(items) >= 10


def test_using_a_session_renews_it_but_an_expired_one_stays_expired(client):
    from backend.app.models import DemoSession
    auth, sessions = start(client), client.app.state.database.sessions

    def set_expiry(delta):
        with sessions() as db:
            db.query(DemoSession).one().expires_at = datetime.now(timezone.utc).replace(tzinfo=None) + delta
            db.commit()

    set_expiry(timedelta(days=2))
    assert client.get("/profile", headers=auth).status_code == 200
    with sessions() as db:
        left = db.query(DemoSession).one().expires_at - datetime.now(timezone.utc).replace(tzinfo=None)
        assert left > timedelta(days=client.app.state.settings.session_days - 1)
    set_expiry(timedelta(seconds=-1))
    assert client.get("/profile", headers=auth).status_code == 401
