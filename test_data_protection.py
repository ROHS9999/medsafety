import logging
import os
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.genai import errors
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import explainer
import logsafe
import main
import models
import privacy
import rate_limit
import reading_job
import security
from database import Base, get_db
from rate_limit import RateLimiter
from reader import PrescriptionRead, ReadMedicine

PNG = b"\x89PNG\r\n\x1a\n" + b"fake image"
REAL_SCHEDULE = reading_job.schedule_reading   # the real one, before conftest switches it off


class PretendReader:
    def __init__(self):
        self.calls = 0
        self.error = None

    def __call__(self, path):
        self.calls += 1
        if self.error:
            raise self.error
        return PrescriptionRead(
            medicine_lines_on_page=None, prescription_date="05/10/2026", doctor_name=None,
            medicines=[ReadMedicine(written_text="1. Tab Crocin", name="Tab Crocin", strength=None, dose=None,
                                    frequency=None, duration=None, unclear=False)])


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

    reader = PretendReader()
    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(main, "UPLOAD_DIR", str(tmp_path))
    monkeypatch.setattr(reading_job, "SessionLocal", Session)
    monkeypatch.setattr(reading_job, "schedule_reading", REAL_SCHEDULE)
    monkeypatch.setattr(reading_job, "read_with_ai", reader)
    yield SimpleNamespace(client=TestClient(main.app), Session=Session, reader=reader, monkeypatch=monkeypatch, tmp=tmp_path)
    main.app.dependency_overrides.clear()


def login(client, email="meera@example.com"):
    client.post("/signup", json={"email": email, "password": "password123"})
    token = client.post("/login", data={"username": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload(client, headers, with_file=True):
    files = {"file": ("rx.png", PNG, "image/png")} if with_file else None
    return client.post("/prescriptions", headers=headers, data={"prescription_date": "2026-10-05"}, files=files)


# ---------------------------------------------------------------- the secret key

def test_a_long_secret_key_is_used(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    assert security.load_secret_key() == "k" * 40


def test_a_short_key_is_replaced_by_a_random_one_in_development(monkeypatch, capsys):
    monkeypatch.setenv("SECRET_KEY", "short")
    monkeypatch.delenv("APP_ENV", raising=False)
    first, second = security.load_secret_key(), security.load_secret_key()
    assert len(first) >= 32 and first != second and first != "short"
    assert "SECRET_KEY" in capsys.readouterr().out                       # and it tells the developer


def test_production_refuses_a_missing_or_short_key(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "short")
    with pytest.raises(RuntimeError):
        security.load_secret_key()
    monkeypatch.delenv("SECRET_KEY")
    with pytest.raises(RuntimeError):
        security.load_secret_key()


# ---------------------------------------------------------------- rate limits

def test_the_limiter_blocks_and_then_forgives():
    now = [1000.0]
    limiter = RateLimiter(2, 60, clock=lambda: now[0])
    assert limiter.wait_seconds("a") == 0
    limiter.hit("a")
    limiter.hit("a")
    assert limiter.wait_seconds("a") == 60
    assert limiter.wait_seconds("b") == 0                                # another key is not affected
    now[0] += 59
    assert limiter.wait_seconds("a") == 1
    now[0] += 1
    assert limiter.wait_seconds("a") == 0
    limiter.hit("a")
    limiter.hit("a")
    limiter.reset("a")
    assert limiter.wait_seconds("a") == 0


def test_five_wrong_passwords_block_login_even_for_the_right_password(env):
    env.client.post("/signup", json={"email": "meera@example.com", "password": "password123"})
    wrong = {"username": "meera@example.com", "password": "nope-nope"}
    for _ in range(5):
        assert env.client.post("/login", data=wrong).status_code == 401
    right = env.client.post("/login", data={"username": "meera@example.com", "password": "password123"})
    assert right.status_code == 429 and int(right.headers["Retry-After"]) > 0
    other = login(env.client, "ravi@example.com")                        # someone else is not locked out
    assert env.client.get("/me", headers=other).status_code == 200


def test_a_good_login_clears_the_count(env):
    env.client.post("/signup", json={"email": "meera@example.com", "password": "password123"})
    wrong = {"username": "meera@example.com", "password": "nope-nope"}
    for _ in range(4):
        env.client.post("/login", data=wrong)
    assert env.client.post("/login", data={"username": "meera@example.com", "password": "password123"}).status_code == 200
    for _ in range(4):
        assert env.client.post("/login", data=wrong).status_code == 401  # still 401, not 429


def test_signups_are_limited_per_address(env):
    for number in range(10):
        reply = env.client.post("/signup", json={"email": f"user{number}@example.com", "password": "password123"})
        assert reply.status_code == 201
    assert env.client.post("/signup", json={"email": "one-more@example.com", "password": "password123"}).status_code == 429


# ---------------------------------------------------------------- consent

def test_the_consent_text_and_status(env):
    h = login(env.client)
    body = env.client.get("/consent", headers=h).json()
    assert body["version"] == privacy.CONSENT_VERSION and body["accepted"] is False and body["accepted_at"] is None
    assert "Google" in body["text"] and "doctor or pharmacist" in body["text"]
    assert env.client.get("/consent").status_code == 401


def test_a_photo_is_not_accepted_without_consent(env):
    env.monkeypatch.setenv("CONSENT_REQUIRED", "1")
    h = login(env.client)
    reply = upload(env.client, h)
    assert reply.status_code == 403 and "consent" in reply.json()["detail"].lower()
    assert env.client.get("/prescriptions", headers=h).json() == []      # nothing was saved
    assert env.reader.calls == 0                                         # nothing went to Google
    assert upload(env.client, h, with_file=False).status_code == 201      # typing medicines by hand needs no consent


def test_after_consent_reading_works_and_withdrawing_stops_it(env):
    env.monkeypatch.setenv("CONSENT_REQUIRED", "1")
    h = login(env.client)
    version = privacy.CONSENT_VERSION
    assert env.client.post("/consent", headers=h, json={"accept": True, "version": version}).json()["accepted"] is True
    env.client.post("/consent", headers=h, json={"accept": True, "version": version})        # again: no second record
    with env.Session() as db:
        assert db.query(models.Consent).count() == 1
    pid = upload(env.client, h).json()["id"]
    assert env.client.get(f"/prescriptions/{pid}", headers=h).json()["reading_status"] == "ready"
    assert env.client.delete("/consent", headers=h).status_code == 204
    assert env.client.get("/consent", headers=h).json()["accepted"] is False
    assert upload(env.client, h).status_code == 403
    assert env.client.post(f"/prescriptions/{pid}/read", headers=h).status_code == 403


def test_a_wrong_version_or_a_refusal_is_not_recorded(env):
    h = login(env.client)
    assert env.client.post("/consent", headers=h, json={"accept": True, "version": "old"}).status_code == 409
    assert env.client.post("/consent", headers=h, json={"accept": False, "version": privacy.CONSENT_VERSION}).status_code == 400
    assert env.client.get("/consent", headers=h).json()["accepted"] is False


def test_ai_explanations_need_consent_but_the_report_still_works(env):
    env.monkeypatch.setenv("CONSENT_REQUIRED", "1")

    class FakeGoogle:
        def __init__(self):
            self.calls = 0
            self.models = self

        def generate_content(self, **kwargs):
            self.calls += 1
            raise RuntimeError("no answer")

    google = FakeGoogle()
    env.monkeypatch.setattr(explainer, "make_client", lambda: google)
    h = login(env.client)
    with env.Session() as db:
        db.add(models.DrugInteraction(drug_a="drugx", drug_b="drugy", level="Major"))
        db.commit()
    pid = upload(env.client, h, with_file=False).json()["id"]
    for name, salt in (("Xa", "DrugX"), ("Yb", "DrugY")):
        medicine = env.client.post(f"/prescriptions/{pid}/medicines", headers=h, json={"name": name}).json()
        env.client.put(f"/medicines/{medicine['id']}/salt", headers=h, json={"salt_name": salt})

    without = env.client.get("/safety/explain", headers=h).json()
    assert google.calls == 0                                              # nothing was sent to Google
    assert "consent" in without["ai_status"].lower()
    assert [f["kind"] for f in without["findings"]] == ["interaction"]    # the safety result is still there
    assert without["findings"][0]["explained_by_ai"] is False

    env.client.post("/consent", headers=h, json={"accept": True, "version": privacy.CONSENT_VERSION})
    env.client.get("/safety/explain", headers=h)
    assert google.calls == 1


# ---------------------------------------------------------------- delete my data

def fill_account(env, email):
    """A person with a row in every table and a photo on disk."""
    h = login(env.client, email)
    c = env.client
    c.put("/profile", headers=h, json={"full_name": "Meera Sharma", "sex": "female", "age": 30})
    c.post("/conditions", headers=h, json={"name": "Asthma", "acuity_type": "chronic"})
    c.post("/allergies", headers=h, json={"substance": "Penicillin"})
    c.post("/labs", headers=h, json={"test_name": "Hemoglobin", "value": 12, "taken_on": str(date.today())})
    c.post("/doctors", headers=h, json={"name": "Dr. Rao"})
    c.post("/emergency-contacts", headers=h, json={"name": "Ravi Sharma", "phone": "9876543210"})
    c.post("/vaccinations", headers=h, json={"vaccine_code": "bcg", "given_on": str(date.today())})
    pid = upload(c, h).json()["id"]                                       # also makes medicines and a reading record
    user_id = c.get("/me", headers=h).json()["id"]
    with env.Session() as db:
        db.add(models.PatientAnswer(user_id=user_id, question_key="pregnancy", answer_text="false",
                                    source="told by the patient", answered_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.add(models.StoredFile(user_id=user_id, key=f"db:test-{user_id}.jpg", data=b"x", size=1))
        db.add(models.Consent(user_id=user_id, version=privacy.CONSENT_VERSION, accepted_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        # Part 5: one row in each reminder table, so account deletion is proven to cover them
        db.add(models.DoseLog(user_id=user_id, medicine_id=1000 + user_id, scheduled_date=date.today(), slot="08:00", taken_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.add(models.MedicineTime(user_id=user_id, medicine_id=1000 + user_id, times="08:00,20:00"))
        db.add(models.DoseTracking(user_id=user_id, medicine_id=1000 + user_id, tracked_from=date.today()))
        db.commit()
    return h, user_id, pid


def row_counts(env, user_id):
    with env.Session() as db:
        counts = {label: db.query(model).filter(model.user_id == user_id).count() for label, model in privacy.DELETE_ORDER}
        counts["users"] = db.query(models.User).filter(models.User.id == user_id).count()
    return counts


def photo_path(env, user_id):
    with env.Session() as db:
        return db.query(models.Prescription).filter(models.Prescription.user_id == user_id).first().file_path


def test_delete_my_data_removes_everything_and_only_mine(env):
    mine, my_id, _ = fill_account(env, "meera@example.com")
    other, other_id, _ = fill_account(env, "ravi@example.com")
    before = row_counts(env, my_id)
    assert all(count >= 1 for count in before.values())                  # a row in every table, so the test is real
    my_photo, other_photo = photo_path(env, my_id), photo_path(env, other_id)
    assert os.path.exists(my_photo)

    reply = env.client.post("/me/delete", headers=mine, json={"password": "password123"})
    assert reply.status_code == 200 and reply.json()["deleted"] is True
    assert reply.json()["removed"]["prescriptions"] == 1 and reply.json()["removed"]["medicines"] == 1

    assert all(count == 0 for count in row_counts(env, my_id).values())
    assert not os.path.exists(my_photo) and not os.path.exists(os.path.dirname(my_photo))
    assert env.client.get("/me", headers=mine).status_code == 401         # the old token no longer works
    assert env.client.post("/login", data={"username": "meera@example.com", "password": "password123"}).status_code == 401

    assert row_counts(env, other_id) == before                           # the other person lost nothing
    assert os.path.exists(other_photo)
    assert env.client.get("/me", headers=other).status_code == 200


def test_a_wrong_password_deletes_nothing_and_is_rate_limited(env):
    h, user_id, _ = fill_account(env, "meera@example.com")
    before = row_counts(env, user_id)
    for _ in range(5):
        assert env.client.post("/me/delete", headers=h, json={"password": "wrong-one"}).status_code == 401
    assert env.client.post("/me/delete", headers=h, json={"password": "password123"}).status_code == 429
    assert row_counts(env, user_id) == before


def test_delete_my_data_needs_login_and_a_password(env):
    assert env.client.post("/me/delete", json={"password": "x"}).status_code == 401
    h = login(env.client)
    assert env.client.post("/me/delete", headers=h, json={}).status_code == 422


# ---------------------------------------------------------------- the log

def test_a_failed_reading_does_not_put_its_error_text_in_the_log(env, capsys):
    env.reader.error = RuntimeError("patient Meera Sharma phone 9876543210 file C:\\secret\\rx.png")
    h = login(env.client)
    upload(env.client, h)
    printed = capsys.readouterr().out
    assert "[reading]" in printed and "RuntimeError" in printed
    assert "Meera" not in printed and "9876543210" not in printed and "secret" not in printed


def test_describe_error_gives_only_the_kind():
    google_error = errors.ServerError(503, {"error": {"code": 503, "message": "overloaded C:\\secret\\key", "status": "UNAVAILABLE"}})
    assert logsafe.describe_error(google_error) == "ServerError 503"
    assert logsafe.describe_error(ValueError("my name is Meera")) == "ValueError"


def test_the_access_log_hides_search_words():
    def record(path):
        return logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                                 ("127.0.0.1:5000", "GET", path, "1.1", 200), None)

    searched = record("/doctors?q=Rao%20Clinic")
    assert logsafe.HideQueryText().filter(searched) is True
    assert "/doctors?..." in searched.getMessage() and "Rao" not in searched.getMessage()
    plain = record("/doctors")
    logsafe.HideQueryText().filter(plain)
    assert "/doctors HTTP" in plain.getMessage()


def test_install_adds_the_log_filter_only_once():
    logsafe.install()
    logsafe.install()
    access_log = logging.getLogger("uvicorn.access")
    assert len([f for f in access_log.filters if isinstance(f, logsafe.HideQueryText)]) == 1
