"""Active / Stopped / Completed medicines (medstate.py) and everything that must agree with it.
Made-up drug names are used for the safety checks, so these tests claim nothing about real medicines."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import manual_medicines
import medstate
import models
from database import Base, get_db
from knowledge import Knowledge
from safety import check_for_user

TODAY = date.today()
MADE_UP = Knowledge(
    allergy_families=[], illness_rules=[],
    half_lives={"drugx": {"hours": 24.0, "override_days": None, "note": ""}},     # washout 5 days
)


def day(offset):
    return TODAY + timedelta(days=offset)


def med(**fields):
    base = dict(confirmed=True, start_date=day(-10), end_date=None, duration_days=None, stopped_on=None)
    base.update(fields)
    return SimpleNamespace(**base)


# ------------------------------------------------------------------ the state rules
def test_no_end_date_is_active_long_term():
    assert medstate.state_of(med()) == "active"


def test_course_ending_today_is_still_active_and_yesterday_is_completed():
    assert medstate.state_of(med(end_date=day(0))) == "active"
    assert medstate.state_of(med(end_date=day(-1))) == "completed"


def test_end_from_start_plus_duration_counts_when_no_end_date():
    assert medstate.state_of(med(start_date=day(-10), duration_days=5)) == "completed"
    assert medstate.state_of(med(start_date=day(-2), duration_days=5)) == "active"


def test_stopped_wins_over_dates_and_unconfirmed_is_never_tracked():
    assert medstate.state_of(med(stopped_on=day(0), end_date=day(-1))) == "stopped"
    assert medstate.state_of(med(confirmed=False)) == "unconfirmed"


def test_stop_records_first_day_not_taken_and_last_day_taken():
    m = med()
    medstate.stop(m, TODAY)
    assert m.stopped_on == TODAY and m.end_date == day(-1)
    assert medstate.state_of(m) == "stopped"          # stopped today, no waiting until tomorrow


def test_stop_on_a_past_date_and_when_started_today():
    m = med()
    medstate.stop(m, TODAY, on=day(-3))
    assert m.stopped_on == day(-3) and m.end_date == day(-4)
    same_day = med(start_date=TODAY)
    medstate.stop(same_day, TODAY)
    assert same_day.end_date == TODAY and medstate.never_taken(same_day)


@pytest.mark.parametrize("m,kwargs,code", [
    (med(confirmed=False), {}, 409),
    (med(end_date=day(-1)), {}, 409),                  # already completed
    (med(stopped_on=day(-1), end_date=day(-2)), {}, 409),
    (med(), {"on": day(1)}, 422),                      # future
    (med(), {"on": day(-11)}, 422),                    # before start
])
def test_stop_refuses_with_a_plain_reason(m, kwargs, code):
    with pytest.raises(medstate.StateError) as problem:
        medstate.stop(m, TODAY, **kwargs)
    assert problem.value.status_code == code and problem.value.message


def test_resume_goes_back_to_the_planned_course():
    m = med(start_date=day(-2), duration_days=10)
    medstate.stop(m, TODAY)
    medstate.resume(m)
    assert m.stopped_on is None and m.end_date == day(7) and medstate.state_of(m) == "active"
    with pytest.raises(medstate.StateError):
        medstate.resume(m)


# ------------------------------------------------------------------ through the API
@pytest.fixture()
def env(tmp_path, monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(main, "UPLOAD_DIR", str(tmp_path))
    with Session() as db:
        for a, b, level in [("drugx", "drugy", "Major"), ("drugy", "drugz", "Moderate")]:
            db.add(models.DrugInteraction(drug_a=a, drug_b=b, level=level))
        db.commit()
    yield SimpleNamespace(client=TestClient(main.app), Session=Session)
    main.app.dependency_overrides.clear()


def login(client, email="meera@example.com"):
    client.post("/signup", json={"email": email, "password": "password123"})
    token = client.post("/login", data={"username": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def add(client, h, name, salt=None, start=-10, end=None, frequency="morning", confirmed=True):
    body = {"name": name, "dose": "1 tablet", "frequency": frequency, "start_date": str(day(start)), "confirmed": confirmed}
    if end is not None:
        body["end_date"] = str(day(end))
    if salt:
        body["salt_name"] = salt
    response = client.post("/medicines/manual", json=body, headers=h)
    assert response.status_code == 201, response.text
    return response.json()


def names(rows):
    return [r["name"] for r in rows]


def test_api_reports_status_for_active_stopped_and_completed(env):
    h = login(env.client)
    active, stopped = add(env.client, h, "ActiveMed"), add(env.client, h, "StoppedMed")
    done = add(env.client, h, "DoneMed", start=-20, end=-5)
    assert env.client.post(f"/medicines/{stopped['id']}/stop", headers=h).status_code == 200

    everything = {m["name"]: m for m in env.client.get("/medicines", headers=h).json()}
    assert everything["ActiveMed"]["status"] == "active"
    assert everything["StoppedMed"]["status"] == "stopped" and everything["StoppedMed"]["stopped_on"] == str(TODAY)
    assert everything["DoneMed"]["status"] == "completed"
    assert names(env.client.get("/medicines/current", headers=h).json()) == ["ActiveMed"]
    assert active["status"] == "active" and done["status"] == "completed"


def test_stopped_and_completed_medicines_stay_in_history_and_nothing_is_deleted(env):
    h = login(env.client)
    stopped = add(env.client, h, "StoppedMed")
    add(env.client, h, "DoneMed", start=-20, end=-5)
    before = len(env.client.get("/medicines", headers=h).json())
    env.client.post(f"/medicines/{stopped['id']}/stop", headers=h)
    after = env.client.get("/medicines", headers=h).json()
    assert len(after) == before == 2
    row = next(m for m in after if m["name"] == "StoppedMed")
    assert row["start_date"] == str(day(-10)) and row["dose"] == "1 tablet" and row["confirmed"] is True
    summary = {s["title"]: s["lines"] for s in env.client.get("/summary", headers=h).json()["sections"]}
    assert summary["Medicines now"] == ["None."]
    assert any("StoppedMed" in line and "stopped" in line for line in summary["Past medicines (stopped or completed)"])
    assert any("DoneMed" in line for line in summary["Past medicines (stopped or completed)"])


def test_reminders_and_emergency_card_drop_stopped_and_completed_medicines(env):
    h = login(env.client)
    add(env.client, h, "KeepMed")
    stop_me = add(env.client, h, "StopMe")
    add(env.client, h, "DoneMed", start=-20, end=-5)
    assert "StopMe" in names(env.client.get("/reminders/today", headers=h).json()["items"])
    env.client.post(f"/medicines/{stop_me['id']}/stop", headers=h)

    plan = env.client.get("/reminders/today", headers=h).json()
    assert names(plan["items"]) == ["KeepMed"]
    assert "StopMe" not in sum(plan["by_slot"].values(), []) + plan["not_clear"] + plan["no_fixed_time"]
    titles = " ".join(r["title"] for r in env.client.get("/reminders", headers=h).json())
    assert "StopMe" not in titles and "DoneMed" not in titles
    card = env.client.get("/emergency-card", headers=h).json()
    assert " ".join(card["medicines"]).count("StopMe") == 0 and "KeepMed" in " ".join(card["medicines"])


def test_stop_errors_through_the_api(env):
    h = login(env.client)
    done = add(env.client, h, "DoneMed", start=-20, end=-5)
    waiting = add(env.client, h, "Draft", confirmed=False)
    live = add(env.client, h, "LiveMed")
    assert env.client.post(f"/medicines/{done['id']}/stop", headers=h).status_code == 409
    assert env.client.post(f"/medicines/{waiting['id']}/stop", headers=h).status_code == 409
    assert env.client.post(f"/medicines/{live['id']}/stop", json={"stopped_on": str(day(2))}, headers=h).status_code == 422
    assert env.client.post(f"/medicines/{live['id']}/stop", headers=h).status_code == 200
    assert env.client.post(f"/medicines/{live['id']}/stop", headers=h).status_code == 409
    assert env.client.post("/medicines/9999/stop", headers=h).status_code == 404


def test_one_patient_cannot_stop_anothers_medicine(env):
    mine = add(env.client, login(env.client), "MineMed")
    other = login(env.client, "other@example.com")
    assert env.client.post(f"/medicines/{mine['id']}/stop", headers=other).status_code == 404


def test_resume_makes_it_active_again(env):
    h = login(env.client)
    m = add(env.client, h, "StopMe")
    env.client.post(f"/medicines/{m['id']}/stop", headers=h)
    back = env.client.post(f"/medicines/{m['id']}/resume", headers=h).json()
    assert back["status"] == "active" and back["stopped_on"] is None
    assert names(env.client.get("/reminders/today", headers=h).json()["items"]) == ["StopMe"]


def test_editing_a_stopped_medicine_does_not_undo_the_stop(env):
    h = login(env.client)
    m = add(env.client, h, "StopMe")
    env.client.post(f"/medicines/{m['id']}/stop", headers=h)
    edited = env.client.put(f"/medicines/{m['id']}", headers=h,
                            json={"name": "StopMe", "dose": "2 tablets", "end_date": str(day(30))}).json()
    assert edited["dose"] == "2 tablets" and edited["status"] == "stopped" and edited["end_date"] == str(day(-1))


def test_old_and_new_prescription_records_are_kept(env):
    h = login(env.client)
    old = add(env.client, h, "OldMed", start=-60, end=-30)
    new = add(env.client, h, "NewMed")
    env.client.post(f"/medicines/{new['id']}/stop", headers=h)
    with env.Session() as db:
        assert db.query(models.Medicine).count() == 2
        assert db.query(models.Prescription).count() == 2
        assert {old["prescription_id"], new["prescription_id"]} == {m.prescription_id for m in db.query(models.Medicine)}
        assert db.query(models.Medicine).filter_by(name="OldMed").one().end_date == day(-30)      # untouched


# ------------------------------------------------------------------ the safety check
def test_safety_uses_the_same_definition_and_keeps_recent_exposure(env):
    h = login(env.client)
    uid = env.client.get("/me", headers=h).json()["id"]
    x = add(env.client, h, "XMed", salt="drugx")
    add(env.client, h, "YMed", salt="drugy")
    with env.Session() as db:
        both = check_for_user(db, uid, knowledge=MADE_UP)
    assert len(both.interactions) == 1 and both.interactions[0].severity == "Major"

    env.client.post(f"/medicines/{x['id']}/stop", headers=h)             # drugx: 5-day washout, stopped today
    with env.Session() as db:
        after = check_for_user(db, uid, knowledge=MADE_UP)
    assert len(after.interactions) == 1                                  # still in the body: recent exposure counts
    assert "stopped on" in after.still_in_body[0] and "XMed" in after.still_in_body[0]


def test_stopped_medicine_with_no_known_washout_leaves_the_check(env):
    h = login(env.client)
    uid = env.client.get("/me", headers=h).json()["id"]
    z = add(env.client, h, "ZMed", salt="drugz")                         # no half-life data
    add(env.client, h, "YMed", salt="drugy")
    with env.Session() as db:
        assert len(check_for_user(db, uid, knowledge=MADE_UP).interactions) == 1
    env.client.post(f"/medicines/{z['id']}/stop", headers=h)
    with env.Session() as db:
        report = check_for_user(db, uid, knowledge=MADE_UP)
    assert report.interactions == [] and [c.name for c in report.checked] == ["YMed"]


def test_medicine_stopped_long_ago_leaves_the_check_but_not_the_history(env):
    h = login(env.client)
    uid = env.client.get("/me", headers=h).json()["id"]
    x = add(env.client, h, "XMed", salt="drugx", start=-60)
    add(env.client, h, "YMed", salt="drugy")
    assert env.client.post(f"/medicines/{x['id']}/stop", json={"stopped_on": str(day(-20))}, headers=h).status_code == 200
    with env.Session() as db:
        report = check_for_user(db, uid, knowledge=MADE_UP)
    assert report.interactions == [] and report.still_in_body == []
    assert "XMed" in names(env.client.get("/medicines", headers=h).json())


def test_completed_course_is_checked_only_while_in_the_body(env):
    h = login(env.client)
    uid = env.client.get("/me", headers=h).json()["id"]
    add(env.client, h, "XMed", salt="drugx", start=-20, end=-2)          # ended 2 days ago, 5-day washout
    add(env.client, h, "YMed", salt="drugy")
    with env.Session() as db:
        recent = check_for_user(db, uid, knowledge=MADE_UP)
    assert len(recent.interactions) == 1 and "course ended" in recent.still_in_body[0]
    with env.Session() as db:
        later = check_for_user(db, uid, today=day(10), knowledge=MADE_UP)
    assert later.interactions == [] and later.still_in_body == []


def test_medicine_stopped_the_day_it_started_was_never_taken(env):
    h = login(env.client)
    uid = env.client.get("/me", headers=h).json()["id"]
    x = add(env.client, h, "XMed", salt="drugx", start=0)
    add(env.client, h, "YMed", salt="drugy")
    env.client.post(f"/medicines/{x['id']}/stop", headers=h)
    with env.Session() as db:
        assert check_for_user(db, uid, knowledge=MADE_UP).interactions == []


# ------------------------------------------------------------------ an existing database keeps its data
def test_existing_database_gets_the_new_column_and_keeps_its_rows():
    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE medicines (id INTEGER PRIMARY KEY, name VARCHAR)"))
        connection.execute(text("INSERT INTO medicines (id, name) VALUES (1, 'Old record')"))
    manual_medicines.upgrade_medicine_columns(engine)
    manual_medicines.upgrade_medicine_columns(engine)                    # safe to repeat
    with engine.connect() as connection:
        assert "stopped_on" in {c["name"] for c in inspect(connection).get_columns("medicines")}
        assert connection.execute(text("SELECT name, stopped_on FROM medicines")).fetchall() == [("Old record", None)]
