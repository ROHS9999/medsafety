from datetime import date, timedelta
import pytest
import models
import reading_job
from test_reading import client, login_as
from manual_medicines import upgrade_medicine_columns


def create(client, headers, **body):
    return client.post("/medicines/manual", headers=headers, json={"name": "Test medicine", **body})


def test_manual_crud_confirmation_and_no_ai(client, monkeypatch):
    monkeypatch.setattr(reading_job, "read_with_ai", lambda _: pytest.fail("Manual entry must not call AI"))
    h = login_as(client, "manual@example.com")
    response = create(client, h, instructions="With food if prescribed")
    assert response.status_code == 201
    m = response.json()
    assert m["manual_entry"] and not m["confirmed"]
    assert m["start_date"] is None and m["end_date"] is None and m["dose"] is None
    assert not client.get("/medicines/current", headers=h).json()
    assert client.get("/medicines", headers=h).json()[0]["instructions"] == "With food if prescribed"
    updated = client.put(f"/medicines/{m['id']}?confirm=true", headers=h,
                         json={"name": "Edited medicine", "instructions": "Label instructions", "dose": "As entered"})
    assert updated.status_code == 200
    saved = client.get("/medicines", headers=h).json()[0]
    assert saved["confirmed"] and saved["name"] == "Edited medicine"
    assert saved["dose"] == "As entered" and saved["start_date"] is None
    assert client.get("/medicines/current", headers=h).json()[0]["id"] == m["id"]
    assert client.get("/safety/check", headers=h).json()["not_checked"][0]["medicine_id"] == m["id"]
    assert client.get("/prescriptions", headers=h).json() == []
    assert client.delete(f"/medicines/{m['id']}", headers=h).status_code == 204
    assert client.get("/medicines", headers=h).json() == []
    with reading_job.SessionLocal() as db:
        assert not db.get(models.Prescription, m["prescription_id"])


def test_manual_participates_in_existing_interaction_engine(client):
    h = login_as(client, "safety@example.com")
    with reading_job.SessionLocal() as db:
        db.add(models.DrugInteraction(drug_a="aluminum hydroxide", drug_b="dolutegravir", level="Major"))
        db.commit()
    for name in ["aluminum hydroxide", "dolutegravir"]:
        assert create(client, h, name=name, salt_name=name, confirmed=True).status_code == 201
    report = client.get("/safety/check", headers=h).json()
    assert len(report["checked"]) == 2
    assert report["interactions"][0]["severity"] == "Major"


def test_manual_dates_and_draft_persistence(client):
    h = login_as(client, "dates@example.com")
    today = date.today().isoformat()
    m = create(client, h, start_date=today, duration_days=3).json()
    assert m["end_date"] == (date.today() + timedelta(days=2)).isoformat()
    assert not m["confirmed"]
    assert len(client.get("/medicines", headers=h).json()) == 1
    assert create(client, h, start_date=today, end_date="2020-01-01").status_code == 422
    assert create(client, h, duration_days=0).status_code == 422
    assert create(client, h, name=" ").status_code == 422
    assert create(client, h, name="(unreadable)").status_code == 422


def test_owner_isolation(client):
    h = login_as(client, "owner@example.com")
    other = login_as(client, "other@example.com")
    m = create(client, h).json()
    assert client.get("/medicines", headers=other).json() == []
    assert client.put(f"/medicines/{m['id']}", headers=other, json={"name": "hack"}).status_code == 404
    assert client.delete(f"/medicines/{m['id']}", headers=other).status_code == 404
    assert client.post(f"/medicines/{m['id']}/confirm", headers=other).status_code == 404
    assert client.get("/medicines").status_code == 401
    assert create(client, {}).status_code == 401


def test_original_extraction_and_legacy_edit_preserved(client):
    from test_reading import upload
    h = login_as(client, "original@example.com")
    pid = upload(client, h).json()["id"]
    m = client.get(f"/prescriptions/{pid}/medicines", headers=h).json()[0]
    assert not m["manual_entry"]
    edited = client.put(f"/medicines/{m['id']}?confirm=true", headers=h,
                        json={"name": m["name"], "salt_name": "user verified ingredient", "instructions": "Personal note"})
    assert edited.status_code == 200
    assert edited.json()["written_text"] == m["written_text"]
    assert edited.json()["duration_text"] == m["duration_text"]
    legacy = client.put(f"/medicines/{m['id']}", headers=h, json={"name": m["name"]})
    assert legacy.status_code == 200 and legacy.json()["instructions"] == "Personal note"
    assert legacy.json()["salt_name"] == "user verified ingredient"
    assert len(client.get("/prescriptions", headers=h).json()) == 1


def test_startup_migration_preserves_existing_records(tmp_path):
    from sqlalchemy import create_engine, text
    engine = create_engine("sqlite:///" + str(tmp_path / "old.db"))
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE medicines (id INTEGER PRIMARY KEY, name VARCHAR, written_text VARCHAR)"))
        conn.execute(text("INSERT INTO medicines VALUES (1, 'existing', 'original line')"))
    upgrade_medicine_columns(engine)
    upgrade_medicine_columns(engine)
    with engine.connect() as conn:
        row = conn.execute(text("SELECT name, written_text, manual_entry, instructions FROM medicines")).one()
        assert tuple(row) == ("existing", "original line", 0, None)


def test_confirm_manual_without_dates_keeps_unknowns(client):
    h = login_as(client, "confirm@example.com")
    m = create(client, h, duration_days=7).json()
    response = client.post(f"/medicines/{m['id']}/confirm", headers=h)
    assert response.status_code == 200
    assert response.json()["confirmed"]
    assert response.json()["start_date"] is None and response.json()["end_date"] is None


def test_expired_manual_still_readable_and_account_deletion(client):
    h = login_as(client, "delete@example.com")
    m = create(client, h, end_date="2020-01-01", confirmed=True).json()
    assert client.get("/medicines/current", headers=h).json() == []
    assert client.get("/medicines", headers=h).json()[0]["id"] == m["id"]
    result = client.request("POST", "/me/delete", headers=h, json={"password": "password123"})
    assert result.status_code == 200, result.text
