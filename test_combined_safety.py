"""Part 3: combined safety check across all active medicines. Synthetic patients and made-up drug names only,
so nothing here claims anything about real medicines. Passing these tests is not a medical validation."""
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
from knowledge import Knowledge
from safety import check_for_user, same_drug_key

TODAY = date.today()
PAIRS = [("drugx", "drugy", "Major"), ("drugx", "drugz", "Moderate"), ("drugw", "drugy", "Unknown"),
         ("drugx", "drugm", "Minor")]
FAMILY = {"name": "madefamily", "aliases": ["madefamily"], "members": ["drugx", "drugq"], "note": ""}
MADE_UP = Knowledge(
    allergy_families=[FAMILY],
    illness_rules=[
        {"illness": "Made-up pregnancy rule", "aliases": ["pregnancy"], "drugs": ["drugx"], "level": "Avoid",
         "egfr_below": None, "why": "Made up.", "source": "test"},
        {"illness": "Made-up kidney rule", "aliases": [], "drugs": ["drugz"], "level": "Caution",
         "egfr_below": 30.0, "why": "Made up.", "source": "test"},
    ],
    half_lives={"drugx": {"hours": 24.0, "override_days": None, "note": ""}},          # washout 5 days
)


def day(offset):
    return TODAY + timedelta(days=offset)


@pytest.fixture()
def env():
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
    with Session() as db:
        for a, b, level in PAIRS:
            first, second = sorted((a, b))
            db.add(models.DrugInteraction(drug_a=first, drug_b=second, level=level))
        db.commit()
    yield SimpleNamespace(client=TestClient(main.app), Session=Session)
    main.app.dependency_overrides.clear()


def login_as(client, email):
    client.post("/signup", json={"email": email, "password": "password123"})
    token = client.post("/login", data={"username": email, "password": "password123"}).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    return headers, client.get("/me", headers=headers).json()["id"]


def add_rx_medicine(client, headers, name, salt, rx_date):
    """A medicine on its own prescription (so the check must combine different prescriptions)."""
    pid = client.post("/prescriptions", headers=headers, data={"prescription_date": rx_date.isoformat()}).json()["id"]
    medicine = client.post(f"/prescriptions/{pid}/medicines", headers=headers, json={"name": name}).json()
    assert client.put(f"/medicines/{medicine['id']}/salt", headers=headers, json={"salt_name": salt}).status_code == 200
    return medicine


def add_direct(Session, user_id, name, salt, start, end=None, stopped_on=None, confirmed=True):
    with Session() as db:
        rx = models.Prescription(user_id=user_id, prescription_date=start)
        db.add(rx)
        db.commit()
        db.add(models.Medicine(user_id=user_id, prescription_id=rx.id, name=name, salt_name=salt, confirmed=confirmed,
                               start_date=start, end_date=end, stopped_on=stopped_on))
        db.commit()


def run(env, uid, knowledge=MADE_UP):
    with env.Session() as db:
        return check_for_user(db, uid, today=TODAY, knowledge=knowledge)


def api_report(env, headers):
    response = env.client.get("/safety/check", headers=headers)
    assert response.status_code == 200
    return response.json()


# 1 + 7: different prescriptions, different dates
def test_two_medicines_from_different_prescriptions_with_a_known_interaction(env):
    h, _ = login_as(env.client, "p1@example.com")
    add_rx_medicine(env.client, h, "Old Medicine", "DrugX", day(-90))     # old prescription, no end date: still active
    add_rx_medicine(env.client, h, "New Medicine", "DrugY", day(0))
    result = api_report(env, h)
    assert [(w["severity"], w["medicine_a"], w["medicine_b"]) for w in result["interactions"]] == \
        [("Major", "Old Medicine", "New Medicine")]
    assert result["summary"]["serious_interactions"] == 1 and result["summary"]["active_medicines"] == 2


def test_serious_moderate_minor_unrated_are_kept_apart(env):
    _, uid = login_as(env.client, "p2@example.com")
    for name, salt in [("A", "DrugX"), ("B", "DrugY"), ("C", "DrugZ"), ("D", "DrugM"), ("E", "DrugW")]:
        add_direct(env.Session, uid, name, salt, day(-3))
    result = run(env, uid)
    assert [w.severity for w in result.interactions] == ["Major", "Moderate", "Minor"]
    assert [w.severity for w in result.unrated] == ["Unknown"]
    s = result.summary
    assert (s.serious_interactions, s.moderate_interactions, s.minor_interactions, s.unrated_interactions) == (1, 1, 1, 1)


def test_a_third_medicine_is_included_without_any_fixed_limit(env):
    _, uid = login_as(env.client, "p3@example.com")
    for index in range(8):
        add_direct(env.Session, uid, f"M{index}", f"Filler{index}", day(-3))
    add_direct(env.Session, uid, "X", "DrugX", day(-3))
    add_direct(env.Session, uid, "Y", "DrugY", day(-3))
    result = run(env, uid)
    assert result.summary.active_medicines == 10 and len(result.interactions) == 1


# 2: same ingredient
def test_three_medicines_with_the_same_ingredient_are_one_duplicate_warning(env):
    _, uid = login_as(env.client, "p4@example.com")
    for name in ("A", "B", "C"):
        add_direct(env.Session, uid, name, "Madeupine", day(-3))
    result = run(env, uid)
    assert len(result.duplicates) == 1 and sorted(result.duplicates[0].medicines) == ["A", "B", "C"]
    assert result.interactions == []                       # the same drug is a duplicate, not an interaction


def test_duplicates_are_found_for_other_spellings_even_when_not_in_the_interaction_data(env):
    _, uid = login_as(env.client, "p5@example.com")
    add_direct(env.Session, uid, "A", "Frusemide", day(-3))
    add_direct(env.Session, uid, "B", "Furosemide", day(-3))
    add_direct(env.Session, uid, "C", "Madeupine HCl", day(-3))
    add_direct(env.Session, uid, "D", "Madeupine", day(-3))
    names = sorted(sorted(d.medicines) for d in run(env, uid).duplicates)
    assert names == [["A", "B"], ["C", "D"]]
    assert same_drug_key("Frusemide") == same_drug_key("Furosemide")


# 3: combination medicines
def test_a_combination_is_checked_per_ingredient_and_flags_shared_ingredients(env):
    _, uid = login_as(env.client, "p6@example.com")
    add_direct(env.Session, uid, "Combo", "DrugX + DrugQ", day(-3))
    add_direct(env.Session, uid, "Single Q", "DrugQ", day(-3))
    add_direct(env.Session, uid, "Other", "DrugY", day(-3))
    result = run(env, uid)
    assert [(w.medicine_a, w.medicine_b, w.severity) for w in result.interactions] == [("Combo", "Other", "Major")]
    assert [(d.salt, sorted(d.medicines)) for d in result.duplicates] == [("drugq", ["Combo", "Single Q"])]
    assert any(n.name == "Combo" and "drugq" in n.reason.lower() for n in result.not_checked)    # partly checked


# 4: allergy
def test_an_allergy_matches_an_ingredient_inside_a_combination(env):
    h, uid = login_as(env.client, "p7@example.com")
    assert env.client.post("/allergies", headers=h, json={"substance": "DrugX", "severity": "severe"}).status_code == 201
    add_direct(env.Session, uid, "Combo", "DrugQ + DrugX", day(-3))
    add_direct(env.Session, uid, "Family", "DrugQ", day(-3))
    warnings = {w.medicine: w.match for w in run(env, uid).allergy_warnings}
    assert warnings == {"Combo": "same drug", "Family": "same family"}


def test_allergies_without_a_known_group_are_said_to_be_matched_by_name_only(env):
    h, uid = login_as(env.client, "p8@example.com")
    env.client.post("/allergies", headers=h, json={"substance": "Madeupcillin"})
    add_direct(env.Session, uid, "A", "DrugX", day(-3))
    assert any("Madeupcillin" in n and "exact ingredient name" in n for n in run(env, uid).notes)


# 5: active vs stopped / completed
def test_completed_and_stopped_medicines_leave_the_check_when_they_are_out_of_the_body(env):
    _, uid = login_as(env.client, "p9@example.com")
    add_direct(env.Session, uid, "Active", "DrugY", day(-30))
    add_direct(env.Session, uid, "Finished", "DrugX", day(-60), end=day(-20))        # washout 5 days: long gone
    result = run(env, uid)
    assert result.interactions == [] and result.still_in_body == []
    assert [c.name for c in result.checked] == ["Active"]


def test_a_course_that_just_ended_still_counts_while_it_may_be_in_the_body(env):
    _, uid = login_as(env.client, "p10@example.com")
    add_direct(env.Session, uid, "Finished", "DrugX", day(-10), end=day(-1))         # until about day 4
    add_direct(env.Session, uid, "New", "DrugY", day(0))
    result = run(env, uid)
    assert [w.severity for w in result.interactions] == ["Major"] and len(result.still_in_body) == 1
    assert result.summary.in_body_only == 1 and result.summary.active_medicines == 1


def test_a_stopped_medicine_with_unknown_washout_leaves_the_check_at_once(env):
    h, uid = login_as(env.client, "p11@example.com")
    first = add_rx_medicine(env.client, h, "Pill Y", "DrugY", day(-5))
    add_rx_medicine(env.client, h, "Pill W", "DrugW", day(-5))
    assert len(api_report(env, h)["unrated"]) == 1
    assert env.client.post(f"/medicines/{first['id']}/stop", headers=h).status_code == 200
    after = api_report(env, h)
    assert after["unrated"] == [] and after["interactions"] == []
    assert env.client.post(f"/medicines/{first['id']}/resume", headers=h).status_code == 200
    assert len(api_report(env, h)["unrated"]) == 1                                    # resume brings it back


def test_unconfirmed_medicines_are_never_checked(env):
    _, uid = login_as(env.client, "p12@example.com")
    add_direct(env.Session, uid, "A", "DrugX", day(-3))
    add_direct(env.Session, uid, "B", "DrugY", day(-3), confirmed=False)
    result = run(env, uid)
    assert result.interactions == [] and [c.name for c in result.checked] == ["A"]


# 6: unknown ingredient, and missing data is never "safe"
def test_an_unknown_or_missing_ingredient_is_reported_not_treated_as_safe(env):
    _, uid = login_as(env.client, "p13@example.com")
    add_direct(env.Session, uid, "Known", "DrugX", day(-3))
    add_direct(env.Session, uid, "Unknown", "Unknownium", day(-3))
    add_direct(env.Session, uid, "No salt", None, day(-3))
    result = run(env, uid)
    assert sorted(n.name for n in result.not_checked) == ["No salt", "Unknown"]
    assert result.summary.not_fully_checked == 2 and result.interactions == []
    assert any("does not mean the medicines are safe" in n for n in result.notes)


# 8: nothing active
def test_no_active_medicines_gives_an_honest_empty_report(env):
    h, _ = login_as(env.client, "p14@example.com")
    result = api_report(env, h)
    assert result["checked"] == [] and result["interactions"] == [] and result["summary"]["no_active_medicines"] is True
    assert any("no active medicines" in n.lower() and "not a statement" in n for n in result["notes"])


# conditions, pregnancy, kidney
def test_pregnancy_and_kidney_values_from_the_profile_are_used(env):
    _, uid = login_as(env.client, "p15@example.com")
    with env.Session() as db:
        db.add(models.Profile(user_id=uid, full_name="Synthetic Patient", is_pregnant=True, kidney_egfr=20.0))
        db.commit()
    add_direct(env.Session, uid, "A", "DrugX", day(-3))
    add_direct(env.Session, uid, "B", "DrugZ", day(-3))
    result = run(env, uid)
    assert {(w.medicine, w.level) for w in result.illness_warnings} == {("A", "Avoid"), ("B", "Caution")}
    assert result.summary.illness_warnings == 2


def test_an_unmatched_condition_is_said_out_loud(env):
    h, uid = login_as(env.client, "p16@example.com")
    env.client.post("/conditions", headers=h, json={"name": "Madeupitis", "acuity_type": "chronic", "status": "ongoing"})
    add_direct(env.Session, uid, "A", "DrugX", day(-3))
    assert any("No rules exist yet for: Madeupitis" in n for n in run(env, uid).notes)


# isolation
def test_each_patient_only_gets_their_own_records_in_the_check(env):
    meera, meera_id = login_as(env.client, "meera2@example.com")
    ravi, ravi_id = login_as(env.client, "ravi2@example.com")
    env.client.post("/allergies", headers=meera, json={"substance": "DrugX"})
    add_rx_medicine(env.client, meera, "Meera X", "DrugX", day(-5))
    add_rx_medicine(env.client, ravi, "Ravi Y", "DrugY", day(-5))
    for headers in (meera, ravi):
        result = api_report(env, headers)
        assert result["interactions"] == [] and result["duplicates"] == []
    assert len(api_report(env, meera)["allergy_warnings"]) == 1
    assert api_report(env, ravi)["allergy_warnings"] == []
    assert [c["name"] for c in api_report(env, ravi)["checked"]] == ["Ravi Y"]
    assert env.client.get("/safety/check").status_code == 401
