from datetime import date
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import brands
import fill_salts
import main
import models
import reading_job
from brands import Matcher, candidates, load_brands, normalize
from database import Base, get_db
from safety import split_salts

ROWS = """brand,salt,source
Dolo 650,Paracetamol,test
Crocin,Paracetamol,test
Augmentin,Amoxicillin + Clavulanic acid,test
Brufen,Ibuprofen,test
Zerodol,Aceclofenac,test
Zerodol P,Aceclofenac + Paracetamol,test
"""
GENERICS = {"metformin", "paracetamol", "ibuprofen", "aceclofenac", "amoxicillin", "clavulanic acid"}


def write_table(tmp_path, text=ROWS):
    path = tmp_path / "brand_salts.csv"
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture()
def matcher(tmp_path):
    return Matcher(load_brands(write_table(tmp_path)), set(GENERICS))


# ---------------------------------------------------------------- cleaning names

def test_normalize_strips_form_words_punctuation_and_strengths():
    assert normalize("Tab. Dolo-650 mg") == "dolo 650"
    assert normalize("CAP Augmentin 625") == "augmentin 625"
    assert normalize("Syp Crocin") == "crocin"
    assert normalize("dolo650") == "dolo 650"
    assert normalize("  Brufen   400mg  Tablets ") == "brufen 400"
    assert normalize("Tab Combiflam 0.5 g") == "combiflam 0 5"


def test_candidates_try_the_full_name_then_without_the_strength_number():
    assert candidates("Dolo 650") == ["dolo 650", "dolo"]
    assert candidates("Brufen") == ["brufen"]


# ---------------------------------------------------------------- matching

def test_brand_match_ignores_tab_and_strength(matcher):
    match = matcher.exact("Tab Dolo 650 mg")
    assert (match.salt, match.how, match.matched_as) == ("Paracetamol", "brand", "Dolo 650")
    assert matcher.exact_salt("Crocin 500") == "Paracetamol"            # strength number dropped
    assert matcher.exact_salt("Cap. Augmentin 625") == "Amoxicillin + Clavulanic acid"


def test_a_different_product_is_never_merged_into_another(matcher):
    assert matcher.exact_salt("Zerodol") == "Aceclofenac"
    assert matcher.exact_salt("Zerodol-P") == "Aceclofenac + Paracetamol"


def test_a_generic_name_is_recognised(matcher):
    match = matcher.exact("Tab Metformin 500mg")
    assert (match.salt, match.how) == ("Metformin", "generic")
    assert matcher.exact_salt("Paracetamol + Metformin") == "Paracetamol + Metformin"
    assert matcher.exact_salt("Paracetamol + Mystery") is None           # every part must be known
    assert matcher.exact_salt("Ibuprofen 400mg + Paracetamol 325mg") == "Ibuprofen + Paracetamol"


def test_a_misspelling_is_only_a_suggestion(matcher):
    match = matcher.find("Augmentn")
    assert match.how == "close" and match.salt == "Amoxicillin + Clavulanic acid" and match.score >= 0.85
    assert matcher.exact_salt("Augmentn") is None                         # never saved by us
    assert matcher.find("Metformn").salt == "Metformin"                   # also works for salt names


def test_unknown_and_very_short_names_get_no_match(matcher):
    assert matcher.find("Xyzzyqplm") is None
    assert matcher.find("Dol") is None
    assert matcher.exact_salt("(unreadable)") is None


# ---------------------------------------------------------------- the table file

def test_the_table_file_is_checked(tmp_path):
    with pytest.raises(ValueError, match="row 2"):
        load_brands(write_table(tmp_path, "brand,salt,source\nDolo,,x\n"))
    with pytest.raises(ValueError, match="row 3"):
        load_brands(write_table(tmp_path, "brand,salt,source\nDolo,Paracetamol,x\nDolo,Ibuprofen,x\n"))
    table = load_brands(write_table(tmp_path, "brand,salt,source\nDolo,Paracetamol,x\nDOLO,paracetamol,x\n"))
    assert table.salts == {"dolo": "Paracetamol"}                         # the same brand twice with the same salt is fine


def test_the_shipped_table_loads():
    assert len(load_brands().salts) >= 1


# ---------------------------------------------------------------- in the app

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
    table = load_brands(write_table(tmp_path))
    monkeypatch.setattr(brands, "default_brands", lambda: table)
    yield SimpleNamespace(client=TestClient(main.app), Session=Session, monkeypatch=monkeypatch, tmp=tmp_path)
    main.app.dependency_overrides.clear()


def login(client, email="meera@example.com"):
    client.post("/signup", json={"email": email, "password": "Meera@12345"})
    token = client.post("/login", data={"username": email, "password": "Meera@12345"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def new_prescription(client, headers):
    return client.post("/prescriptions", headers=headers, data={"prescription_date": str(date.today())}).json()["id"]


def add(client, headers, prescription_id, name):
    reply = client.post(f"/prescriptions/{prescription_id}/medicines", headers=headers, json={"name": name})
    assert reply.status_code == 201
    return reply.json()


def test_a_medicine_added_by_hand_gets_its_salt(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    assert add(env.client, h, pid, "Tab Dolo 650")["salt_name"] == "Paracetamol"
    assert add(env.client, h, pid, "Some unknown tonic")["salt_name"] is None
    assert add(env.client, h, pid, "Augmentn 625")["salt_name"] is None        # a guess is not saved


def test_medicines_found_by_the_reader_get_their_salt(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    medicine = lambda name: SimpleNamespace(name=name, strength=None, dose=None, frequency=None, duration=None,
                                            written_text=name, unclear=False, problems=[])
    checked = SimpleNamespace(medicines=[medicine("Crocin 500"), medicine("Unknown syrup")], prescription_date=None,
                              doctor_name=None, warnings=[])
    with env.Session() as db:
        reading_job.save_reading(db, db.get(models.Prescription, pid), checked)
    rows = env.client.get(f"/prescriptions/{pid}/medicines", headers=h).json()
    assert [(m["name"], m["salt_name"]) for m in rows] == [("Crocin 500", "Paracetamol"), ("Unknown syrup", None)]


def test_correcting_the_name_follows_the_new_name_but_never_replaces_a_hand_typed_salt(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    first = add(env.client, h, pid, "Dolo 650")
    edit = lambda mid, name: env.client.put(f"/medicines/{mid}", headers=h, json={"name": name}).json()
    assert edit(first["id"], "Brufen")["salt_name"] == "Ibuprofen"            # the old salt came from the old name
    assert edit(first["id"], "Something else")["salt_name"] is None           # the new name has no match: do not keep a wrong salt
    second = add(env.client, h, pid, "Brand not in table")
    env.client.put(f"/medicines/{second['id']}/salt", headers=h, json={"salt_name": "Warfarin"})
    assert edit(second["id"], "Dolo 650")["salt_name"] == "Warfarin"          # typed by hand: kept


def test_lookup_endpoint(env):
    h = login(env.client)
    exact = env.client.get("/brands/lookup", headers=h, params={"name": "Tab Dolo 650"}).json()
    assert exact["match"]["salt"] == "Paracetamol" and exact["match"]["how"] == "brand"
    close = env.client.get("/brands/lookup", headers=h, params={"name": "Augmentn"}).json()
    assert close["match"]["how"] == "close"
    none = env.client.get("/brands/lookup", headers=h, params={"name": "Xyzzyqplm"}).json()
    assert none["match"] is None
    assert env.client.get("/brands/lookup", params={"name": "Dolo"}).status_code == 401
    assert env.client.get("/brands/lookup", headers=h, params={"name": ""}).status_code == 422


def test_a_matched_medicine_is_no_longer_reported_as_missing_a_salt(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    add(env.client, h, pid, "Dolo 650")
    report = env.client.get("/safety/check", headers=h).json()
    reasons = [item["reason"] for item in report["not_checked"]]
    assert reasons and all("No salt name is saved" not in reason for reason in reasons)


def test_fill_salts_fills_only_empty_ones(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    empty_table = brands.BrandTable(salts={}, brands={})
    env.monkeypatch.setattr(brands, "default_brands", lambda: empty_table)         # a time before the table knew these brands
    old = add(env.client, h, pid, "Crocin 500")
    typed = add(env.client, h, pid, "Brufen")
    env.client.put(f"/medicines/{typed['id']}/salt", headers=h, json={"salt_name": "Warfarin"})
    unknown = add(env.client, h, pid, "Unknown syrup")
    env.monkeypatch.setattr(brands, "default_brands", lambda: load_brands(write_table(env.tmp)))
    with env.Session() as db:
        result = fill_salts.fill(db)
    assert result == {"filled": 1, "no_match": ["Unknown syrup"]}
    rows = {m["id"]: m["salt_name"] for m in env.client.get(f"/prescriptions/{pid}/medicines", headers=h).json()}
    assert rows == {old["id"]: "Paracetamol", typed["id"]: "Warfarin", unknown["id"]: None}


def test_check_lists_salts_missing_from_the_interaction_data(env):
    with env.Session() as db:
        db.add(models.DrugInteraction(drug_a="amoxicillin", drug_b="warfarin", level="Minor"))
        db.commit()
        problems = fill_salts.check(db)
    names = {brand for brand, _, _ in problems}
    assert "Augmentin" in names                      # clavulanic acid is not in this little test data
    assert "Brufen" in names                         # ibuprofen is not either
    assert all(brand != "Zerodol" or missing == ["aceclofenac"] for brand, _, missing in problems)


# ---------------------------------------------------------------- brand-to-salt fix (Part 1)

def shipped_matcher():
    table = load_brands()
    generics = set()
    for salt in table.salts.values():
        generics |= set(split_salts(salt))
    return Matcher(table, generics)


def test_required_lookups_on_the_shipped_table():
    m = shipped_matcher()
    assert m.exact_salt("Dolo") == "Paracetamol"
    assert m.exact_salt("Tab Dolo 650") == "Paracetamol"
    assert m.exact_salt("Pantocid") == "Pantoprazole"                 # no strength written
    assert m.exact_salt("Pantocid 40 mg") == "Pantoprazole"
    assert m.exact_salt("Allegra") == "Fexofenadine"
    assert m.exact_salt("Olmesar") == "Olmesartan"                    # verified row added (see the file's source column)
    assert m.find("Xyzzyqplm") is None and m.exact_salt("Xyzzyqplm") is None   # unknown: nothing made up


def test_a_family_member_with_its_own_name_is_not_the_plain_brand():
    m = shipped_matcher()
    assert m.exact_salt("Allegra M") == "Montelukast + Fexofenadine"
    assert m.exact_salt("Allegra") == "Fexofenadine"
    assert m.exact_salt("Pantocid DSR") == "Pantoprazole + Domperidone"
    assert m.exact_salt("Pantocid") == "Pantoprazole"


def test_variants_that_are_not_in_the_table_are_never_guessed():
    m = shipped_matcher()
    for name in ["Olmesar A", "Olmesar Plus", "Zerodol SP", "Telma BP", "Allegra X"]:
        assert m.exact_salt(name) is None
        assert m.find(name) is None, name              # not even a suggestion: it may be a different product


def test_a_brand_written_without_strength_needs_all_its_strengths_to_agree(tmp_path):
    table = load_brands(write_table(tmp_path, "brand,salt,source\nFoo 10,Aaa,x\nFoo 20,Aaa,x\nBar 10,Aaa,x\nBar 20,Bbb,x\n"))
    m = Matcher(table, {"aaa", "bbb"})
    assert m.exact_salt("Foo") == "Aaa" and m.exact_salt("Foo 5") == "Aaa"
    assert m.exact_salt("Bar") is None                  # the family disagrees: no match, no suggestion by stem
    assert m.exact_salt("Bar 10") == "Aaa" and m.exact_salt("Bar 20") == "Bbb"
    assert table.ambiguous == {"bar"}


def test_exact_row_wins_over_the_strength_free_match(tmp_path):
    table = load_brands(write_table(tmp_path, "brand,salt,source\nFoo,Aaa,x\nFoo 10,Aaa,x\nFoo P,Bbb,x\n"))
    m = Matcher(table, {"aaa", "bbb"})
    assert m.exact("Foo P").salt == "Bbb"
    assert m.exact("Foo 10").matched_as == "Foo 10"


def test_unreadable_or_double_names_are_not_matched():
    m = shipped_matcher()
    assert m.exact_salt("Lap Nexpro IT") is None        # 'Lap' is not a form word: do not guess it was 'Cap'
    assert m.exact_salt("Clonotril or LONAZEP") is None # two brands in one line
    assert m.exact_salt("Cap Nexpro IT") == "Esomeprazole + Itopride"


def test_a_misspelling_is_a_suggestion_even_for_a_stem():
    m = shipped_matcher()
    match = m.find("Pantocd")
    assert match.how == "close" and match.salt == "Pantoprazole"
    assert m.exact_salt("Pantocd") is None


def test_normalize_extra_cases():
    assert normalize("Tab Dolo 650 Film Coated") == "dolo 650"
    assert normalize("\uff24olo 650") == "dolo 650"                 # full-width letter
    assert normalize("Tab Eltroxin 50 \u00b5g") == "eltroxin 50"
    assert normalize("Tab. Dolo-650 mg") == "dolo 650"             # old behaviour unchanged


def test_every_row_of_the_shipped_table_has_a_source():
    import csv
    rows = list(csv.DictReader(open(brands.BRAND_FILE, encoding="utf-8-sig", newline="")))
    assert rows and all(row["source"].strip() for row in rows)
    for row in rows:
        if row["source"].startswith("verified"):
            assert row["source"].count("http") >= 2 or brands.is_official_source(row["source"]), row["brand"]   # two sources, or one manufacturer/official page
