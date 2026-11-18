from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import demo_data
import main
import models
import privacy
from database import Base, get_db


def make_db(with_interactions=True):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    if with_interactions:
        with Session() as db:            # a tiny table for the test: the real one comes from load_interactions.py
            db.add(models.DrugInteraction(drug_a="aspirin", drug_b="warfarin", level="Major"))
            db.commit()
    return Session


def test_every_expected_result_is_found_in_the_demo():
    Session = make_db()
    with Session() as db:
        demo_data.build_demo(db, upload_dir="no-such-folder")
        results = demo_data.verify_demo(db)
    assert len(results) == len(demo_data.EXPECTED) >= 10
    assert [text for _, text, fired in results if not fired] == []


def test_a_missing_interaction_is_reported_not_hidden():
    Session = make_db(with_interactions=False)
    with Session() as db:
        demo_data.build_demo(db, upload_dir="no-such-folder")
        results = demo_data.verify_demo(db)
    missing = [text for _, text, fired in results if not fired]
    assert missing == ["Interaction: Ecosprin 75 with Warf 5"]        # only the one that needs interaction data


def test_building_twice_does_not_make_copies_and_reset_removes_only_the_demo_patients():
    Session = make_db()
    with Session() as db:
        db.add(models.User(email="real.person@example.org", hashed_password="x"))
        db.commit()
        demo_data.build_demo(db, upload_dir="no-such-folder")
        demo_data.build_demo(db, upload_dir="no-such-folder")
        assert db.query(models.User).filter(models.User.email.in_(demo_data.demo_emails())).count() == 4
        assert db.query(models.Prescription).count() == 5               # 1 + 1 + 1 + 2, not doubled
        assert demo_data.reset_demo(db, upload_dir="no-such-folder") == 4
        assert [u.email for u in db.query(models.User).all()] == ["real.person@example.org"]
        assert db.query(models.Medicine).count() == 0


def test_the_demo_patients_are_clearly_fake_and_can_log_in():
    assert all(email.endswith("@example.com") for email in demo_data.demo_emails())     # a reserved, unreal domain
    Session = make_db()

    def override_get_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[get_db] = override_get_db
    try:
        with Session() as db:
            demo_data.build_demo(db, upload_dir="no-such-folder")
        client = TestClient(main.app)
        reply = client.post("/login", data={"username": "meera.demo@example.com", "password": demo_data.DEMO_PASSWORD})
        assert reply.status_code == 200
        headers = {"Authorization": "Bearer " + reply.json()["access_token"]}
        assert client.get("/consent", headers=headers).json()["accepted"] is True
        report = client.get("/safety/explain", headers=headers).json()
        assert {f["kind"] for f in report["findings"]} >= {"allergy", "interaction"}
    finally:
        main.app.dependency_overrides.clear()
