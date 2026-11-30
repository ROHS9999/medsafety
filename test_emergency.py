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

import models


def contact(client, h, **fields):
    body = {"name": "Ravi Sharma", "relation": "Husband", "phone": "+91 98765 43210"}
    body.update(fields)
    return client.post("/emergency-contacts", headers=h, json=body)


def meera(client, h):
    profile(client, h, is_pregnant=False, kidney_egfr=90)
    client.post("/conditions", headers=h, json={"name": "Hypertension", "severity": "moderate", "acuity_type": "chronic",
                                                "diagnosed_date": days_ago(2000)})
    client.post("/conditions", headers=h, json={"name": "Asthma", "acuity_type": "acute", "status": "resolved",
                                                "diagnosed_date": days_ago(100), "resolved_date": days_ago(70)})
    client.post("/allergies", headers=h, json={"substance": "Penicillin", "reaction": "Rash", "severity": "moderate"})
    client.post("/doctors", headers=h, json={"name": "Dr. Rao", "speciality": "General physician", "phone": "011 5550 1234"})
    add_medicine(client, h, name="Ecosprin 75", strength="75 mg", frequency="1-0-0", duration_days=30)
    add_medicine(client, h, name="Dolo 650", duration_days=5, start_date=days_ago(60), end_date=days_ago(56))
    contact(client, h)


# ---------------------------------------------------------------- the contacts

def test_a_contact_is_saved_listed_and_deleted(env):
    h = login(env.client)
    saved = contact(env.client, h, name="  Ravi Sharma  ")
    assert saved.status_code == 201 and saved.json()["name"] == "Ravi Sharma"
    assert [c["phone"] for c in env.client.get("/emergency-contacts", headers=h).json()] == ["+91 98765 43210"]
    assert env.client.delete(f"/emergency-contacts/{saved.json()['id']}", headers=h).status_code == 204
    assert env.client.get("/emergency-contacts", headers=h).json() == []


def test_a_bad_phone_or_name_is_refused(env):
    h = login(env.client)
    for fields in ({"phone": "call me"}, {"phone": "12"}, {"phone": "98765; DROP TABLE"}, {"name": ""}, {"name": "x" * 101}):
        assert contact(env.client, h, **fields).status_code == 422, fields
    assert contact(env.client, h, phone="(011) 2345-6789").status_code == 201


def test_only_five_contacts_and_nobody_else_can_touch_them(env):
    first, second = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    ids = [contact(env.client, first, name=f"Person {n}").json()["id"] for n in range(5)]
    assert contact(env.client, first, name="Sixth").status_code == 409
    assert env.client.delete(f"/emergency-contacts/{ids[0]}", headers=second).status_code == 404
    assert env.client.get("/emergency-contacts", headers=second).json() == []
    assert contact(env.client, second).status_code == 201                      # the limit is per person


# ---------------------------------------------------------------- the card

def test_the_card_has_what_a_helper_needs_and_leaves_out_what_is_over(env):
    h = login(env.client)
    meera(env.client, h)
    card = env.client.get("/emergency-card", headers=h).json()
    assert (card["name"], card["age"], card["blood_group"]) == ("Meera Sharma", 34, "B+")
    assert card["allergies"] == ["Penicillin (Rash, moderate)"]
    assert card["conditions"] == ["Hypertension (chronic, ongoing, moderate)"]          # the short-term illness that is over is left out
    assert len(card["medicines"]) == 1 and card["medicines"][0].startswith("Ecosprin 75") and "1-0-0" in card["medicines"][0]
    assert "Dolo" not in " ".join(card["medicines"])                                    # that course ended long ago
    assert card["doctors"] == ["Dr. Rao (General physician), 011 5550 1234"]
    assert [c["name"] for c in card["contacts"]] == ["Ravi Sharma"] and card["kidney_note"].startswith("eGFR 90")
    assert card["missing"] == []
    for needle in ("EMERGENCY CARD - Meera Sharma", "blood group B+", "ALLERGIES: Penicillin", "Ecosprin 75", "Ravi Sharma (Husband): +91 98765 43210"):
        assert needle in card["text"], needle
    assert "does not replace a doctor" in card["text"]


def test_an_empty_list_never_says_no_allergies(env):
    h = login(env.client)
    card = env.client.get("/emergency-card", headers=h).json()
    assert card["name"] is None and card["allergies"] == [] and "Profile (name, age, sex)" in card["missing"]
    assert "Emergency contact" in card["missing"]
    assert "ALLERGIES: none recorded (this does not prove there are none)" in card["text"]
    assert "no allergies" not in card["text"].lower().replace("none recorded", "")


def test_medicines_not_confirmed_are_kept_off_the_card_and_flagged(env):
    h = login(env.client)
    profile(env.client, h)
    prescription = env.client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(1)}).json()["id"]
    with env.Session() as db:
        db.add(models.Medicine(user_id=1, prescription_id=prescription, name="Read by AI", confirmed=False))
        db.commit()
    card = env.client.get("/emergency-card", headers=h).json()
    assert card["medicines"] == [] and any("not confirmed" in line for line in card["missing"])


def test_one_person_never_sees_another_persons_card(env):
    first, second = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    meera(env.client, first)
    card = env.client.get("/emergency-card", headers=second).json()
    assert card["name"] is None and card["allergies"] == [] and card["medicines"] == [] and card["contacts"] == []


def test_deleting_the_account_removes_contacts_and_doses_too(env):
    h = login(env.client)
    contact(env.client, h)
    env.client.post("/vaccinations", headers=h, json={"vaccine_code": "bcg", "given_on": days_ago(400)})
    result = env.client.post("/me/delete", headers=h, json={"password": "password123"})
    assert result.status_code == 200 and result.json()["removed"]["emergency_contacts"] == 1
    assert result.json()["removed"]["vaccinations"] == 1
    with env.Session() as db:
        assert db.query(models.EmergencyContact).count() == 0 and db.query(models.Vaccination).count() == 0


def test_the_new_pages_need_a_login(env):
    for path in ("/emergency-card", "/emergency-contacts", "/reminders", "/reminders/today", "/vaccines", "/vaccinations"):
        assert env.client.get(path).status_code == 401, path
