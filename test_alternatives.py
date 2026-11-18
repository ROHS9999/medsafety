from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import alternatives
import main
import models
from alternatives import load_groups
from database import Base, get_db

GROUPS = """group,members,note,source
Fake group,drugx;drugy;drugz;drugv;druga,test,test
Antibiotics,amoxicillin;ampicillin,test,test
PPIs,pantoprazole;omeprazole,test,test
"""

# Interaction data for the test. 'drugw' is a medicine outside every group.
PAIRS = [
    ("drugw", "drugx", "Major"),       # the conflict
    ("drugw", "drugz", "Moderate"),    # drugz would conflict too, so it must not be offered
    ("drugq", "drugy", "Minor"),       # only makes drugy a known name (no problem with drugw)
    ("drugq", "drugv", "Minor"),
    ("drugq", "druga", "Minor"),
    ("drugq", "amoxicillin", "Minor"),
    ("drugq", "ampicillin", "Minor"),
    ("drugq", "pantoprazole", "Minor"),
    ("drugq", "omeprazole", "Minor"),
    ("drugw", "mixa", "Minor"),
    ("drugq", "mixb", "Minor"),
    # 'drugu' is deliberately left out: it is in no pair, so it is not in the interaction data
]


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

    path = tmp_path / "groups.csv"
    path.write_text(GROUPS, encoding="utf-8")
    groups = load_groups(path)
    monkeypatch.setattr(alternatives, "default_groups", lambda: groups)
    main.app.dependency_overrides[get_db] = override_get_db
    monkeypatch.setattr(main, "UPLOAD_DIR", str(tmp_path))
    with Session() as db:
        for a, b, level in PAIRS:
            db.add(models.DrugInteraction(drug_a=min(a, b), drug_b=max(a, b), level=level))
        db.commit()
    yield SimpleNamespace(client=TestClient(main.app), Session=Session, tmp=tmp_path, monkeypatch=monkeypatch)
    main.app.dependency_overrides.clear()


def login(client, email="meera@example.com"):
    client.post("/signup", json={"email": email, "password": "password123"})
    token = client.post("/login", data={"username": email, "password": "password123"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def take(client, h, *medicines):
    """medicines: (name, salt). Each is a confirmed medicine being taken now."""
    pid = client.post("/prescriptions", headers=h, data={"prescription_date": str(date.today())}).json()["id"]
    for name, salt in medicines:
        mid = client.post(f"/prescriptions/{pid}/medicines", headers=h, json={"name": name, "duration_days": 30}).json()["id"]
        client.put(f"/medicines/{mid}/salt", headers=h, json={"salt_name": salt})


def suggestions(client, h):
    return client.get("/safety/alternatives", headers=h).json()


# ---------------------------------------------------------------- the groups file

def test_the_groups_file_is_checked(tmp_path):
    def write(text):
        path = tmp_path / "g.csv"
        path.write_text("group,members,note,source\n" + text, encoding="utf-8")
        return path

    with pytest.raises(ValueError, match="row 2"):
        load_groups(write("Lonely,onlyone,x,x\n"))
    with pytest.raises(ValueError, match="row 3"):
        load_groups(write("One,a;b,x,x\nTwo,b;c,x,x\n"))
    assert [g.members for g in load_groups(write("One,Drug A;drug b;DRUG A,x,x\n"))] == [["drug a", "drug b"]]


def test_the_shipped_groups_file_loads():
    groups = load_groups()
    assert len(groups) >= 10 and all(len(g.members) >= 2 for g in groups)


# ---------------------------------------------------------------- the suggestions

def test_an_interaction_gives_options_that_pass_every_check(env):
    h = login(env.client)
    take(env.client, h, ("Xtab", "DrugX"), ("Wtab", "DrugW"))
    items = {i["medicine"]: i for i in suggestions(env.client, h)}
    assert set(items) == {"Xtab", "Wtab"}                          # both medicines are part of the interaction
    x = items["Xtab"]
    assert x["problems"] == ["interaction"] and x["group"] == "Fake group"
    # drugz also interacts with drugw, drugu is not in the data, so only these three are offered (the limit is 3)
    assert x["options"] == ["Drugy", "Drugv", "Druga"]
    assert "Drugz" not in x["options"]
    assert "Ask your doctor or pharmacist if Drugy or Drugv or Druga could replace Xtab" in x["message"]
    assert "not complete" in x["message"]
    w = items["Wtab"]                                              # drugw is in no group
    assert w["options"] == [] and w["group"] is None and "not in any of our medicine groups" in w["message"]


def test_a_medicine_that_is_not_fully_checked_is_never_offered(env):
    h = login(env.client)
    env.monkeypatch.setattr(alternatives, "default_groups", lambda: load_groups(_write(env.tmp, "G,drugx;drugu;drugy,t,t\n")))
    take(env.client, h, ("Xtab", "DrugX"), ("Wtab", "DrugW"))
    x = next(i for i in suggestions(env.client, h) if i["medicine"] == "Xtab")
    assert x["options"] == ["Drugy"]                               # drugu is missing from the interaction data


def _write(tmp, body):
    path = tmp / "other_groups.csv"
    path.write_text("group,members,note,source\n" + body, encoding="utf-8")
    return path


def test_a_salt_the_person_already_takes_is_not_offered(env):
    h = login(env.client)
    take(env.client, h, ("Xtab", "DrugX"), ("Wtab", "DrugW"), ("Ytab", "DrugY"))
    x = next(i for i in suggestions(env.client, h) if i["medicine"] == "Xtab")
    assert "Drugy" not in x["options"] and x["options"] == ["Drugv", "Druga"]


def test_an_allergy_conflict_offers_nothing_from_the_same_family(env):
    h = login(env.client)
    env.client.post("/allergies", headers=h, json={"substance": "Penicillin"})
    take(env.client, h, ("Amoxil", "Amoxicillin"))
    items = suggestions(env.client, h)
    assert [(i["medicine"], i["problems"], i["options"]) for i in items] == [("Amoxil", ["allergy"], [])]
    assert "no other medicine in the same group that passes our checks" in items[0]["message"]


def test_an_illness_conflict_can_offer_another_medicine(env):
    h = login(env.client)
    env.client.put("/profile", headers=h, json={"full_name": "Meera", "kidney_egfr": 90})
    env.client.post("/conditions", headers=h, json={"name": "Stomach ulcer", "acuity_type": "chronic"})
    env.monkeypatch.setattr(alternatives, "default_groups", lambda: load_groups(_write(env.tmp, "G,ibuprofen;drugy,t,t\n")))
    take(env.client, h, ("Brufen", "Ibuprofen"))
    items = suggestions(env.client, h)
    assert items[0]["problems"] == ["illness"]
    assert items[0]["options"] == ["Drugy"]                        # a known medicine with no rule against it for this person


def test_a_combination_medicine_gets_no_swap(env):
    h = login(env.client)
    take(env.client, h, ("Mix", "MixA + MixB"), ("Wtab", "DrugW"))
    env.monkeypatch.setattr(alternatives, "default_groups", lambda: load_groups(_write(env.tmp, "G,mixa;drugy,t,t\n")))
    with env.Session() as db:                                       # make the drugw + mixa pair a real conflict
        db.query(models.DrugInteraction).filter_by(drug_a="drugw", drug_b="mixa").update({"level": "Major"})
        db.commit()
    mix = next(i for i in suggestions(env.client, h) if i["medicine"] == "Mix")
    assert mix["options"] == [] and "combination medicine" in mix["message"]


def test_a_minor_interaction_or_no_problem_gives_no_suggestions(env):
    h = login(env.client)
    assert suggestions(env.client, h) == []
    take(env.client, h, ("Ytab", "DrugY"), ("Qtab", "DrugQ"))      # only a Minor interaction
    assert suggestions(env.client, h) == []


def test_a_finished_medicine_is_not_swapped_and_the_data_is_private(env):
    a, b = login(env.client, "a@example.com"), login(env.client, "b@example.com")
    take(env.client, a, ("Xtab", "DrugX"), ("Wtab", "DrugW"))
    assert len(suggestions(env.client, a)) == 2
    assert suggestions(env.client, b) == []
    assert env.client.get("/safety/alternatives").status_code == 401


def test_the_check_can_be_given_the_interaction_names_once(env):
    from safety import known_names
    with env.Session() as db:
        names = known_names(db)
        from knowledge import default_knowledge
        from safety import run_safety_check
        report = run_safety_check(db, [], SimpleNamespace(allergies=[], conditions=[], egfr=None, egfr_source=None,
                                                           pregnant=False, pregnant_source="", told_conditions=set()),
                                  default_knowledge(), date.today(), known=names)
    assert report.checked == [] and report.notes                    # the notes still carry the reminder
