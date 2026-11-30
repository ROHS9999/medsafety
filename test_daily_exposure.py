"""Synthetic patients and dose arithmetic; not a clinical validation."""
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import main
import models
from daily_exposure import DailyExposureReport, THRESHOLD_MESSAGE, build_daily_exposure
from database import Base, get_db
from security import create_token

TODAY = date.today()


@pytest.fixture()
def env():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    with Session() as db:
        db.add_all([models.User(id=i, email=f"synthetic{i}@example.com", hashed_password="unused-in-token-tests") for i in (1, 2)])
        db.commit()
    def override():
        with Session() as db:
            yield db
    main.app.dependency_overrides[get_db] = override
    try:
        with TestClient(main.app) as client:
            yield SimpleNamespace(Session=Session, client=client,
                                  headers={"Authorization": "Bearer " + create_token(1)})
    finally:
        main.app.dependency_overrides.clear()
        engine.dispose()


def add(env, **overrides):
    fields = dict(name="Synthetic Brand", salt_name="DrugX", salt_source="patient", strength="250 mg/tablet",
                  dose="1 tablet", frequency="BD", confirmed=True, start_date=TODAY, duration_days=5,
                  end_date=TODAY + timedelta(days=4))
    fields.update(overrides)
    uid = fields.pop("user_id", 1)
    with env.Session() as db:
        rx = models.Prescription(user_id=uid, prescription_date=TODAY)
        db.add(rx)
        db.flush()
        m = models.Medicine(user_id=uid, prescription_id=rx.id, **fields)
        db.add(m)
        db.commit()
        return m.id, rx.id


def report(env, day=TODAY):
    response = env.client.get("/safety/daily-exposure", headers=env.headers, params={"on_date": str(day)})
    assert response.status_code == 200, response.text
    return DailyExposureReport.model_validate(response.json())


def test_two_prescriptions_combine_to_1000mg_without_diagnosing_overdose(env):
    a, rx_a = add(env, name="Synthetic Brand A")
    b, rx_b = add(env, name="Synthetic Brand B", strength="500 mg/tablet", frequency="OD")
    r = report(env)
    x = r.ingredients[0]
    assert r.status == x.status == "complete" and x.total_mg_per_day == 1000
    assert x.subtotal_mg_per_day == 1000 and x.duplicate_ingredient
    assert {c.medicine_id for c in x.medicines} == {a, b}
    assert {c.prescription_id for c in x.medicines} == {rx_a, rx_b}
    assert [c.scheduled_daily_mg for c in x.medicines] == [500, 500]
    assert x.threshold.status == "unavailable" and x.threshold.message == THRESHOLD_MESSAGE
    assert not x.threshold.clinical_references


def test_three_brands_and_manual_medicine_are_combined(env):
    for name in ("Synthetic A", "Synthetic B", "Synthetic C"):
        add(env, name=name, manual_entry=name.endswith("C"))
    x = report(env).ingredients[0]
    assert x.total_mg_per_day == 1500 and len(x.medicines) == 3
    assert any(c.manual_entry for c in x.medicines)


@pytest.mark.parametrize("left,right", [("frusemide", "furosemide"), ("paracetamol", "acetaminophen")])
def test_different_recorded_aliases_have_one_total(env, left, right):
    add(env, salt_name=left)
    add(env, salt_name=right)
    items = report(env).ingredients
    assert len(items) == 1 and items[0].total_mg_per_day == 1000
    assert set(items[0].recorded_names) == {left, right}


def test_combination_and_single_product_add_each_explicit_ingredient(env):
    add(env, name="Synthetic Combo", salt_name="DrugX + DrugY", strength="DrugX: 250 mg/tablet + DrugY: 125 mg/tablet")
    add(env, name="Synthetic Single", strength="500 mg/tablet", frequency="OD")
    by = {i.ingredient: i for i in report(env).ingredients}
    assert by["drugx"].total_mg_per_day == 1000 and by["drugy"].total_mg_per_day == 250


def test_unlabelled_combination_never_assigns_strengths_by_position(env):
    add(env, salt_name="DrugX + DrugY", strength="250 mg + 125 mg")
    r = report(env)
    assert r.status == "cannot_calculate"
    assert all(i.total_mg_per_day is None and i.subtotal_mg_per_day is None for i in r.ingredients)


def test_missing_combination_component_does_not_hide_known_component(env):
    add(env, salt_name="DrugX + DrugY", strength="DrugX: 250 mg/tablet")
    r = report(env)
    assert r.status == "partial"
    by = {i.ingredient: i for i in r.ingredients}
    assert by["drugx"].total_mg_per_day == 500 and by["drugy"].status == "cannot_calculate"


@pytest.mark.parametrize("missing", ["strength", "dose", "frequency"])
def test_partial_subtotal_excludes_missing_details(env, missing):
    add(env, name="Synthetic A")
    add(env, name="Synthetic B")
    unknown, _ = add(env, name="Synthetic C", **{missing: None})
    x = report(env).ingredients[0]
    assert x.status == "partial" and x.total_mg_per_day is None and x.subtotal_mg_per_day == 1000
    assert x.uncalculated_medicine_ids == [unknown] and x.missing_information


def test_no_calculable_contribution_has_null_not_zero_total(env):
    add(env, strength=None)
    x = report(env).ingredients[0]
    assert x.status == "cannot_calculate" and x.total_mg_per_day is None and x.subtotal_mg_per_day is None


def test_missing_ingredient_keeps_report_coverage_partial(env):
    add(env)
    missing, _ = add(env, salt_name=None)
    r = report(env)
    assert r.status == "partial" and r.unassessed_medicines[0].medicine_id == missing
    assert r.ingredients[0].status == "complete"


@pytest.mark.parametrize("source,status,calculable", [
    ("brand_draft", "suggested", False), (None, "not_verified", False),
    ("brand_verified", "verified", True), ("generic", "verified", True), ("patient", "patient_confirmed", True),
])
def test_ingredient_provenance_is_preserved_without_promoting_drafts(env, source, status, calculable):
    add(env, salt_source=source)
    c = report(env).ingredients[0].medicines[0]
    assert c.ingredient_source == source and c.ingredient_status == status
    assert (c.scheduled_daily_mg is not None) == calculable


@pytest.mark.parametrize("frequency", ["PRN", "SOS", "BD PRN"])
def test_prn_never_has_fixed_daily_exposure(env, frequency):
    add(env, frequency=frequency)
    x = report(env).ingredients[0]
    assert x.status == "cannot_calculate" and "As-needed" in " ".join(x.missing_information)


@pytest.mark.parametrize("overrides", [
    {"stopped_on": TODAY, "end_date": TODAY - timedelta(days=1)},
    {"start_date": TODAY - timedelta(days=9), "end_date": TODAY - timedelta(days=1)},
    {"start_date": TODAY + timedelta(days=1)},
    {"confirmed": False},
    {"start_date": TODAY - timedelta(days=9), "end_date": None, "duration_days": 2},
])
def test_noncurrent_medicines_never_contribute(env, overrides):
    add(env, name="Included")
    add(env, name="Excluded", **overrides)
    r = report(env)
    assert r.active_medicine_count == 1 and [c.medicine_name for c in r.ingredients[0].medicines] == ["Included"]


def test_course_end_today_is_inclusive_and_no_start_uses_existing_state(env):
    add(env, start_date=TODAY - timedelta(days=4), end_date=TODAY)
    add(env, start_date=None, end_date=None, duration_days=None)
    assert report(env).ingredients[0].total_mg_per_day == 1000


def test_requested_date_filters_future_courses_without_historical_consumption(env):
    add(env, start_date=TODAY + timedelta(days=1), end_date=TODAY + timedelta(days=5))
    assert report(env).active_medicine_count == 0
    assert report(env, TODAY + timedelta(days=1)).ingredients[0].total_mg_per_day == 500


@pytest.mark.parametrize("overrides", [
    {"dose": "1 tablet", "frequency": "2-0-2"},
    {"dose": "2 tablets", "frequency": "1-0-1"},
    {"strength": "250 mg/capsule", "dose": "1 tablet"},
    {"frequency": "Twice daily (OD)"},
    {"unclear": True}, {"duration_days": 2},
])
def test_conflicting_or_unclear_details_are_explicit(env, overrides):
    add(env, **overrides)
    x = report(env).ingredients[0]
    assert x.status == "cannot_calculate" and x.missing_information


def test_same_chemical_salt_basis_can_be_summed_but_different_basis_is_unassessed(env):
    add(env, salt_name="DrugX hydrochloride")
    add(env, salt_name="DrugX")
    x = report(env).ingredients[0]
    assert x.duplicate_ingredient and x.status == "cannot_calculate"
    assert any("salt forms differ" in issue for issue in x.missing_information)


def test_repeated_component_in_one_product_is_not_double_counted(env):
    add(env, salt_name="DrugX + DrugX", strength="DrugX: 250 mg/tablet")
    x = report(env).ingredients[0]
    assert len(x.medicines) == 1 and x.status == "cannot_calculate"


def test_api_requires_authentication_and_rejects_bad_token_and_date(env):
    assert env.client.get("/safety/daily-exposure").status_code == 401
    assert env.client.get("/safety/daily-exposure", headers={"Authorization": "Bearer invalid"}).status_code == 401
    assert env.client.get("/safety/daily-exposure?on_date=not-a-date", headers=env.headers).status_code == 422


def test_cross_user_records_and_supplied_user_id_cannot_change_scope(env):
    own, _ = add(env, name="Own synthetic medicine")
    add(env, name="Other synthetic medicine", user_id=2, salt_name="DrugY")
    result = env.client.get("/safety/daily-exposure?user_id=2", headers=env.headers)
    r = DailyExposureReport.model_validate(result.json())
    assert r.active_medicine_count == 1 and r.ingredients[0].medicines[0].medicine_id == own
    assert "Other synthetic" not in result.text


def test_no_medicines_is_not_a_zero_exposure_or_safe_verdict(env):
    r = report(env)
    assert r.status == "cannot_calculate" and r.ingredients == [] and r.threshold.status == "unavailable"


def test_read_only_endpoint_does_not_create_tracking_or_modify_safety_and_reminders(env):
    add(env, frequency="08:00 and 20:00")
    before_safety = env.client.get("/safety/check", headers=env.headers).json()
    before_reminders = env.client.get("/reminders/today", headers=env.headers).json()
    report(env)
    assert env.client.get("/safety/check", headers=env.headers).json() == before_safety
    assert env.client.get("/reminders/today", headers=env.headers).json() == before_reminders
    with env.Session() as db:
        assert db.query(models.DoseLog).count() == db.query(models.DoseTracking).count() == 0


def test_taken_and_undo_do_not_change_scheduled_mass(env):
    mid, _ = add(env, frequency="08:00 and 20:00")
    expected = report(env)
    env.client.get("/doses", headers=env.headers)
    body = {"medicine_id": mid, "scheduled_date": str(TODAY), "slot": "08:00"}
    assert env.client.post("/doses/take", headers=env.headers, json=body).status_code == 204
    assert report(env) == expected
    assert env.client.post("/doses/undo", headers=env.headers, json=body).status_code == 204
    assert report(env) == expected


def test_washout_stays_in_safety_but_never_contributes_to_scheduled_amount(env):
    from knowledge import Knowledge
    from safety import check_for_user
    add(env, name="Stopped synthetic", stopped_on=TODAY, start_date=TODAY - timedelta(days=5), end_date=TODAY - timedelta(days=1))
    knowledge = Knowledge([], [], {"drugx": {"hours": 24, "override_days": None, "note": "synthetic rule"}})
    with env.Session() as db:
        safety = check_for_user(db, 1, today=TODAY, knowledge=knowledge)
    assert safety.still_in_body and report(env).active_medicine_count == 0
