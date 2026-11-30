"""Brick 36: the whole journey through the API, from sign-up to a warning, and to deleting the account.
The AI reader is a pretend reader, so no test calls Google."""
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import models
import privacy
import reading_job
from database import Base, get_db
from reader import PrescriptionRead, ReadMedicine

PNG = b"\x89PNG\r\n\x1a\n" + b"fake image"
REAL_SCHEDULE = reading_job.schedule_reading
TODAY = date.today()


def med(written, name, strength=None, frequency=None, duration=None):
    return ReadMedicine(written_text=written, name=name, strength=strength, dose=None,
                        frequency=frequency, duration=duration, unclear=False)


def the_prescription():
    return PrescriptionRead(
        medicine_lines_on_page=3, prescription_date=TODAY.strftime("%d/%m/%Y"), doctor_name="Dr. A. Rao",
        medicines=[
            med("1. Tab Ecosprin 75 mg 1-0-0 x 30 days", "Tab Ecosprin", "75 mg", "1-0-0", "x 30 days"),
            med("2. Tab Zblood 5 mg 0-0-1 x 30 days", "Tab Zblood", "5 mg", "0-0-1", "x 30 days"),
            med("3. Tab Augmentin 625 1-0-1 x 5 days", "Tab Augmentin", "625", "1-0-1", "x 5 days"),
        ])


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
    monkeypatch.setattr(reading_job, "SessionLocal", Session)
    monkeypatch.setattr(reading_job, "schedule_reading", REAL_SCHEDULE)
    monkeypatch.setattr(reading_job, "read_with_ai", lambda path: the_prescription())
    monkeypatch.setenv("CONSENT_REQUIRED", "1")                   # the journey includes the consent step
    with Session() as db:                                         # a tiny interaction table, just for this test
        db.add(models.DrugInteraction(drug_a="aspirin", drug_b="warfarin", level="Major"))
        db.add(models.DrugInteraction(drug_a="amoxicillin", drug_b="warfarin", level="Moderate"))
        db.add(models.DrugInteraction(drug_a="clavulanic acid", drug_b="drugz", level="Minor"))   # only makes the name known
        db.commit()
    yield SimpleNamespace(client=TestClient(main.app), Session=Session)
    main.app.dependency_overrides.clear()


def signup_and_login(client, email):
    assert client.post("/signup", json={"email": email, "password": "Meera@12345"}).status_code == 201
    token = client.post("/login", data={"username": email, "password": "Meera@12345"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_the_whole_journey_from_signup_to_a_warning_and_back_out(env):
    c = env.client
    meera = signup_and_login(c, "meera@example.com")
    ravi = signup_and_login(c, "ravi@example.com")             # a second person, to check privacy all along

    # 1. consent comes before any photo goes to Google
    assert c.get("/consent", headers=meera).json()["accepted"] is False
    blocked = c.post("/prescriptions", headers=meera, data={"prescription_date": str(TODAY)},
                     files={"file": ("rx.png", PNG, "image/png")})
    assert blocked.status_code == 403
    assert c.post("/consent", headers=meera, json={"accept": True, "version": privacy.CONSENT_VERSION}).json()["accepted"]

    # 2. the medical history
    c.put("/profile", headers=meera, json={"full_name": "Meera Sharma", "age": 34, "sex": "female",
                                           "is_pregnant": False, "kidney_egfr": 90})
    c.post("/conditions", headers=meera, json={"name": "Hypertension", "acuity_type": "chronic"})
    c.post("/allergies", headers=meera, json={"substance": "Penicillin", "reaction": "Rash"})
    c.post("/doctors", headers=meera, json={"name": "Dr. Rao"})

    # 3. upload the photo; the app reads it in the background
    uploaded = c.post("/prescriptions", headers=meera, data={"prescription_date": str(TODAY)},
                      files={"file": ("rx.png", PNG, "image/png")})
    assert uploaded.status_code == 201
    pid = uploaded.json()["id"]
    assert c.get(f"/prescriptions/{pid}", headers=meera).json()["reading_status"] == "ready"
    assert c.get(f"/prescriptions/{pid}/file", headers=meera).status_code == 200
    assert c.get(f"/prescriptions/{pid}", headers=ravi).status_code == 404          # Ravi cannot see it

    # 4. the "check what was read" screen: salts are filled from the brand table where it is sure
    medicines = {m["name"]: m for m in c.get(f"/prescriptions/{pid}/medicines", headers=meera).json()}
    assert set(medicines) == {"Tab Ecosprin", "Tab Zblood", "Tab Augmentin"}
    assert all(m["confirmed"] is False for m in medicines.values())
    assert medicines["Tab Ecosprin"]["salt_name"] == "Aspirin"
    assert medicines["Tab Augmentin"]["salt_name"] == "Amoxicillin + Clavulanic acid"
    assert medicines["Tab Zblood"]["salt_name"] is None                                # not in the table
    assert c.get("/safety/check", headers=meera).json()["checked"] == []             # nothing is checked until confirmed

    # 5. the person fixes the missing salt and confirms the list
    assert c.put(f"/medicines/{medicines['Tab Zblood']['id']}/salt", headers=meera,
                 json={"salt_name": "Warfarin"}).status_code == 200
    confirmed = c.post(f"/prescriptions/{pid}/confirm", headers=meera, json={"nothing_is_missing": True})
    assert confirmed.status_code == 200, confirmed.text
    assert len(c.get("/medicines/current", headers=meera).json()) == 3
    assert c.get("/medicines/current", headers=ravi).json() == []

    # 6. the safety check finds the problems
    report = c.get("/safety/check", headers=meera).json()
    assert [w["medicine"] for w in report["allergy_warnings"]] == ["Tab Augmentin"]
    assert report["allergy_warnings"][0]["match"] == "same family"
    assert {frozenset((i["medicine_a"], i["medicine_b"])) for i in report["interactions"]} == {
        frozenset(("Tab Ecosprin", "Tab Zblood")), frozenset(("Tab Zblood", "Tab Augmentin"))}
    assert [i["severity"] for i in report["interactions"]] == ["Major", "Moderate"]  # the worst comes first
    assert report["not_checked"] == [] and report["questions"] == []
    assert any("doctor or pharmacist" in note for note in report["notes"])           # the reminder is always there
    assert c.get("/safety/check", headers=ravi).json()["checked"] == []

    # 7. the same result in simple words (no AI key in the tests, so the standard messages are used)
    explained = c.get("/safety/explain", headers=meera).json()
    assert {f["kind"] for f in explained["findings"]} == {"allergy", "interaction"}
    assert all(f["explained_by_ai"] is False and f["explanation"] for f in explained["findings"])
    assert "doctor or pharmacist" in explained["summary"]

    # 8. the person deletes the account: everything goes, and Ravi is untouched
    assert c.post("/me/delete", headers=meera, json={"password": "wrong-one"}).status_code == 401
    removed = c.post("/me/delete", headers=meera, json={"password": "Meera@12345"})
    assert removed.status_code == 200 and removed.json()["removed"]["medicines"] == 3
    assert c.get("/me", headers=meera).status_code == 401
    assert c.get("/me", headers=ravi).status_code == 200
    with env.Session() as db:
        assert db.query(models.Medicine).count() == 0 and db.query(models.Prescription).count() == 0


def test_a_missing_fact_is_asked_and_the_answer_is_used_and_marked(env):
    c = env.client
    ravi = signup_and_login(c, "ravi@example.com")
    c.put("/profile", headers=ravi, json={"full_name": "Ravi Kumar", "age": 58, "sex": "male"})
    pid = c.post("/prescriptions", headers=ravi, data={"prescription_date": str(TODAY)}).json()["id"]
    added = c.post(f"/prescriptions/{pid}/medicines", headers=ravi, json={"name": "Brufen 400", "duration_days": 5})
    assert added.json()["salt_name"] == "Ibuprofen" and added.json()["confirmed"] is True

    asked = c.get("/safety/explain", headers=ravi).json()["questions"]
    assert [q["key"] for q in asked] == ["kidney_egfr"]
    before = c.get("/safety/check", headers=ravi).json()
    assert before["illness_warnings"] == []                                          # without the number we do not guess

    answered = c.post("/questions/answer", headers=ravi, json={"key": "kidney_egfr", "value": 40}).json()
    assert answered["source"] == "told by the patient" and answered["remaining"] == []
    after = c.get("/safety/check", headers=ravi).json()
    assert [w["level"] for w in after["illness_warnings"]] == ["Caution"]
    assert "told by the patient" in after["illness_warnings"][0]["because_of"]
    assert after["questions"] == []
