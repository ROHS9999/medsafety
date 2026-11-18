from datetime import timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import models
import reading_job
import reading_limit
from database import Base, get_db
from reader import PrescriptionRead, ReadMedicine

PNG = b"\x89PNG\r\n\x1a\n" + b"fake image"
REAL_SCHEDULE = reading_job.schedule_reading   # the real one, before conftest switches it off


class PretendReader:
    """Stands in for Gemini. Counts how many times it was called."""
    def __init__(self):
        self.calls, self.fail = 0, False

    def __call__(self, path):
        self.calls += 1
        if self.fail:
            raise RuntimeError("Google is down")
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
    monkeypatch.delenv("READS_PER_USER_PER_DAY", raising=False)
    monkeypatch.delenv("READS_PER_DAY_TOTAL", raising=False)
    yield SimpleNamespace(client=TestClient(main.app), Session=Session, reader=reader, monkeypatch=monkeypatch)
    main.app.dependency_overrides.clear()


def login(client, email="meera@example.com"):
    client.post("/signup", json={"email": email, "password": "password123"})
    token = client.post("/login", data={"username": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def upload(client, headers, with_file=True):
    files = {"file": ("rx.png", PNG, "image/png")} if with_file else None
    return client.post("/prescriptions", headers=headers, data={"prescription_date": "2026-10-05"}, files=files)


def settled(client, headers, reply):
    """The prescription after the background reading has finished (the upload reply is sent before that)."""
    return client.get(f"/prescriptions/{reply.json()['id']}", headers=headers).json()


def usage(client, headers):
    return client.get("/reading/usage", headers=headers).json()


# ---------------------------------------------------------------- the counting

def test_a_reading_inside_the_limit_works_and_is_counted(env):
    h = login(env.client)
    assert usage(env.client, h)["used_today"] == 0
    reply = upload(env.client, h)
    assert reply.status_code == 201 and settled(env.client, h, reply)["reading_status"] == "ready"
    assert env.reader.calls == 1
    assert usage(env.client, h)["used_today"] == 1
    assert usage(env.client, h)["remaining"] == 9           # the default is 10 a day


def test_an_upload_without_a_file_is_not_counted(env):
    h = login(env.client)
    upload(env.client, h, with_file=False)
    assert usage(env.client, h)["used_today"] == 0


def test_a_failed_reading_still_counts_and_a_second_try_counts_again(env):
    h = login(env.client)
    env.reader.fail = True
    pid = upload(env.client, h).json()["id"]
    assert env.client.get(f"/prescriptions/{pid}", headers=h).json()["reading_status"] == "failed"
    assert usage(env.client, h)["used_today"] == 1          # Google counted it, so do we
    env.reader.fail = False
    assert env.client.post(f"/prescriptions/{pid}/read", headers=h).status_code == 202
    assert usage(env.client, h)["used_today"] == 2


# ---------------------------------------------------------------- the person's limit

def test_after_the_limit_an_upload_is_kept_but_not_read(env):
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "2")
    h = login(env.client)
    assert settled(env.client, h, upload(env.client, h))["reading_status"] == "ready"
    assert settled(env.client, h, upload(env.client, h))["reading_status"] == "ready"
    third = upload(env.client, h)
    assert third.status_code == 201                                       # the upload itself still works
    body = settled(env.client, h, third)
    assert body["reading_status"] == "failed" and "Reading limit reached" in body["reading_error"]
    assert body["has_file"] is True                                       # the photo is kept
    assert env.reader.calls == 2                                          # Google was NOT called a third time
    assert usage(env.client, h) == {**usage(env.client, h), "used_today": 2, "remaining": 0}


def test_read_again_at_the_limit_is_refused_and_changes_nothing(env):
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "1")
    h = login(env.client)
    pid = upload(env.client, h).json()["id"]
    reply = env.client.post(f"/prescriptions/{pid}/read", headers=h)
    assert reply.status_code == 429 and "Reading limit reached" in reply.json()["detail"]
    assert env.client.get(f"/prescriptions/{pid}", headers=h).json()["reading_status"] == "ready"   # not set to 'reading'
    assert env.reader.calls == 1


def test_adding_medicines_by_hand_still_works_at_the_limit(env):
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "1")
    h = login(env.client)
    upload(env.client, h)
    pid = upload(env.client, h).json()["id"]                              # this one is blocked
    reply = env.client.post(f"/prescriptions/{pid}/medicines", headers=h, json={"name": "Typed by hand"})
    assert reply.status_code == 201


def test_one_persons_limit_does_not_block_another_person(env):
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "1")
    a, b = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    upload(env.client, a)
    assert settled(env.client, a, upload(env.client, a))["reading_status"] == "failed"
    assert settled(env.client, b, upload(env.client, b))["reading_status"] == "ready"
    assert usage(env.client, b)["used_today"] == 1                        # b sees only b's count


# ---------------------------------------------------------------- the app's limit

def test_the_whole_app_limit_stops_everyone(env):
    env.monkeypatch.setenv("READS_PER_DAY_TOTAL", "2")
    a, b, c = (login(env.client, f"{n}@example.com") for n in "abc")
    assert settled(env.client, a, upload(env.client, a))["reading_status"] == "ready"
    assert settled(env.client, b, upload(env.client, b))["reading_status"] == "ready"
    blocked = settled(env.client, c, upload(env.client, c))
    assert blocked["reading_status"] == "failed" and "The app has reached its reading limit" in blocked["reading_error"]
    assert usage(env.client, c)["remaining"] == 0                         # even though c has used none
    assert env.reader.calls == 2


def test_a_limit_of_zero_switches_reading_off(env):
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "0")
    h = login(env.client)
    assert settled(env.client, h, upload(env.client, h))["reading_status"] == "failed"
    assert env.reader.calls == 0


# ---------------------------------------------------------------- the day

def test_readings_from_yesterday_do_not_count(env):
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "1")
    h = login(env.client)
    uid = env.client.get("/me", headers=h).json()["id"]
    yesterday = reading_limit.start_of_day(reading_limit.utc_now()) - timedelta(seconds=1)
    with env.Session() as db:
        db.add(models.ReadingAttempt(user_id=uid, prescription_id=0, started_at=yesterday))
        db.commit()
    assert usage(env.client, h)["used_today"] == 0
    assert settled(env.client, h, upload(env.client, h))["reading_status"] == "ready"


def test_usage_says_when_the_count_starts_again(env):
    h = login(env.client)
    body = usage(env.client, h)
    now = reading_limit.utc_now()
    assert body["resets_at"] == str(reading_limit.start_of_day(now) + timedelta(days=1)).replace(" ", "T")
    assert body["limit_per_day"] == 10


# ---------------------------------------------------------------- the settings

def test_bad_settings_fall_back_to_the_default(env):
    for bad in ("abc", "-3", ""):
        env.monkeypatch.setenv("READS_PER_USER_PER_DAY", bad)
        assert reading_limit.per_user_limit() == 10
    env.monkeypatch.setenv("READS_PER_USER_PER_DAY", "4")
    assert reading_limit.per_user_limit() == 4


def test_usage_needs_login(env):
    assert env.client.get("/reading/usage").status_code == 401
