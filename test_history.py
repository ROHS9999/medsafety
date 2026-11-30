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


def fill(client, h):
    """Meera: a profile, two illnesses (one over), an allergy, two test results, a doctor, two prescriptions."""
    client.put("/profile", headers=h, json={"full_name": "Meera Sharma", "age": 34, "sex": "female",
                                            "blood_group": "B+", "is_pregnant": False, "kidney_egfr": 90})
    client.post("/conditions", headers=h, json={"name": "Hypertension", "severity": "moderate", "acuity_type": "chronic",
                                                "diagnosed_date": days_ago(2000)})
    client.post("/conditions", headers=h, json={"name": "Asthma", "acuity_type": "acute", "status": "resolved",
                                                "diagnosed_date": days_ago(100), "resolved_date": days_ago(70)})
    client.post("/allergies", headers=h, json={"substance": "Penicillin", "reaction": "Rash", "severity": "moderate"})
    client.post("/labs", headers=h, json={"test_name": "Hemoglobin", "value": 11.2, "unit": "g/dL", "taken_on": days_ago(40),
                                          "reference_low": 12, "reference_high": 15.5})
    client.post("/labs", headers=h, json={"test_name": "Hemoglobin", "value": 12.8, "unit": "g/dL", "taken_on": days_ago(5),
                                          "reference_low": 12, "reference_high": 15.5})
    doctor = client.post("/doctors", headers=h, json={"name": "Dr. Rao", "speciality": "General physician",
                                                      "clinic": "City Clinic"}).json()["id"]
    old = client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(60), "notes": "Fever"}).json()["id"]
    client.post(f"/prescriptions/{old}/medicines", headers=h, json={"name": "Dolo 650", "duration_days": 5})
    new = client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(2), "doctor_id": str(doctor),
                                                         "notes": "Blood thinner follow-up"}).json()["id"]
    client.post(f"/prescriptions/{new}/medicines", headers=h, json={"name": "Ecosprin 75", "strength": "75 mg",
                                                                    "frequency": "1-0-0", "duration_days": 30})
    return SimpleNamespace(old=old, new=new, doctor=doctor)


def timeline(client, h, **params):
    return client.get("/timeline", headers=h, params=params).json()


def search(client, h, q, **params):
    return client.get("/search", headers=h, params={"q": q, **params}).json()


# ---------------------------------------------------------------- timeline

def test_the_timeline_lists_everything_newest_first(env):
    h = login(env.client)
    ids = fill(env.client, h)
    events = timeline(env.client, h)
    assert [e["date"] for e in events] == sorted([e["date"] for e in events], reverse=True)
    assert [(e["kind"], e["title"]) for e in events] == [
        ("prescription", "Prescription from Dr. Rao"),
        ("lab", "Hemoglobin: 12.8 g/dL"),
        ("lab", "Hemoglobin: 11.2 g/dL"),
        ("prescription", "Prescription"),
        ("condition_resolved", "Asthma resolved"),
        ("condition_started", "Asthma started"),
        ("condition_started", "Hypertension started"),
    ]
    newest = events[0]
    assert newest["ref_id"] == ids.new and "Ecosprin 75" in newest["detail"] and "Blood thinner follow-up" in newest["detail"]
    assert events[2]["detail"] == "Result is low"                  # 11.2 is under the normal range
    assert events[1]["detail"] == "normal"


def test_the_timeline_can_be_narrowed(env):
    h = login(env.client)
    fill(env.client, h)
    assert [e["kind"] for e in timeline(env.client, h, kind="lab")] == ["lab", "lab"]
    assert len(timeline(env.client, h, limit=3)) == 3
    middle = timeline(env.client, h, from_date=days_ago(65), to_date=days_ago(30))
    assert [e["title"] for e in middle] == ["Hemoglobin: 11.2 g/dL", "Prescription", "Asthma resolved"] or \
           [e["title"] for e in middle] == ["Hemoglobin: 11.2 g/dL", "Prescription"]
    assert all(days_ago(65) <= e["date"] <= days_ago(30) for e in middle)
    assert env.client.get("/timeline", headers=h, params={"kind": "nonsense"}).status_code == 422
    assert env.client.get("/timeline", headers=h, params={"from_date": days_ago(1), "to_date": days_ago(9)}).status_code == 422
    assert env.client.get("/timeline", headers=h, params={"limit": 0}).status_code == 422


def test_an_empty_timeline_and_privacy(env):
    a, b = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    assert timeline(env.client, a) == []
    fill(env.client, a)
    assert timeline(env.client, b) == []                           # b sees nothing of a


# ---------------------------------------------------------------- search

def test_search_finds_medicines_by_name_or_salt_in_any_case(env):
    h = login(env.client)
    ids = fill(env.client, h)
    env.client.put("/medicines/2/salt", headers=h, json={"salt_name": "Aspirin"})
    by_name = search(env.client, h, "ECOS")
    assert [(x["kind"], x["title"], x["prescription_id"]) for x in by_name] == [("medicine", "Ecosprin 75", ids.new)]
    by_salt = search(env.client, h, "aspir")
    assert [x["title"] for x in by_salt] == ["Ecosprin 75"] and "Active salt: Aspirin" in by_salt[0]["detail"]
    assert [x["title"] for x in search(env.client, h, "dolo")] == ["Dolo 650"]


def test_search_looks_in_every_kind_of_record(env):
    h = login(env.client)
    fill(env.client, h)
    assert [(x["kind"], x["title"]) for x in search(env.client, h, "rao")] == [("doctor", "Dr. Rao")]
    assert [(x["kind"], x["title"]) for x in search(env.client, h, "city clinic")] == [("doctor", "Dr. Rao")]
    assert [(x["kind"], x["title"]) for x in search(env.client, h, "hyperten")] == [("condition", "Hypertension")]
    assert [(x["kind"], x["title"]) for x in search(env.client, h, "rash")] == [("allergy", "Penicillin")]
    assert [x["kind"] for x in search(env.client, h, "hemoglobin")] == ["lab", "lab"]
    notes = search(env.client, h, "fever")
    assert [(x["kind"], x["detail"]) for x in notes] == [("prescription", "Fever")]


def test_search_groups_by_kind_and_respects_the_limit(env):
    h = login(env.client)
    fill(env.client, h)
    env.client.post("/allergies", headers=h, json={"substance": "Cityfruit"})
    kinds = [x["kind"] for x in search(env.client, h, "it")]        # matches several kinds
    assert kinds == sorted(kinds, key=["medicine", "prescription", "doctor", "condition", "allergy", "lab"].index)
    assert len(search(env.client, h, "it", limit=2)) == 2


def test_search_treats_percent_and_underscore_as_plain_letters(env):
    h = login(env.client)
    fill(env.client, h)
    assert search(env.client, h, "%%") == []
    assert search(env.client, h, "d_l") == []                       # would match 'Dolo' if _ were a wildcard
    assert search(env.client, h, "zzzz") == []


def test_search_checks_the_query_and_is_private(env):
    a, b = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    fill(env.client, a)
    assert env.client.get("/search", headers=a, params={"q": "d"}).status_code == 422          # too short
    assert env.client.get("/search", headers=a).status_code == 422
    assert search(env.client, b, "ecosprin") == [] and search(env.client, b, "rao") == []


# ---------------------------------------------------------------- summary

def test_the_summary_tells_the_story_in_plain_words(env):
    h = login(env.client)
    fill(env.client, h)
    body = env.client.get("/summary", headers=h).json()
    sections = {s["title"]: s["lines"] for s in body["sections"]}
    assert sections["Person"] == ["Meera Sharma, 34 years, female, blood group B+", "Pregnant: no",
                                  "Kidney value (eGFR): 90 (profile)"]
    assert sections["Allergies"] == ["Penicillin: Rash (moderate)"]
    assert sections["Ongoing illnesses"] == [f"Hypertension (chronic, moderate), since {days_ago(2000)}"]
    assert sections["Past illnesses"] == [f"Asthma (acute), since {days_ago(100)}, resolved {days_ago(70)}"]
    assert sections["Medicines now"] == [f"Ecosprin 75 (Aspirin), 75 mg, 1-0-0, until {TODAY - timedelta(days=2) + timedelta(days=29)}"]
    assert sections["Prescriptions"] == ["2 saved in total", f"Latest: {days_ago(2)} from Dr. Rao", "In the last 90 days: 2"]
    assert sections["Latest test results"] == [f"Hemoglobin: 12.8 g/dL (normal) on {days_ago(5)}"]   # only the newest
    assert body["generated_on"] == str(TODAY)
    for needle in ("Summary for Meera Sharma", "ALLERGIES", "- Penicillin: Rash (moderate)", "does not replace a doctor or pharmacist"):
        assert needle in body["text"]
    assert "Dolo 650" not in " ".join(sections["Medicines now"])    # that course finished long ago, so it is not current
    assert any("Dolo 650" in line and "completed" in line for line in sections["Past medicines (stopped or completed)"])   # but it stays in the history


def test_the_summary_of_a_new_person_is_honest_about_what_is_missing(env):
    h = login(env.client)
    body = env.client.get("/summary", headers=h).json()
    sections = {s["title"]: s["lines"] for s in body["sections"]}
    assert sections["Person"] == ["No profile yet."]
    assert sections["Allergies"] == ["None recorded."] and sections["Medicines now"] == ["None."]
    assert "Past illnesses" not in sections
    assert sections["Prescriptions"] == ["0 saved in total"]
    assert body["text"].startswith("Summary for this person")


def test_the_summary_shows_when_a_value_was_told_by_the_patient_and_is_private(env):
    a, b = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    env.client.put("/profile", headers=a, json={"full_name": "Ravi Kumar", "sex": "male"})
    pid = env.client.post("/prescriptions", headers=a, data={"prescription_date": str(TODAY)}).json()["id"]
    env.client.post(f"/prescriptions/{pid}/medicines", headers=a, json={"name": "Brufen 400"})
    env.client.post("/questions/answer", headers=a, json={"key": "kidney_egfr", "value": 40})
    text = env.client.get("/summary", headers=a).json()["text"]
    assert "Kidney value (eGFR): 40 (told by the patient)" in text and "Brufen 400 (Ibuprofen)" in text
    other = env.client.get("/summary", headers=b).json()["text"]
    assert "Ravi" not in other and "Brufen" not in other


def test_all_three_need_login(env):
    assert env.client.get("/timeline").status_code == 401
    assert env.client.get("/search", params={"q": "dolo"}).status_code == 401
    assert env.client.get("/summary").status_code == 401
