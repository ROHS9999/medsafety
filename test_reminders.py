from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
from database import Base, get_db

TODAY = date.today()


def days_ago(n):
    return str(TODAY - timedelta(days=n))


def days_ahead(n):
    return str(TODAY + timedelta(days=n))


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
    yield SimpleNamespace(client=TestClient(main.app), Session=Session)
    main.app.dependency_overrides.clear()


def login(client, email="meera@example.com"):
    client.post("/signup", json={"email": email, "password": "password123"})
    token = client.post("/login", data={"username": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def profile(client, h, **fields):
    body = {"full_name": "Meera Sharma", "age": 34, "sex": "female", "blood_group": "B+"}
    body.update(fields)
    return client.put("/profile", headers=h, json=body)


def add_medicine(client, h, **fields):
    prescription = client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(1)}).json()["id"]
    body = {"name": "Dolo 650", "duration_days": 5, "dose": "Recorded dose", "frequency": "morning"}
    body.update(fields)
    response = client.post(f"/prescriptions/{prescription}/medicines", headers=h, json=body)
    assert response.status_code == 201, response.text
    return response.json()

import models
import reminders
from reminders import parse_frequency


# ---------------------------------------------------------------- reading the frequency

def test_common_frequencies_are_understood():
    cases = {
        "1-0-1": (2, []), "1\u20130\u20131": (2, []),      # the reader may write a long dash
        "0-0-1": (1, []), "1-1-1 after food": (3, []),
        "1-0-0-1": (2, []), "1-1-1-1": (4, []),
        "OD": (1, []), "1 OD": (1, []), "BD": (2, []), "bid": (2, []), "TDS": (3, []), "QID": (4, []),
        "HS": (1, ["night"]), "twice daily": (2, []), "once a day": (1, []),
    }
    for text, (times, slots) in cases.items():
        info = parse_frequency(text)
        assert (info.times_per_day, info.slots, info.understood) == (times, slots, True), text


def test_unclear_frequencies_are_never_guessed():
    for text in (None, "", "0-0-0", "1/2-0-1/2", "as directed", "weekly", "1-0"):
        info = parse_frequency(text)
        assert not info.understood and info.times_per_day is None, text
    sos = parse_frequency("SOS")
    assert sos.as_needed and sos.understood and sos.times_per_day is None


# ---------------------------------------------------------------- today's plan

def test_the_plan_groups_by_time_of_day_and_names_what_is_unclear(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Ecosprin 75", frequency="morning and night", duration_days=30)
    add_medicine(env.client, h, name="Vitamin D", frequency="morning", duration_days=30)
    add_medicine(env.client, h, name="Metformin", frequency="BD", duration_days=30)
    add_medicine(env.client, h, name="Cough syrup", frequency="SOS", duration_days=30)
    add_medicine(env.client, h, name="Mystery", frequency="as directed", duration_days=30)
    plan = env.client.get("/reminders/today", headers=h).json()
    assert plan["date"] == str(TODAY)
    assert plan["by_slot"] == {"morning": ["Ecosprin 75", "Vitamin D"], "night": ["Ecosprin 75"]}
    assert plan["no_fixed_time"] == ["Metformin"] and plan["as_needed"] == ["Cough syrup"] and plan["not_clear"] == ["Metformin", "Mystery"]
    by_name = {i["name"]: i for i in plan["items"]}
    assert "not clear" in by_name["Mystery"]["note"] and "timing needs confirmation" in by_name["Metformin"]["note"]
    assert "doctor" in plan["disclaimer"].lower()


def test_the_plan_only_has_medicines_that_are_on_today(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Finished", frequency="OD", start_date=days_ago(20), end_date=days_ago(10))
    add_medicine(env.client, h, name="Not started", frequency="OD", start_date=days_ahead(5), end_date=days_ahead(10))
    add_medicine(env.client, h, name="Today", frequency="OD", start_date=days_ago(2), end_date=str(TODAY))
    prescription = env.client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(1)}).json()["id"]
    with env.Session() as db:
        db.add(models.Medicine(user_id=1, prescription_id=prescription, name="Waiting", frequency="OD", confirmed=False))
        db.commit()
    assert [i["name"] for i in env.client.get("/reminders/today", headers=h).json()["items"]] == ["Today"]


# ---------------------------------------------------------------- things that need attention

def kinds(client, h):
    return [(r["kind"], r["title"]) for r in client.get("/reminders", headers=h).json()]


def test_a_course_ending_soon_is_reminded_and_a_long_one_is_not(env):
    h = login(env.client)
    add_medicine(env.client, h, name="Ends today", start_date=days_ago(4), end_date=str(TODAY))
    add_medicine(env.client, h, name="Ends soon", start_date=days_ago(4), end_date=days_ahead(3))
    add_medicine(env.client, h, name="Ends later", start_date=days_ago(4), end_date=days_ahead(4))
    add_medicine(env.client, h, name="No end", start_date=days_ago(4), duration_days=None)
    assert [item for item in kinds(env.client, h) if item[0] == "course_ending"] == [("course_ending", "Ends today: the course ends today"),
                                    ("course_ending", "Ends soon: the course ends in 3 day(s)")]
    first = env.client.get("/reminders", headers=h).json()[0]
    assert first["date"] == str(TODAY) and "Do not extend" in first["detail"]


def test_medicines_waiting_for_confirmation_are_reminded(env):
    h = login(env.client)
    prescription = env.client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(1)}).json()["id"]
    with env.Session() as db:
        for name in ("A", "B"):
            db.add(models.Medicine(user_id=1, prescription_id=prescription, name=name, confirmed=False))
        db.commit()
    assert kinds(env.client, h) == [("not_confirmed", "2 medicine(s) are waiting for you to confirm")]


def test_a_due_vaccine_and_open_questions_are_reminded(env, monkeypatch):
    h = login(env.client)
    profile(env.client, h, age=10)
    monkeypatch.setattr(reminders, "questions_for_user", lambda db, user_id, today=None: ["q1", "q2"])
    assert kinds(env.client, h) == [("questions", "2 follow-up question(s) are waiting"),
                                    ("vaccine", "Tetanus toxoid (TT) (TT at 10 years) is due")]


def test_a_new_person_has_no_reminders(env):
    h = login(env.client)
    assert env.client.get("/reminders", headers=h).json() == []
    assert env.client.get("/reminders/today", headers=h).json()["items"] == []
