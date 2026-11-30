import csv
from pathlib import Path

import reading_job
from reader import PrescriptionRead
from test_reading import client, login_as, med


def test_sample_upload_edit_and_finalise(client, monkeypatch):
    sample = Path("samples/mock_prescription_1.png")
    with Path("samples/answers.csv").open(encoding="utf-8-sig") as source:
        rows = [row for row in csv.DictReader(source) if row["file"] == sample.name]
    calls = []

    def sample_response(path):
        assert Path(path).read_bytes() == sample.read_bytes()
        calls.append(path)
        medicines = []
        for row in rows:
            line = " ".join(row[k] for k in ("name", "strength", "frequency", "duration"))
            medicines.append(med(line, row["name"], row["strength"], None, row["frequency"], row["duration"]))
        return PrescriptionRead(medicine_lines_on_page=len(rows), prescription_date=rows[0]["date"],
                                doctor_name=None, medicines=medicines)

    monkeypatch.setattr(reading_job, "read_with_ai", sample_response)
    headers = login_as(client, "sample@example.com")
    response = client.post("/prescriptions", headers=headers, data={"prescription_date": "2026-10-05"},
                           files={"file": (sample.name, sample.read_bytes(), "image/png")})
    assert response.status_code == 201
    route = f"/prescriptions/{response.json()['id']}"
    medicines = client.get(route + "/medicines", headers=headers).json()
    assert len(medicines) == len(rows) == 5
    first = medicines[0]
    assert first["dose"] is None and not first["confirmed"]
    edit = {"name": first["name"], "strength": first["strength"], "frequency": "reviewed"}
    assert client.put(f"/medicines/{first['id']}?confirm=true", headers=headers, json=edit).status_code == 200
    assert client.post(route + "/confirm", headers=headers, json={"nothing_is_missing": True}).status_code == 200
    saved = client.get(route + "/medicines", headers=headers).json()[0]
    assert saved["confirmed"] and saved["frequency"] == "reviewed"
    assert saved["written_text"] == first["written_text"]
    assert client.get(route, headers=headers).json()["list_confirmed"]
    assert len(calls) == 1


def test_expired_worker_cannot_replace_a_retry(client, monkeypatch):
    import models
    from test_reading import upload

    headers = login_as(client, "retry@example.com")
    pid = upload(client, headers).json()["id"]
    with reading_job.SessionLocal() as db:
        previous = reading_job.latest_attempt(db, pid)
    assert client.post(f"/prescriptions/{pid}/read", headers=headers).status_code == 202
    with reading_job.SessionLocal() as db:
        current = reading_job.latest_attempt(db, pid)
        assert previous != current
        db.get(models.Prescription, pid).reading_status = "reading"
        db.commit()
        assert not reading_job.claim_result(db, pid, previous)
        assert reading_job.claim_result(db, pid, current)


def test_retry_keeps_one_copy_of_confirmed_line(client):
    from test_reading import upload

    headers = login_as(client, "confirmed@example.com")
    pid = upload(client, headers).json()["id"]
    route = f"/prescriptions/{pid}"
    first = client.get(route + "/medicines", headers=headers).json()[0]
    assert client.post(f"/medicines/{first['id']}/confirm", headers=headers).status_code == 200
    assert client.post(route + "/read", headers=headers).status_code == 202
    rows = client.get(route + "/medicines", headers=headers).json()
    assert [m["id"] for m in rows if m["written_text"] == first["written_text"]] == [first["id"]]
