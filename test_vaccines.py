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
    body = {"name": "Dolo 650", "duration_days": 5}
    body.update(fields)
    response = client.post(f"/prescriptions/{prescription}/medicines", headers=h, json=body)
    assert response.status_code == 201, response.text
    return response.json()

import vaccines

HEADER = "code,vaccine,dose,group,when_text,age_from_years,age_to_years,note,source\n"


def schedule_file(tmp_path, body):
    path = tmp_path / "schedule.csv"
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def status(client, h):
    return {item["code"]: item for item in client.get("/vaccines", headers=h).json()["items"]}


def record(client, h, code, given_on, **extra):
    return client.post("/vaccinations", headers=h, json={"vaccine_code": code, "given_on": given_on, **extra})


# ---------------------------------------------------------------- the schedule table

def test_the_shipped_schedule_is_complete_and_names_its_source():
    items = vaccines.load_schedule()
    assert len(items) == 31 and len({i.code for i in items}) == 31
    assert {i.group for i in items} == {"pregnancy", "infant", "child"}
    assert [i.code for i in items if i.age_from_years is not None] == ["dpt_booster_2", "tt_10y", "tt_16y"]
    assert all("MoHFW" in i.source and "verify" in i.source for i in items)


def test_mistakes_in_the_schedule_file_are_reported_with_the_row(tmp_path):
    for body, message in [
        ("a,Vax,1,child,now,,,,src\na,Vax,2,child,now,,,,src\n", "row 3"),         # the same code twice
        ("a,Vax,1,adult,now,,,,src\n", "group"),                                   # a group that does not exist
        ("a,Vax,1,child,now,5,,,src\n", "both ages"),                              # only one age
        ("a,Vax,1,child,now,7,5,,src\n", "both ages"),                             # from is after to
        ("a,Vax,1,child,now,,,,\n", "source"),                                     # no source
    ]:
        with pytest.raises(ValueError, match=message):
            vaccines.load_schedule(schedule_file(tmp_path, body))


def test_everyone_can_read_the_schedule_without_logging_in(env):
    rows = env.client.get("/vaccines/schedule").json()
    assert len(rows) == 31 and rows[0]["code"] == "tt_1" and "MoHFW" in rows[0]["source"]


# ---------------------------------------------------------------- the person's records

def test_a_dose_can_be_saved_listed_and_deleted(env):
    h = login(env.client)
    saved = record(env.client, h, "TT_10Y", days_ago(30), note="School camp")
    assert saved.status_code == 201
    body = saved.json()
    assert (body["vaccine_code"], body["vaccine"], body["dose"], body["note"]) == ("tt_10y", "Tetanus toxoid (TT)", "TT at 10 years", "School camp")
    assert [r["vaccine_code"] for r in env.client.get("/vaccinations", headers=h).json()] == ["tt_10y"]
    assert env.client.delete(f"/vaccinations/{body['id']}", headers=h).status_code == 204
    assert env.client.get("/vaccinations", headers=h).json() == []


def test_bad_records_are_refused_with_a_clear_message(env):
    h = login(env.client)
    assert record(env.client, h, "made_up", days_ago(1)).status_code == 422
    assert record(env.client, h, "tt_10y", days_ahead(3)).status_code == 422          # not in the future
    assert record(env.client, h, "tt_10y", days_ago(5)).status_code == 201
    assert record(env.client, h, "tt_10y", days_ago(5)).status_code == 409            # the same dose and date again


def test_nobody_can_see_or_delete_another_persons_doses(env):
    first, second = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    saved = record(env.client, first, "bcg", days_ago(400)).json()
    assert env.client.get("/vaccinations", headers=second).json() == []
    assert env.client.delete(f"/vaccinations/{saved['id']}", headers=second).status_code == 404
    assert len(env.client.get("/vaccinations", headers=first).json()) == 1


# ---------------------------------------------------------------- what is due

def test_the_age_decides_due_upcoming_or_past(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    items = status(env.client, h)
    assert items["tt_10y"]["status"] == "due" and items["tt_16y"]["status"] == "upcoming"
    assert items["dpt_booster_2"]["status"] == "past_window"
    profile(env.client, h, age=6)
    assert status(env.client, h)["dpt_booster_2"]["status"] == "due"                  # the PDF says 5-6 years
    profile(env.client, h, age=7)
    assert status(env.client, h)["dpt_booster_2"]["status"] == "past_window"


def test_a_saved_dose_turns_the_status_into_given(env):
    h = login(env.client)
    profile(env.client, h, age=10)
    record(env.client, h, "tt_10y", days_ago(20))
    item = status(env.client, h)["tt_10y"]
    assert item["status"] == "given" and item["given_on"] == days_ago(20)


def test_adults_babies_and_no_age_get_honest_notes(env):
    h = login(env.client)
    assert "age" in env.client.get("/vaccines", headers=h).json()["notes"][0].lower()          # no profile yet
    profile(env.client, h, age=34)
    adult = env.client.get("/vaccines", headers=h).json()
    assert any("no adult doses" in n for n in adult["notes"]) and adult["source"].startswith("MoHFW")
    assert "ask your doctor" in adult["disclaimer"].lower() or "doctor" in adult["disclaimer"].lower()
    profile(env.client, h, age=3)
    baby = env.client.get("/vaccines", headers=h).json()
    assert any("weeks or months" in n for n in baby["notes"])
    assert {i["status"] for i in baby["items"]} == {"upcoming"}


def test_pregnancy_follows_the_tt_steps(env):
    h = login(env.client)
    profile(env.client, h, age=28, is_pregnant=True)
    only = lambda: [i for i in env.client.get("/vaccines", headers=h).json()["items"] if i["code"].startswith("tt_") and i["code"] not in ("tt_10y", "tt_16y")]
    assert [(i["code"], i["status"]) for i in only()] == [("tt_1", "due")]
    record(env.client, h, "tt_1", days_ago(10))
    step = only()[0]
    assert (step["code"], step["status"], step["due_on"]) == ("tt_2", "upcoming", days_ahead(18))     # 4 weeks after TT-1
    record(env.client, h, "tt_1", days_ago(40))
    assert [(i["code"], i["status"]) for i in only()] == [("tt_2", "due")]
    record(env.client, h, "tt_2", days_ago(5))
    assert [(i["code"], i["status"]) for i in only()] == [("tt_2", "given")]


def test_an_earlier_pregnancy_with_two_doses_leads_to_a_booster(env):
    h = login(env.client)
    profile(env.client, h, age=30, is_pregnant=True)
    record(env.client, h, "tt_2", days_ago(500))                   # within the last 3 years, but not this pregnancy
    pregnancy = [i for i in env.client.get("/vaccines", headers=h).json()["items"] if i["code"] == "tt_booster"]
    assert pregnancy and pregnancy[0]["status"] == "due"
    record(env.client, h, "tt_2", days_ago(2000))                  # a dose older than 3 years does not count
    h2 = login(env.client, "other@example.com")
    profile(env.client, h2, age=30, is_pregnant=True)
    record(env.client, h2, "tt_2", days_ago(2000))
    assert [i["code"] for i in env.client.get("/vaccines", headers=h2).json()["items"] if i["code"].startswith("tt_") and i["code"] not in ("tt_10y", "tt_16y")] == ["tt_1"]


def test_without_pregnancy_there_are_no_pregnancy_doses(env):
    h = login(env.client)
    profile(env.client, h, age=30, is_pregnant=False)
    assert not [i for i in env.client.get("/vaccines", headers=h).json()["items"] if i["code"] in ("tt_1", "tt_2", "tt_booster")]
