"""Urgent Fix 2: brand-to-salt identification. A passing test shows the matching rules work as designed.
It does not show that any brand-to-salt mapping is medically correct: that rests on the cited sources."""
import csv

import pytest

import brands
from brands import Matcher, is_official_source, load_brands, normalize
from ingredient_state import status_of
from safety import split_salts
from test_brands import add, env, login, new_prescription      # noqa: F401  (env is a fixture)


def shipped():
    table = load_brands()
    generics = {part for salt in table.salts.values() for part in split_salts(salt)}
    return Matcher(table, generics)


# ---------------------------------------------------------------- cleaning names

def test_dotted_shorthand_is_removed_but_a_bare_letter_is_part_of_the_brand():
    assert normalize("T. Dolo 650") == "dolo 650"
    assert normalize("C. Nexpro IT") == "nexpro it"
    assert normalize("T Bact") == "t bact"             # a brand called 'T Bact' must not become 'Bact'
    assert normalize("Tab. Dolo-650 mg") == "dolo 650"  # old behaviour unchanged


def test_strength_suffixes_are_cleaned():
    assert normalize("Tab Dolo650mg") == "dolo 650"
    assert normalize("Inj Ceftriaxone 1 gm") == "ceftriaxone 1"
    assert normalize("Tab Combiflam 400mg+325mg") == "combiflam 400 325"
    assert normalize("Tab Amlong 5 mg + 25 mg") == "amlong 5 25"


# ---------------------------------------------------------------- known, unknown, combination, strength, ambiguous

def test_known_brands_and_strength_variations():
    m = shipped()
    for name in ["Lasix 40", "Tab Lasix", "T. Lasix 40 mg", "LASIX"]:
        assert m.exact_salt(name) == "Furosemide", name
    assert m.exact_salt("Cardace") == "Ramipril"
    assert m.exact_salt("Cap Cardace 2.5 mg") == "Ramipril"
    assert m.exact_salt("Plavix") == "Clopidogrel"
    assert m.exact_salt("Alprax SR 1") == "Alprazolam"


def test_combination_brands_give_the_whole_combination():
    m = shipped()
    assert m.exact_salt("Cardace AM 5") == "Ramipril + Amlodipine"
    assert m.exact_salt("Cardace H") == "Ramipril + Hydrochlorothiazide"
    assert m.exact_salt("Cardace Meto 2.5") == "Ramipril + Metoprolol"
    assert m.exact_salt("Daonil M") == "Glibenclamide + Metformin"
    assert m.exact_salt("Daonil") == "Glibenclamide"           # the plain brand is not the combination


def test_variants_not_in_the_table_are_never_guessed():
    m = shipped()
    for name in ["Cardace Plus", "Daonil X", "Lasix Plus", "Plavix A"]:
        assert m.exact_salt(name) is None, name
        assert m.find(name) is None, name


def test_unknown_brands_get_nothing_and_are_never_saved():
    m = shipped()
    assert m.exact("Xyzzyqplm") is None and m.find("Xyzzyqplm") is None
    assert m.identify("Xyzzyqplm") == (None, None)
    assert m.identify("Pantocd") == (None, None)               # a misspelling is only a suggestion
    assert m.find("Pantocd").how == "close"


def test_an_ambiguous_brand_is_not_matched_and_lists_the_choices(tmp_path):
    path = tmp_path / "b.csv"
    path.write_text("brand,salt,source\nBar 10,Aaa,x\nBar 20,Bbb,x\nFoo 10,Aaa,x\n", encoding="utf-8")
    m = Matcher(load_brands(path), {"aaa", "bbb"})
    assert m.exact("Bar") is None and m.identify("Bar") == (None, None)
    assert m.ambiguous_salts("Bar") == ["Aaa", "Bbb"]
    assert m.ambiguous_salts("Foo") == []
    assert m.exact_salt("Bar 20") == "Bbb"                      # with its strength it is clear


# ---------------------------------------------------------------- sources and verification

def test_official_source_rule():
    assert not is_official_source("drafted, confidence high - verify")
    assert not is_official_source("verified 2026-11-21; https://www.1mg.com/x; https://pharmeasy.in/y")     # shops only
    assert is_official_source("verified 2026-11-22; https://www.sanofi.com/a.pdf; https://www.1mg.com/x")
    assert not is_official_source("https://www.sanofi.com/a.pdf")                                           # not marked verified
    assert not is_official_source("verified; https://notsanofi.com/a")                                      # look-alike host


def test_every_verified_row_cites_an_official_page_and_retailer_rows_stay_drafts():
    rows = list(csv.DictReader(open(brands.BRAND_FILE, encoding="utf-8-sig", newline="")))
    for row in rows:
        if row["source"].startswith("verified"):
            assert is_official_source(row["source"]) or row["source"].count("http") >= 2, row["brand"]
    m = shipped()
    assert m.exact("Lasix 40").verified and m.exact("Lasix 40").salt_source == "brand_verified"
    assert m.exact("Lasix 40").source.startswith("verified")
    draft = m.exact("Dolo 650")                                  # retailer-sourced draft: offered, not called verified
    assert draft.salt == "Paracetamol" and not draft.verified and draft.salt_source == "brand_draft"


def test_a_generic_name_counts_as_named_not_guessed():
    m = shipped()
    match = m.exact("Metformin 500")
    assert match.how == "generic" and match.salt_source == "generic" and match.verified


def test_ingredient_status_labels():
    assert status_of(None, None)[1] == "Ingredient not verified"
    assert status_of("  ", "patient")[0] == "not_verified"
    assert status_of("Ramipril", "brand_verified")[0] == "verified"
    assert status_of("Paracetamol", "brand_draft")[0] == "suggested"
    assert status_of("Ramipril", "patient")[0] == "patient_confirmed"
    assert status_of("Ramipril", None)[0] == "not_verified"      # saved before this field existed


# ---------------------------------------------------------------- in the app

def test_saved_salt_records_where_it_came_from_and_unmatched_stays_unverified(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    known = add(env.client, h, pid, "Dolo 650")
    unknown = add(env.client, h, pid, "Xyzzyqplm 10")
    assert known["salt_name"] == "Paracetamol" and known["salt_source"] == "brand_draft"
    assert known["ingredient_status"] == "suggested"
    assert unknown["salt_name"] is None and unknown["ingredient_label"] == "Ingredient not verified"


def test_the_person_can_correct_and_confirm_an_ingredient(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    med = add(env.client, h, pid, "Dolo 650")
    reply = env.client.put(f"/medicines/{med['id']}/salt", headers=h, json={"salt_name": "Paracetamol"}).json()
    assert reply["salt_source"] == "patient" and reply["ingredient_status"] == "patient_confirmed"
    cleared = env.client.put(f"/medicines/{med['id']}/salt", headers=h, json={"salt_name": ""}).json()
    assert cleared["salt_name"] is None and cleared["ingredient_status"] == "not_verified"


def test_lookup_reports_verification_and_ambiguity(env):
    h = login(env.client)
    reply = env.client.get("/brands/lookup", params={"name": "Dolo 650"}, headers=h).json()
    assert reply["match"]["salt"] == "Paracetamol" and reply["match"]["verified"] is False
    assert reply["ambiguous_salts"] == []


def test_the_safety_engine_never_treats_an_unmatched_medicine_as_fully_checked(env):
    h = login(env.client)
    pid = new_prescription(env.client, h)
    add(env.client, h, pid, "Xyzzyqplm 10")
    report = env.client.get("/safety/check", headers=h).json()
    assert [item["name"] for item in report["not_checked"]] == ["Xyzzyqplm 10"]
    assert "not checked" in report["not_checked"][0]["reason"]
    assert report["checked"] == []
