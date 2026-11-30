"""Step 3 fixes: read again with a photo kept in the database, no double reading, stuck readings, empty readings."""
from datetime import timedelta

import models
import reading_job
from reader import PrescriptionRead
from reading_limit import utc_now
from test_reading import client, login_as, upload  # noqa: F401  (client is a fixture)


def set_status(pid, status):
    db = reading_job.SessionLocal()
    try:
        db.get(models.Prescription, pid).reading_status = status
        db.commit()
    finally:
        db.close()


def age_attempts(pid, minutes):
    db = reading_job.SessionLocal()
    try:
        for row in db.query(models.ReadingAttempt).filter(models.ReadingAttempt.prescription_id == pid):
            row.started_at = utc_now() - timedelta(minutes=minutes)
        db.commit()
    finally:
        db.close()


def test_read_again_works_when_the_photo_is_kept_in_the_database(client, monkeypatch):
    monkeypatch.setenv("PHOTO_STORAGE", "db")
    h = login_as(client, "meera@example.com")
    pid = upload(client, h).json()["id"]
    assert client.post(f"/prescriptions/{pid}/read", headers=h).status_code == 202
    assert client.get(f"/prescriptions/{pid}", headers=h).json()["reading_status"] == "ready"


def test_a_second_read_while_reading_is_refused_and_uses_no_quota(client):
    h = login_as(client, "meera@example.com")
    pid = upload(client, h).json()["id"]
    set_status(pid, "reading")
    before = client.get("/reading/usage", headers=h).json()["used_today"]
    assert client.post(f"/prescriptions/{pid}/read", headers=h).status_code == 409
    assert client.get("/reading/usage", headers=h).json()["used_today"] == before


def test_a_reading_stuck_for_too_long_becomes_failed_and_can_be_read_again(client):
    h = login_as(client, "meera@example.com")
    pid = upload(client, h).json()["id"]
    set_status(pid, "reading")
    age_attempts(pid, 5)                                         # recent: still reading
    assert client.get(f"/prescriptions/{pid}", headers=h).json()["reading_status"] == "reading"
    age_attempts(pid, 60)                                        # old: gave up
    body = client.get(f"/prescriptions/{pid}", headers=h).json()
    assert body["reading_status"] == "failed" and "too long" in body["reading_error"]
    assert client.post(f"/prescriptions/{pid}/read", headers=h).status_code == 202
    assert client.get(f"/prescriptions/{pid}", headers=h).json()["reading_status"] == "ready"


def test_the_list_also_clears_a_stuck_reading(client):
    h = login_as(client, "meera@example.com")
    pid = upload(client, h).json()["id"]
    set_status(pid, "reading")
    age_attempts(pid, 60)
    assert client.get("/prescriptions", headers=h).json()[0]["reading_status"] == "failed"


def test_an_empty_reading_leaves_a_note_for_the_person(client, monkeypatch):
    empty = PrescriptionRead(prescription_date=None, doctor_name=None, medicine_lines_on_page=None, medicines=[])
    monkeypatch.setattr(reading_job, "read_with_ai", lambda path: empty)
    h = login_as(client, "meera@example.com")
    pid = upload(client, h).json()["id"]
    body = client.get(f"/prescriptions/{pid}", headers=h).json()
    assert body["reading_status"] == "ready" and "No medicines were found" in body["reading_note"]
    assert client.get(f"/prescriptions/{pid}/medicines", headers=h).json() == []
