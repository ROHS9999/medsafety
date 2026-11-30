from datetime import date, timedelta
import pytest
from test_reminders import env, login, add_medicine, TODAY, days_ago, days_ahead
from reminders import parse_frequency
import models


def get_plan(env, headers):
    return env.client.get("/reminders/today", headers=headers).json()


def test_complete_missing_duration_unclear_and_multiple_schedules(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Complete", frequency="08:00 and 20:00", start_date=str(TODAY), duration_days=3)
    add_medicine(env.client, h, name="Missing duration", frequency="morning", duration_days=None)
    add_medicine(env.client, h, name="Unclear frequency", frequency="as directed")
    add_medicine(env.client, h, name="Night", frequency="night")
    add_medicine(env.client, h, name="Missing dose", dose=None, frequency="morning")
    items = {item["name"]: item for item in get_plan(env, h)["items"]}
    assert items["Complete"]["slots"] == ["08:00", "20:00"]
    assert items["Complete"]["schedule_status"] == "scheduled"
    assert items["Complete"]["ends_on"] == str(TODAY + timedelta(days=2))
    assert items["Night"]["slots"] == ["night"]
    for name in ["Missing duration", "Unclear frequency", "Missing dose"]:
        assert items[name]["schedule_status"] == "needs_confirmation"
        assert items[name]["slots"] == []
        assert items[name]["schedule_issues"]
    reminders = env.client.get("/reminders", headers=h).json()
    pending = [r for r in reminders if r["kind"] == "schedule_needs_confirmation"]
    assert len(pending) == 3
    assert {r["ref_id"] for r in pending} == {items[name]["medicine_id"] for name in ["Missing duration", "Unclear frequency", "Missing dose"]}


def test_daily_counts_do_not_invent_timing_or_dose(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Daily", frequency="OD")
    add_medicine(env.client, h, name="Matrix", frequency="2-0-2", dose=None)
    plan = get_plan(env, h)
    assert plan["by_slot"] == {}
    assert all(item["schedule_status"] == "needs_confirmation" for item in plan["items"])
    matrix = next(item for item in plan["items"] if item["name"] == "Matrix")
    assert matrix["times_per_day"] == 2 and matrix["dose"] is None
    assert all(item["slots"] == [] for item in plan["items"])


@pytest.mark.parametrize("frequency", ["once weekly", "BD or OD", "morning on alternate days", "08:00?", "1-0-1/2", "twice daily every other day", "at night?"])
def test_ambiguous_or_non_daily_frequency_is_not_scheduled(frequency):
    assert not parse_frequency(frequency).understood


def test_manual_dates_and_derived_end_are_read_only(env):
    h = login(env.client)
    pid = env.client.post("/prescriptions", headers=h, data={"prescription_date": str(TODAY)}).json()["id"]
    with env.Session() as db:
        medicine = models.Medicine(user_id=1, prescription_id=pid, name="Derived", confirmed=True,
                                   start_date=TODAY, duration_days=2, dose="Written dose", frequency="morning")
        missing = models.Medicine(user_id=1, prescription_id=pid, name="No start", confirmed=True,
                                  dose="Written dose", frequency="night")
        expired = models.Medicine(user_id=1, prescription_id=pid, name="Derived expired", confirmed=True,
                                  start_date=TODAY-timedelta(days=10), duration_days=2, dose="Written dose", frequency="night")
        db.add_all([medicine, missing, expired]); db.commit()
        medicine_id = medicine.id
    items = {item["name"]: item for item in get_plan(env, h)["items"]}
    assert "Derived expired" not in items
    assert items["Derived"]["ends_on"] == str(TODAY+timedelta(days=1))
    assert items["No start"]["schedule_status"] == "needs_confirmation"
    with env.Session() as db:
        row = db.get(models.Medicine, medicine_id)
        assert row.end_date is None and row.duration_days == 2


def test_no_medicines_and_local_day_queries(env):
    h = login(env.client)
    assert get_plan(env, h)["items"] == []
    assert env.client.get("/reminders", headers=h).json() == []
    tomorrow = days_ahead(1)
    add_medicine(env.client, h, name="Tomorrow", frequency="morning", start_date=tomorrow, duration_days=1)
    assert get_plan(env, h)["items"] == []
    plan = env.client.get("/reminders/today?on_date="+tomorrow, headers=h).json()
    assert plan["date"] == tomorrow and plan["items"][0]["schedule_status"] == "scheduled"
    rem = env.client.get("/reminders?on_date="+tomorrow, headers=h).json()
    assert rem[0]["kind"] == "course_ending" and rem[0]["date"] == tomorrow
    assert env.client.get("/reminders/today?on_date=bad", headers=h).status_code == 422


def test_invalid_dates_and_repeated_names_keep_individual_ids(env):
    h = login(env.client)
    first = add_medicine(env.client, h, name="Same", frequency="morning")
    second = add_medicine(env.client, h, name="Same", frequency="night")
    with env.Session() as db:
        db.get(models.Medicine, first["id"]).duration_days = 100
        db.commit()
    items = get_plan(env, h)["items"]
    assert {item["medicine_id"] for item in items} == {first["id"], second["id"]}
    assert items[0]["schedule_status"] == "needs_confirmation"
    assert items[1]["schedule_status"] == "scheduled"


def test_owner_isolation(env):
    h = login(env.client)
    add_medicine(env.client, h)
    other = login(env.client, "other@example.com")
    assert get_plan(env, other)["items"] == []
    assert env.client.get("/reminders", headers=other).json() == []
    assert env.client.get("/reminders/today").status_code == 401


def test_explicit_ongoing_and_as_needed_are_not_given_fixed_alerts(env):
    h = login(env.client)
    m = add_medicine(env.client, h, frequency="night", duration_days=None)
    with env.Session() as db:
        db.get(models.Medicine, m["id"]).duration_text = "Continue"
        db.commit()
    add_medicine(env.client, h, name="As needed", frequency="PRN")
    items = {item["name"]: item for item in get_plan(env, h)["items"]}
    assert items["Dolo 650"]["schedule_status"] == "scheduled"
    assert items["Dolo 650"]["ends_on"] is None and items["Dolo 650"]["duration_text"] == "Continue"
    assert items["As needed"]["schedule_status"] == "as_needed"
    assert items["As needed"]["slots"] == []
