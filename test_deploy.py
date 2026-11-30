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

import os

import database
import models
import photos
import production
import reading_job

JPG = b"\xff\xd8\xff\xe0" + b"fake photo"
GOOD = {"APP_ENV": "production", "DATABASE_URL": "postgresql://user:pw@host/db", "CORS_ORIGINS": "https://medsafety.example.com",
        "PHOTO_STORAGE": "db", "CLIENT_IP_HEADER": "cf-connecting-ip", "GEMINI_API_KEY": "k", "GEMINI_MODEL": "m"}


def upload(client, h, data=JPG, name="rx.jpg"):
    return client.post("/prescriptions", headers=h, data={"prescription_date": days_ago(1)},
                       files={"file": (name, data, "image/jpeg")})


# ---------------------------------------------------------------- the database address

def test_the_database_address_is_made_ready_for_our_driver():
    assert database.database_url("") == "sqlite:///./medsafety.db"
    assert database.database_url("postgres://u:p@h/db?sslmode=require") == "postgresql+psycopg://u:p@h/db?sslmode=require"
    assert database.database_url("postgresql://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert database.database_url("postgresql+psycopg://u:p@h/db") == "postgresql+psycopg://u:p@h/db"
    assert database.database_url("sqlite:///other.db") == "sqlite:///other.db"


def test_the_database_check_answers(env):
    assert env.client.get("/health").status_code == 200
    assert env.client.get("/health/db").json() == {"status": "ok", "database": "sqlite"}


# ---------------------------------------------------------------- start-up checks

def test_good_settings_have_no_problems():
    assert production.check(GOOD) == ([], [])


def test_every_unsafe_setting_is_a_problem_that_stops_the_start():
    cases = [({"DATABASE_URL": ""}, "DATABASE_URL"), ({"DATABASE_URL": "sqlite:///medsafety.db"}, "SQLite"),
             ({"CORS_ORIGINS": ""}, "CORS_ORIGINS is not set"), ({"CORS_ORIGINS": "*"}, "not *"),
             ({"CORS_ORIGINS": "http://localhost:3000,http://127.0.0.1:5173"}, "localhost"),
             ({"CONSENT_REQUIRED": "0"}, "CONSENT_REQUIRED")]
    for change, words in cases:
        problems, _ = production.check({**GOOD, **change})
        assert len(problems) == 1 and words in problems[0], change
        with pytest.raises(RuntimeError, match="will not start"):
            production.enforce({**GOOD, **change})


def test_risky_but_not_fatal_settings_only_warn(capsys):
    env = {**GOOD, "PHOTO_STORAGE": "disk", "CLIENT_IP_HEADER": "", "GEMINI_API_KEY": "", "GEMINI_MODEL": ""}
    problems, warnings = production.check(env)
    assert problems == [] and len(warnings) == 4
    production.enforce(env)                                          # starts, but says why it is worried
    assert capsys.readouterr().out.count("[production] warning:") == 4


def test_nothing_is_checked_on_your_own_computer():
    production.enforce({})                                           # APP_ENV not set
    production.enforce({"APP_ENV": "development", "DATABASE_URL": ""})


# ---------------------------------------------------------------- where photos live

def test_a_photo_can_live_on_disk(tmp_path, monkeypatch, env):
    monkeypatch.setenv("PHOTO_STORAGE", "disk")
    with env.Session() as db:
        path = photos.save(db, 1, JPG, ".jpg", str(tmp_path))
        assert path.startswith(str(tmp_path)) and os.path.exists(path) and not photos.is_db_key(path)
        assert photos.read(db, path) == JPG
        with photos.local_copy(db, path) as shown:
            assert shown == path
        photos.remove(db, path)
        assert not os.path.exists(path) and photos.read(db, path) is None


def test_a_photo_can_live_in_the_database(tmp_path, monkeypatch, env):
    monkeypatch.setenv("PHOTO_STORAGE", "db")
    with env.Session() as db:
        key = photos.save(db, 1, JPG, ".png", str(tmp_path))
        db.commit()
        assert key.startswith("db:") and key.endswith(".png") and photos.is_db_key(key)
        assert photos.media_type(key) == "image/png" and photos.read(db, key) == JPG
        assert list(tmp_path.iterdir()) == []                        # nothing was written to the disk
        photos.remove(db, key)
        db.commit()
        assert photos.read(db, key) is None and db.query(models.StoredFile).count() == 0


def test_the_reader_gets_a_temporary_copy_that_is_always_deleted(tmp_path, monkeypatch, env):
    monkeypatch.setenv("PHOTO_STORAGE", "db")
    with env.Session() as db:
        key = photos.save(db, 1, JPG, ".jpg", str(tmp_path))
        db.commit()
        with photos.local_copy(db, key) as shown:
            assert shown.endswith(".jpg") and open(shown, "rb").read() == JPG
        assert not os.path.exists(shown)
        with pytest.raises(ZeroDivisionError):
            with photos.local_copy(db, key) as again:
                1 / 0                                                  # the reading failed
        assert not os.path.exists(again)
        with pytest.raises(FileNotFoundError):
            with photos.local_copy(db, "db:missing.jpg"):
                pass


def test_a_typo_in_the_storage_setting_is_not_silently_ignored(monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE", "database")
    with pytest.raises(RuntimeError, match="PHOTO_STORAGE"):
        photos.storage_mode()


# ---------------------------------------------------------------- the whole journey with photos in the database

def test_upload_show_read_and_delete_with_photos_in_the_database(env, tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE", "db")
    h = login(env.client)
    made = upload(env.client, h)
    assert made.status_code == 201
    pid = made.json()["id"]
    shown = env.client.get(f"/prescriptions/{pid}/file", headers=h)
    assert shown.status_code == 200 and shown.content == JPG
    assert shown.headers["content-type"] == "image/jpeg" and shown.headers["x-content-type-options"] == "nosniff"
    assert list(tmp_path.iterdir()) == []                            # no file on the disk
    seen = {}

    def pretend_reader(path):
        seen["bytes"], seen["path"] = open(path, "rb").read(), path
        raise RuntimeError("stop here, only the path matters")

    monkeypatch.setattr(reading_job, "SessionLocal", env.Session)
    monkeypatch.setattr(reading_job, "read_with_ai", pretend_reader)
    reading_job.read_in_background(pid)
    assert seen["bytes"] == JPG and not os.path.exists(seen["path"])
    assert env.client.delete(f"/prescriptions/{pid}", headers=h).status_code == 204
    with env.Session() as db:
        assert db.query(models.StoredFile).count() == 0
    assert env.client.get(f"/prescriptions/{pid}/file", headers=h).status_code == 404


def test_one_person_never_gets_another_persons_photo(env, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE", "db")
    first, second = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    pid = upload(env.client, first).json()["id"]
    assert env.client.get(f"/prescriptions/{pid}/file", headers=second).status_code == 404
    assert env.client.get(f"/prescriptions/{pid}/file").status_code == 401


def test_deleting_the_account_removes_database_photos_too(env, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE", "db")
    h = login(env.client)
    upload(env.client, h)
    result = env.client.post("/me/delete", headers=h, json={"password": "password123"})
    assert result.json()["removed"]["stored_files"] == 1
    with env.Session() as db:
        assert db.query(models.StoredFile).count() == 0


# ---------------------------------------------------------------- the real address behind a proxy

def sign_up(client, n, ip=None):
    headers = {"cf-connecting-ip": ip} if ip else {}
    return client.post("/signup", json={"email": f"p{n}@example.com", "password": "password123"}, headers=headers).status_code


def test_without_the_setting_a_visitor_cannot_choose_his_own_address(env):
    codes = [sign_up(env.client, n, ip=f"203.0.113.{n}") for n in range(12)]      # a header he writes himself is ignored
    assert codes[:10] == [201] * 10 and codes[10:] == [429, 429]


def test_behind_the_host_each_real_address_has_its_own_limit(env, monkeypatch):
    monkeypatch.setenv("CLIENT_IP_HEADER", "cf-connecting-ip")
    assert [sign_up(env.client, n, ip="203.0.113.7") for n in range(11)] == [201] * 10 + [429]
    assert sign_up(env.client, 50, ip="203.0.113.8") == 201                       # another person is not blocked


def test_a_wrong_value_in_that_header_is_ignored(env, monkeypatch):
    monkeypatch.setenv("CLIENT_IP_HEADER", "cf-connecting-ip")
    assert [sign_up(env.client, n, ip="not-an-ip") for n in range(11)] == [201] * 10 + [429]
