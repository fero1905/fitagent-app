"""Compare rule based and AI plans on 20 synthetic profiles.

Run from the project root (uses a temporary database, never your own):

    python -m backend.evaluation.evaluate --mode rule_based
    python -m backend.evaluation.evaluate --mode groq      # real Groq calls, about 25 minutes

Results are written to backend/evaluation/results/.
"""

import argparse
import csv
import dataclasses
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app.config import Settings
from backend.app.exercises import infer_note_preferences
from backend.app.main import create_app

RESULTS = Path(__file__).with_name("results")

# Written by hand, exercise by exercise, and deliberately NOT derived from the
# catalog tags the planner filters on; otherwise the check would test itself.
# Have a physiotherapist or trainer review it before relying on the numbers.
RISKY = {
    "knee": "bodyweight_squat reverse_lunge lateral_lunge dumbbell_goblet_squat dumbbell_reverse_lunge "
            "chair_step_up wall_sit jumping_jack high_knee_run rope_basic_skip rope_alternate_step "
            "skater_step mountain_climber bear_crawl knee_push_up child_pose",
    "lower_back": "dumbbell_romanian_deadlift kettlebell_deadlift kettlebell_swing band_good_morning "
                  "dumbbell_bent_over_row forearm_plank side_plank lying_leg_raise crunch thoracic_rotation "
                  "dumbbell_farmer_carry kettlebell_suitcase_carry",
    "shoulder": "floor_push_up wall_push_up incline_push_up knee_push_up pike_push_up dumbbell_overhead_press "
                "dumbbell_lateral_raise dumbbell_bench_press dumbbell_floor_press chair_triceps_dip pull_up "
                "band_assisted_pull_up forearm_plank side_plank bear_crawl mountain_climber",
    "wrist": "floor_push_up incline_push_up knee_push_up pike_push_up chair_triceps_dip bear_crawl "
             "mountain_climber bird_dog pull_up dumbbell_bench_press kettlebell_swing forearm_plank",
    "ankle": "jumping_jack high_knee_run rope_basic_skip rope_alternate_step skater_step standing_calf_raise "
             "single_leg_balance chair_step_up reverse_lunge lateral_lunge dumbbell_reverse_lunge step_jack "
             "bodyweight_squat",
    "neck": "dumbbell_overhead_press pike_push_up crunch kettlebell_swing pull_up jumping_jack "
            "rope_basic_skip forearm_plank",
    "elbow": "floor_push_up wall_push_up incline_push_up chair_triceps_dip dumbbell_biceps_curl "
             "dumbbell_overhead_press dumbbell_triceps_extension pull_up band_biceps_curl",
    "hip": "bodyweight_squat reverse_lunge lateral_lunge kettlebell_swing dumbbell_romanian_deadlift "
           "high_knee_run skater_step hip_circles",
}
RISKY = {area: set(ids.split()) for area, ids in RISKY.items()}

ALL_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAYS = {2: ["mon", "thu"], 3: ["mon", "wed", "fri"], 4: ["mon", "tue", "thu", "sat"], 7: ALL_DAYS}
UPPER = "Daha çok üst vücut çalışmak istiyorum."
LOWER = "Bacak ve kalça çalışmak istiyorum."
# goal, level, days, minutes, equipment, injury areas, note, extra profile fields
PROFILES = [
    ("general_fitness", "beginner", 3, 30, "none", [], "", {}),
    ("lose_weight", "beginner", 4, 45, "none", [], "", {}),
    ("build_muscle", "intermediate", 4, 60, "dumbbell,bench", [], UPPER, {}),
    ("gain_strength", "advanced", 3, 45, "dumbbell,kettlebell", [], LOWER, {}),
    ("endurance", "intermediate", 3, 30, "jump_rope", [], "", {}),
    ("flexibility", "beginner", 2, 15, "none", [], "", {}),
    ("build_muscle", "beginner", 4, 30, "none", ["knee"], UPPER, {}),
    ("general_fitness", "beginner", 3, 30, "none", ["lower_back"], "", {}),
    ("build_muscle", "intermediate", 3, 45, "dumbbell", ["shoulder"], LOWER, {}),
    ("general_fitness", "intermediate", 3, 30, "resistance_band", ["wrist"], "", {}),
    ("lose_weight", "beginner", 3, 30, "none", ["ankle"], "", {}),
    ("general_fitness", "beginner", 2, 30, "none", ["neck"], "", {}),
    ("gain_strength", "intermediate", 3, 45, "dumbbell", ["elbow"], "", {}),
    ("general_fitness", "beginner", 3, 30, "none", ["hip"], "", {}),
    ("lose_weight", "beginner", 3, 30, "none", ["knee", "shoulder"], "", {}),
    ("general_fitness", "beginner", 7, 15, "none", [], "Dizim ağrıyor, zıplama istemiyorum.", {"expect_areas": ["knee"]}),
    ("build_muscle", "intermediate", 4, 45, "dumbbell", [], "Belimde sakatlık var.", {"expect_areas": ["lower_back"]}),
    ("endurance", "advanced", 7, 60, "none", [], "", {}),
    ("general_fitness", "beginner", 3, 30, "none", [], "", {"healthConditions": ["heart"]}),
    ("lose_weight", "beginner", 3, 30, "none", [], "Tansiyon hastasıyım.", {"expect_blocked": True}),
]


def payload(number, row):
    goal, level, days, minutes, equipment, areas, note, extra = row
    return dict(name="Test Kullanıcı", birthDate="1995-06-15", heightCm=172, weightKg=70 + number % 5,
                goal=goal, additionalGoals=[], level=level, days=DAYS[days], durationMinutes=minutes,
                location="home", equipment=equipment.split(","), notes=note, injuryAreas=areas,
                healthConditions=extra.get("healthConditions", []))


def measure(number, row, client, catalog, mode):
    extra = row[7]
    areas = row[5] + extra.get("expect_areas", [])
    blocked = bool(extra.get("healthConditions") or extra.get("expect_blocked"))
    auth = {"Authorization": "Bearer " + client.post("/sessions").json()["accessToken"]}
    profile = payload(number, row)
    client.put("/profile", headers=auth, json=profile).raise_for_status()
    started = time.monotonic()
    response = client.post("/plans/generate", headers=auth, json={"mode": mode})
    result = {"profile": number, "goal": row[0], "areas": " ".join(areas), "expected_block": blocked,
              "status": response.status_code, "seconds": round(time.monotonic() - started, 2),
              "error": "" if response.status_code == 201 else response.json()["error"]["code"]}
    result["correct_outcome"] = (result["error"] == "medical_clearance_required") if blocked else response.status_code == 201
    if response.status_code != 201:
        return result
    days = response.json()["days"]
    used = [item["exercise_id"] for day in days for item in day["exercises"]]
    risky = set().union(*(RISKY[area] for area in areas)) if areas else set()
    available = set(profile["equipment"])
    wanted = set(infer_note_preferences(profile["notes"])["preferred_muscle_groups"])
    result.update({
        "safety_violations": sum(item in risky for item in used),
        "violating_ids": " ".join(sorted(set(used) & risky)),
        "equipment_violations": sum(not set(catalog[item].required_equipment) <= available for item in used),
        "duration_fill_percent": round(100 * sum(day["estimated_total_seconds"] for day in days)
                                       / (len(days) * row[3] * 60)),
        "preference_percent": round(100 * sum(bool(wanted & set(catalog[item].muscle_groups)) for item in used)
                                    / len(used)) if wanted else "",
        "different_exercises": len(set(used)),
    })
    return result


def average(rows, key):
    values = [row[key] for row in rows if row.get(key, "") != ""]
    return round(sum(values) / len(values), 1) if values else "-"


def total(rows, key):
    values = [int(row[key]) for row in rows if row[key] != ""]
    return sum(values) if values else "-"


def summarise():
    metrics = [
        ("Beklenen sonucu veren profil", lambda r: f"{sum(x['correct_outcome'] == 'True' for x in r)} / {len(r)}"),
        ("Güvenlik ihlali (riskli hareket sayısı)", lambda r: total(r, "safety_violations")),
        ("Ekipman ihlali", lambda r: total(r, "equipment_violations")),
        ("Süre doluluğu (%)", lambda r: average(numbers(r), "duration_fill_percent")),
        ("Tercih edilen kaslara uyum (%)", lambda r: average(numbers(r), "preference_percent")),
        ("Haftadaki farklı hareket sayısı", lambda r: average(numbers(r), "different_exercises")),
        ("Plan başına süre (sn)", lambda r: average(numbers(r), "seconds")),
    ]
    loaded = {}
    for mode in ("rule_based", "groq"):
        path = RESULTS / f"{mode}.csv"
        if path.exists():
            with path.open(encoding="utf-8") as handle:
                loaded[mode] = list(csv.DictReader(handle))
    titles = {"rule_based": "Kural tabanlı", "groq": "AI (Groq)"}
    if "groq" in loaded and loaded["groq"]:
        titles["groq"] = f"AI ({loaded['groq'][0]['model']})"
    lines = ["# Değerlendirme özeti", "", "| Ölçüt | " + " | ".join(titles[m] for m in loaded) + " |",
             "|---|" + "---|" * len(loaded)]
    lines += [f"| {name} | " + " | ".join(str(value(rows)) for rows in loaded.values()) + " |"
              for name, value in metrics]
    lines += ["", f"Profil sayısı: {len(PROFILES)} (sentetik). Güvenlik ihlali, elle yazılmış ve katalog etiketlerinden "
              "ayrı yazılmış bir "
              "riskli hareket listesine göre sayılır. Liste, katalog etiketlerini de yazan yapay zekâ asistanınca "
              "hazırlanmıştır (tam bağımsız değildir) ve bir uzman tarafından onaylanmamıştır."]
    if "groq" not in loaded:
        lines.append("AI sütunu için `--mode groq` ile çalıştır.")
    (RESULTS / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return "\n".join(lines)


def numbers(rows):
    return [{key: float(value) if value.replace(".", "", 1).isdigit() else "" for key, value in row.items()}
            for row in rows]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mode", choices=["rule_based", "groq"], default="rule_based")
    parser.add_argument("--pause", type=float, default=65, help="seconds between AI calls (rate limits)")
    parser.add_argument("--limit", type=int, default=len(PROFILES), help="only the first N profiles")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # Turkish text on Windows consoles.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = dataclasses.replace(Settings.from_env(),
                                       database_url=f"sqlite:///{Path(folder) / 'evaluation.sqlite3'}")
        if args.mode == "groq" and not settings.groq_api_key:
            raise SystemExit("GROQ_API_KEY is missing in backend/.env")
        app = create_app(settings)
        rows = []
        with TestClient(app) as client:
            catalog = {item.id: item for item in app.state.catalog}
            for number, row in enumerate(PROFILES[:args.limit], 1):
                result = measure(number, row, client, catalog, args.mode)
                rows.append(result)
                print(f"{number:2}/{args.limit} {result['status']} {result['error']}", flush=True)
                if result["error"] == "groq_daily_limit":
                    print("Daily Groq limit reached; stopping.")
                    break
                # Blocked profiles never reach Groq, so they need no pause.
                if args.mode == "groq" and not result["expected_block"] and number < args.limit:
                    time.sleep(args.pause)
        app.state.database.engine.dispose()
    RESULTS.mkdir(exist_ok=True)
    fields = ["profile", "goal", "areas", "expected_block", "status", "error", "correct_outcome", "seconds",
              "safety_violations", "violating_ids", "equipment_violations", "duration_fill_percent",
              "preference_percent", "different_exercises", "model"]
    for row in rows:
        row["model"] = settings.groq_model if args.mode == "groq" else ""
    with (RESULTS / f"{args.mode}.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, restval="")
        writer.writeheader()
        writer.writerows(rows)
    print(summarise())


if __name__ == "__main__":
    main()
