"""Catalog and search tests use the shipped JSON and isolated temporary SQLite."""
import json
from collections import Counter

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import inspect

from backend.app.config import Settings
from backend.app.exercises import (
    CATALOG_PATH, candidate_summaries, infer_note_movement_tags, load_catalog, search_exercises,
)
from backend.app.main import create_app


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


@pytest.fixture
def client(tmp_path):
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'catalog-test.sqlite3'}")
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def test_catalog_count_ids_and_bilingual_fields(catalog):
    assert 40 <= len(catalog) <= 100
    assert len({item.id for item in catalog}) == len(catalog)
    assert all(item.name_tr and item.name_en and item.instructions_tr and item.instructions_en for item in catalog)
    assert all(item.muscle_groups and item.locations and item.movement_tags for item in catalog)
    assert {item.exercise_type for item in catalog} == {"strength", "cardio", "mobility"}
    assert any(len(item.required_equipment) >= 2 for item in catalog)
    assert {item.difficulty for item in catalog} == {"beginner", "intermediate", "advanced"}


def test_batch_ids_lookup_filters_before_limit_and_keeps_bilingual_details(client, catalog):
    ids = [catalog[0].id, catalog[-1].id]
    response = client.get('/exercises', params=[('ids', value) for value in ids] + [('limit', '50')])
    assert response.status_code == 200
    assert {item['id'] for item in response.json()['items']} == set(ids)
    assert all(item['name_tr'] and item['name_en'] and item['instructions_tr'] and item['instructions_en']
               for item in response.json()['items'])
    assert client.get('/exercises', params={'ids': 'not_in_catalog'}).json() == {'items': [], 'count': 0}
    assert client.get('/exercises', params={'ids': '../bad'}).status_code == 422
    assert client.get('/exercises', params=[('ids', catalog[0].id)] * 51).status_code == 422


def test_beginner_home_no_equipment_has_broad_muscle_coverage(catalog):
    items = search_exercises(catalog, location="home", level="beginner", equipment=["none"], limit=50)
    groups = Counter(group for item in items for group in item.muscle_groups)
    assert len(items) >= 12
    assert {"quadriceps", "glutes", "core", "back", "shoulders", "calves"} <= groups.keys()
    assert max(groups.values()) < len(items)  # No single muscle group contains all candidates.
    assert all(not item.required_equipment for item in items)


def test_equipment_omitted_is_distinct_from_explicit_none_or_gym(catalog):
    exploratory = search_exercises(catalog, location="home", equipment=None, limit=None)
    none = search_exercises(catalog, location="home", equipment=["none"], limit=None)
    gym_marker = search_exercises(catalog, location="gym", equipment=["gym"], limit=None)
    assert any(item.required_equipment for item in exploratory)
    assert all(not item.required_equipment for item in none + gym_marker)
    assert {item.id for item in none} <= {item.id for item in exploratory}
    assert {item.id for item in gym_marker}


def test_dumbbell_and_multiple_required_equipment(catalog):
    only_dumbbell = search_exercises(catalog, location="home", equipment=["dumbbell"], limit=50)
    with_bench = search_exercises(catalog, location="home", equipment=["dumbbell", "bench"], limit=50)
    assert "dumbbell_goblet_squat" in {item.id for item in only_dumbbell}
    assert "dumbbell_bench_press" not in {item.id for item in only_dumbbell}
    assert "dumbbell_bench_press" in {item.id for item in with_bench}
    assert all(not item.required_equipment or set(item.required_equipment) <= {"dumbbell"} for item in only_dumbbell)
    assert "band_assisted_pull_up" not in {item.id for item in search_exercises(catalog, location="gym", equipment=["pull_up_bar"], limit=50)}
    assert "band_assisted_pull_up" in {item.id for item in search_exercises(catalog, location="gym", equipment=["pull_up_bar", "resistance_band"], limit=50)}


def test_level_ceiling_muscle_filter_and_avoid_tags(catalog):
    beginner = search_exercises(catalog, level="beginner", limit=50)
    assert all(item.difficulty == "beginner" for item in beginner)
    assert "pull_up" not in {item.id for item in beginner}
    chest = search_exercises(catalog, muscle_groups=["chest"], limit=50)
    assert chest and all("chest" in item.muscle_groups for item in chest)
    avoided = search_exercises(catalog, avoid_movement_tags=["push", "squat"], limit=50)
    assert avoided and all(not {"push", "squat"}.intersection(item.movement_tags) for item in avoided)
    assert search_exercises(catalog, location="home", equipment=["none"], muscle_groups=["biceps"]) == []


def test_goal_order_is_deterministic_and_never_overrides_hard_filters(catalog):
    args = dict(location="home", level="beginner", equipment=["none"], goal="endurance", limit=50)
    first = search_exercises(catalog, **args)
    assert [item.id for item in first] == [item.id for item in search_exercises(tuple(reversed(catalog)), **args)]
    assert first[0].exercise_type == "cardio"
    assert all(item.difficulty == "beginner" and not item.required_equipment for item in first)
    assert len(search_exercises(catalog, **{**args, "limit": 3})) == 3
    assert len(search_exercises(catalog, limit=50)) == 50
    for goal, expected in [("build_muscle", "strength"), ("flexibility", "mobility")]:
        assert search_exercises(catalog, goal=goal)[0].exercise_type == expected
    assert [item.id for item in search_exercises(catalog, limit=50)] == sorted(item.id for item in catalog)[:50]


def test_compact_agent_candidates_have_only_short_selection_fields(catalog):
    summaries = candidate_summaries(search_exercises(catalog, limit=2))
    assert len(summaries) == 2
    assert set(summaries[0]) == {"id", "name_en", "muscle_groups", "difficulty", "required_equipment", "movement_tags"}
    assert not any("instructions" in key for result in summaries for key in result)


@pytest.mark.parametrize("arguments", [
    {"level": "expert"}, {"location": "park"}, {"equipment": ["machine"]},
    {"equipment": ["none", "dumbbell"]}, {"equipment": ["gym", "bench"]},
    {"equipment": ["dumbbell", "dumbbell"]}, {"muscle_groups": ["heart"]},
    {"avoid_movement_tags": ["unknown"]}, {"goal": "magic"},
    {"limit": 0}, {"limit": 51}, {"limit": "10"},
])
def test_python_search_rejects_invalid_filters(catalog, arguments):
    with pytest.raises((ValidationError, ValueError)):
        search_exercises(catalog, **arguments)


@pytest.mark.parametrize("mutation", [
    lambda rows: rows.__delitem__(slice(39, None)),
    lambda rows: rows[1].update(id=rows[0]["id"]),
    lambda rows: rows[0].pop("name_tr"),
    lambda rows: rows[0].update(difficulty="expert"),
    lambda rows: rows[0].update(muscle_groups=[]),
    lambda rows: rows[0].update(locations=[]),
    lambda rows: rows[0].update(movement_tags=[]),
    lambda rows: rows[0].update(required_equipment=["none"]),
    lambda rows: rows[0].update(name_en="   "),
    lambda rows: rows[0].update(movement_tags=["squat", "squat"]),
])
def test_bad_catalog_stops_startup_before_database_preparation(tmp_path, mutation):
    rows = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    mutation(rows)
    catalog_path = tmp_path / "broken.json"
    catalog_path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    db_path = tmp_path / "should-not-exist.sqlite3"
    app = create_app(Settings(database_url=f"sqlite:///{db_path}"), catalog_path=catalog_path)
    with pytest.raises(ValueError, match="Invalid exercise catalog"):
        with TestClient(app):
            pass
    assert not db_path.exists()


def test_malformed_json_and_missing_file_stop_startup(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("[{", encoding="utf-8")
    for path in (bad, tmp_path / "missing.json"):
        with pytest.raises(ValueError, match="Invalid exercise catalog"):
            with TestClient(create_app(Settings(database_url=f"sqlite:///{tmp_path / 'unused.sqlite3'}"), catalog_path=path)):
                pass


def test_catalog_loaded_once_until_restart(tmp_path):
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_bytes(CATALOG_PATH.read_bytes())
    settings = Settings(database_url=f"sqlite:///{tmp_path / 'startup.sqlite3'}")
    with TestClient(create_app(settings, catalog_path=catalog_path)) as client:
        assert client.get("/exercises", params={"limit": 1}).status_code == 200
        catalog_path.write_text("{broken", encoding="utf-8")
        # Requests use the snapshot validated at startup, not a file re-read.
        assert client.get("/exercises", params={"limit": 1}).status_code == 200
    with pytest.raises(ValueError, match="Invalid exercise catalog"):
        with TestClient(create_app(settings, catalog_path=catalog_path)):
            pass


def test_http_contract_and_swagger_without_session_or_profile(client):
    response = client.get("/exercises", params=[
        ("location", "home"), ("level", "beginner"), ("equipment", "none"),
        ("muscle_groups", "core"), ("muscle_groups", "back"),
        ("avoid_movement_tags", "push"), ("goal", "general_fitness"), ("limit", "5"),
    ])
    assert response.status_code == 200
    body = response.json()
    assert body["count"] == len(body["items"]) <= 5
    assert body["items"]
    assert all(not item["required_equipment"] for item in body["items"])
    assert all({"core", "back"}.intersection(item["muscle_groups"]) for item in body["items"])
    assert all("push" not in item["movement_tags"] for item in body["items"])
    assert client.get("/exercises", params={"equipment": "none", "muscle_groups": "biceps", "location": "home"}).json() == {"items": [], "count": 0}
    assert client.get("/docs").status_code == 200
    openapi = client.get("/openapi.json").json()
    assert "/exercises" in openapi["paths"]
    assert not openapi["paths"]["/exercises"]["get"].get("security")
    with client.app.state.database.sessions() as db:
        assert set(inspect(db.bind).get_table_names()) == {"profiles", "sessions", "workout_plans", "workout_feedback", "workout_pain_areas", "plan_state", "plan_versions"}


def test_http_omitted_equipment_vs_explicit_none_and_gym_marker(client):
    exploratory = client.get("/exercises", params={"location": "gym", "muscle_groups": "back", "limit": 50}).json()["items"]
    marker = client.get("/exercises", params={"location": "gym", "muscle_groups": "back", "equipment": "gym", "limit": 50}).json()["items"]
    none = client.get("/exercises", params={"location": "home", "equipment": "none", "limit": 50}).json()["items"]
    assert any(item["required_equipment"] for item in exploratory)
    assert all(not item["required_equipment"] for item in marker + none)
    assert len(marker) < len(exploratory)


@pytest.mark.parametrize("params", [
    {"location": "park"}, {"level": "expert"}, {"equipment": "machine"},
    [("equipment", "none"), ("equipment", "dumbbell")],
    [("equipment", "gym"), ("equipment", "bench")],
    {"muscle_groups": "heart"}, {"avoid_movement_tags": "injury"},
    {"goal": "unknown"}, {"limit": 0}, {"limit": 51}, {"limit": "x"},
])
def test_http_invalid_query_returns_existing_validation_contract(client, params):
    response = client.get("/exercises", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"
    assert "Authorization" not in response.request.headers


def test_http_repeated_filters_and_stable_limit(client):
    params = [("location", "home"), ("equipment", "dumbbell"), ("equipment", "bench"),
              ("muscle_groups", "chest"), ("muscle_groups", "triceps"), ("limit", "3")]
    first = client.get("/exercises", params=params).json()
    second = client.get("/exercises", params=params).json()
    assert first == second
    assert first["count"] == 3
    assert "dumbbell_bench_press" in {item["id"] for item in first["items"]}


def test_personal_note_infers_hard_movement_restrictions():
    knee = infer_note_movement_tags("Dizimde sakatlık var, zıplamak istemiyorum.")
    assert {"squat", "lunge", "knee_flexion", "knee_extension", "jump", "step"} <= set(knee)
    assert infer_note_movement_tags("Sadece sessiz müzik tercih ediyorum.") == []
    assert {"hip_hinge", "rotation", "brace", "carry"} <= set(infer_note_movement_tags("Belimi zorlamak istemiyorum."))


def test_note_restrictions_are_applied_to_exercise_search(catalog):
    avoided = infer_note_movement_tags("Dizim ağrıyor.")
    results = search_exercises(catalog, avoid_movement_tags=avoided, limit=50)
    assert results
    assert all(not set(avoided).intersection(item.movement_tags) for item in results)
