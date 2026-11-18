from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import models
from database import Base, get_db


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
    client.post("/signup", json={"email": email, "password": "Meera@12345"})
    token = client.post("/login", data={"username": email, "password": "Meera@12345"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def set_profile(client, headers, **fields):
    body = {"full_name": "Meera Sharma", **fields}
    assert client.put("/profile", headers=headers, json=body).status_code == 200


def take(client, headers, name, salt, days=30):
    """Adds a confirmed medicine that is being taken now."""
    prescription = client.post("/prescriptions", headers=headers, data={"prescription_date": str(date.today())}).json()
    medicine = client.post(f"/prescriptions/{prescription['id']}/medicines", headers=headers,
                           json={"name": name, "duration_days": days}).json()
    assert client.put(f"/medicines/{medicine['id']}/salt", headers=headers, json={"salt_name": salt}).status_code == 200
    return medicine["id"]


def add_condition(client, headers, name, days_ago, acuity="acute"):
    body = {"name": name, "acuity_type": acuity, "status": "ongoing",
            "diagnosed_date": str(date.today() - timedelta(days=days_ago))}
    return client.post("/conditions", headers=headers, json=body).json()["id"]


def keys(client, headers):
    return [q["key"] for q in client.get("/questions", headers=headers).json()]


# ---------------------------------------------------------------- when we ask

def test_no_questions_without_a_profile(env):
    h = login(env.client)
    take(env.client, h, "Brufen", "Ibuprofen")
    assert env.client.get("/questions", headers=h).json() == []


def test_no_questions_when_nothing_is_missing(env):
    h = login(env.client)
    set_profile(env.client, h, sex="female", age=28, is_pregnant=False, kidney_egfr=90)
    take(env.client, h, "Brufen", "Ibuprofen")
    assert keys(env.client, h) == []


def test_kidney_question_only_when_a_medicine_needs_it(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40)
    take(env.client, h, "Crocin", "Paracetamol")
    assert keys(env.client, h) == []                       # paracetamol has no kidney rule
    take(env.client, h, "Brufen", "Ibuprofen")
    questions = env.client.get("/questions", headers=h).json()
    assert [q["key"] for q in questions] == ["kidney_egfr"]
    assert questions[0]["answer_type"] == "number"


def test_a_kidney_test_result_means_no_kidney_question(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40)
    env.client.post("/labs", headers=h, json={"test_name": "eGFR", "value": 80, "taken_on": str(date.today())})
    take(env.client, h, "Brufen", "Ibuprofen")
    assert keys(env.client, h) == []


def test_pregnancy_question_rules(env):
    h = login(env.client)
    set_profile(env.client, h, sex="female", age=28)
    take(env.client, h, "Brufen", "Ibuprofen")
    assert "pregnancy" in keys(env.client, h)
    set_profile(env.client, h, sex="male", age=28)
    assert "pregnancy" not in keys(env.client, h)           # not for males
    set_profile(env.client, h, sex="female", age=70)
    assert "pregnancy" not in keys(env.client, h)           # outside the age range
    set_profile(env.client, h, sex="female", age=28, is_pregnant=False)
    assert "pregnancy" not in keys(env.client, h)           # already known
    set_profile(env.client, h, sex="female", age=28)
    h2 = login(env.client, "other@example.com")
    set_profile(env.client, h2, sex="female", age=28)
    take(env.client, h2, "Crocin", "Paracetamol")
    assert keys(env.client, h2) == []                       # no medicine needs the answer


def test_old_ongoing_short_term_illness_is_asked_about(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40, kidney_egfr=90)
    take(env.client, h, "Brufen", "Ibuprofen")
    new = add_condition(env.client, h, "Asthma", days_ago=10)
    assert keys(env.client, h) == []                        # too recent
    env.client.delete(f"/conditions/{new}", headers=h)
    old = add_condition(env.client, h, "Asthma", days_ago=60)
    questions = env.client.get("/questions", headers=h).json()
    assert [(q["key"], q["condition_id"]) for q in questions] == [("condition_ongoing", old)]
    add_condition(env.client, h, "Broken wrist", days_ago=60)    # no medicine has a rule for it
    assert len(env.client.get("/questions", headers=h).json()) == 1
    add_condition(env.client, h, "Asthma", days_ago=90, acuity="chronic")   # long-term: never asked
    assert len(env.client.get("/questions", headers=h).json()) == 1


# ---------------------------------------------------------------- answering

def test_kidney_answer_is_saved_marked_and_used(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40)
    take(env.client, h, "Brufen", "Ibuprofen")
    reply = env.client.post("/questions/answer", headers=h, json={"key": "kidney_egfr", "value": 40})
    assert reply.status_code == 200
    assert reply.json()["source"] == "told by the patient"
    assert reply.json()["remaining"] == []
    assert env.client.get("/profile", headers=h).json()["kidney_egfr"] == 40
    answers = env.client.get("/answers", headers=h).json()
    assert [(a["key"], a["answer"], a["source"]) for a in answers] == [("kidney_egfr", "40.0", "told by the patient")]
    report = env.client.get("/safety/check", headers=h).json()
    assert any("told by the patient" in w["because_of"] for w in report["illness_warnings"])
    assert report["questions"] == []


def test_a_value_changed_later_in_the_profile_is_no_longer_told_by_the_patient(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40)
    take(env.client, h, "Brufen", "Ibuprofen")
    env.client.post("/questions/answer", headers=h, json={"key": "kidney_egfr", "value": 40})
    set_profile(env.client, h, sex="male", age=40, kidney_egfr=35)
    report = env.client.get("/safety/check", headers=h).json()
    reasons = [w["because_of"] for w in report["illness_warnings"]]
    assert reasons and all("told by the patient" not in r for r in reasons)


def test_pregnancy_answer_is_marked_in_the_warning(env):
    h = login(env.client)
    set_profile(env.client, h, sex="female", age=28, kidney_egfr=90)
    take(env.client, h, "Brufen", "Ibuprofen")
    env.client.post("/questions/answer", headers=h, json={"key": "pregnancy", "value": True})
    assert env.client.get("/profile", headers=h).json()["is_pregnant"] is True
    report = env.client.get("/safety/check", headers=h).json()
    assert any("pregnancy (told by the patient)" in w["because_of"] for w in report["illness_warnings"])


def test_illness_over_is_saved_and_ignored(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40, kidney_egfr=90)
    take(env.client, h, "Brufen", "Ibuprofen")
    condition_id = add_condition(env.client, h, "Asthma", days_ago=60)
    before = env.client.get("/safety/check", headers=h).json()
    assert any(w["illness"] == "asthma" for w in before["illness_warnings"])
    reply = env.client.post("/questions/answer", headers=h,
                            json={"key": "condition_ongoing", "condition_id": condition_id, "value": False})
    assert reply.status_code == 200
    condition = env.client.get("/conditions", headers=h).json()[0]
    assert condition["status"] == "resolved" and condition["resolved_date"] == str(date.today())
    after = env.client.get("/safety/check", headers=h).json()
    assert not any(w["illness"] == "asthma" for w in after["illness_warnings"])
    assert any("told by the patient" in text for text in after["conditions_ignored"])


def test_illness_still_going_is_kept_and_not_asked_again_soon(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40, kidney_egfr=90)
    take(env.client, h, "Brufen", "Ibuprofen")
    condition_id = add_condition(env.client, h, "Asthma", days_ago=60)
    env.client.post("/questions/answer", headers=h,
                    json={"key": "condition_ongoing", "condition_id": condition_id, "value": True})
    assert env.client.get("/conditions", headers=h).json()[0]["status"] == "ongoing"
    assert keys(env.client, h) == []


def test_bad_answers_are_refused(env):
    h = login(env.client)
    set_profile(env.client, h, sex="female", age=28)
    take(env.client, h, "Brufen", "Ibuprofen")
    post = lambda body: env.client.post("/questions/answer", headers=h, json=body)
    assert post({"key": "kidney_egfr", "value": 500}).status_code == 422       # too big
    assert post({"key": "kidney_egfr", "value": True}).status_code == 422      # a yes/no for a number
    assert post({"key": "pregnancy", "value": 1}).status_code == 422           # a number for a yes/no
    assert post({"key": "pregnancy", "value": "yes"}).status_code == 422       # text is not accepted
    assert post({"key": "something_else", "value": True}).status_code == 409   # not an open question
    assert post({"key": "condition_ongoing", "condition_id": 999, "value": True}).status_code == 409
    assert env.client.get("/answers", headers=h).json() == []                  # nothing was saved


def test_explain_also_carries_the_questions(env):
    h = login(env.client)
    set_profile(env.client, h, sex="male", age=40)
    take(env.client, h, "Brufen", "Ibuprofen")
    body = env.client.get("/safety/explain", headers=h).json()
    assert [q["key"] for q in body["questions"]] == ["kidney_egfr"]


def test_one_person_never_sees_or_changes_another_persons_questions(env):
    a = login(env.client, "a@example.com")
    b = login(env.client, "b@example.com")
    set_profile(env.client, a, sex="male", age=40)
    take(env.client, a, "Brufen", "Ibuprofen")
    assert keys(env.client, b) == []
    assert env.client.post("/questions/answer", headers=b, json={"key": "kidney_egfr", "value": 40}).status_code == 409
    env.client.post("/questions/answer", headers=a, json={"key": "kidney_egfr", "value": 40})
    assert env.client.get("/answers", headers=b).json() == []
    assert len(env.client.get("/answers", headers=a).json()) == 1


def test_questions_need_login(env):
    assert env.client.get("/questions").status_code == 401
    assert env.client.post("/questions/answer", json={"key": "pregnancy", "value": True}).status_code == 401
    assert env.client.get("/answers").status_code == 401