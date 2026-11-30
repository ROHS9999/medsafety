import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import models
import score_safety as s
from database import Base

HEADER = "case_id,what_it_tests,sex,age,pregnant,egfr,allergies,conditions,medicines,expect,verified_by,source\n"
ROWS = [("acetylsalicylic acid", "warfarin", "Major"), ("ibuprofen", "warfarin", "Moderate"),
        ("amoxicillin", "warfarin", "Minor")]


def write(tmp_path, body, name="cases.csv"):
    path = tmp_path / name
    path.write_text(HEADER + body, encoding="utf-8")
    return path


def score(tmp_path, body, rows=ROWS):
    return s.run_scorecard(s.load_cases(write(tmp_path, body)), rows)


# ---------------------------------------------------------------- reading the cases

def test_a_case_is_read_with_its_defaults(tmp_path):
    case = s.load_cases(write(tmp_path, "X1,test,female,30,yes,45,penicillin;sulfa,asthma|chronic|ongoing,"
                                        "aspirin|10|5;warfarin,allergy:amoxicillin;duplicate:aspirin,Dr. Rao,src\n"))[0]
    assert (case.case_id, case.sex, case.age, case.pregnant, case.egfr) == ("X1", "female", 30, True, 45.0)
    assert case.allergies == ["penicillin", "sulfa"] and case.conditions == [("asthma", "chronic", "ongoing")]
    assert case.medicines == [("aspirin", 10, 5), ("warfarin", 0, 30)]       # start today and 30 days when not given
    assert case.expect == ["allergy:amoxicillin", "duplicate:aspirin"] and case.verified_by == "Dr. Rao"
    blank = s.load_cases(write(tmp_path, "X2,test,,,,,,,aspirin,,,src\n", "b.csv"))[0]
    assert (blank.sex, blank.age, blank.pregnant, blank.egfr, blank.expect) == (None, None, None, None, [])


def test_mistakes_in_the_cases_file_are_reported_with_the_row(tmp_path):
    for body, message in [
        ("X1,t,,,,,,,aspirin,,,\nX1,t,,,,,,,aspirin,,,\n", "row 3"),                 # the same case_id twice
        ("X1,t,,,,,,,,,,\n", "row 2"),                                               # no medicine
        ("X1,t,,,,,,asthma|chronic,aspirin,,,\n", "row 2"),                          # a condition needs three parts
        ("X1,t,,,,,,,aspirin,allergy,,\n", "cannot understand"),                      # a wrong expected key
        ("X1,t,,,,,,,aspirin,interaction:aspirin,,\n", "cannot understand"),
    ]:
        with pytest.raises(ValueError, match=message):
            s.load_cases(write(tmp_path, body))


def test_expected_results_have_four_forms():
    assert s.parse_expected("allergy:amoxicillin") == ("allergy", "amoxicillin")
    assert s.parse_expected("duplicate:paracetamol") == ("duplicate", "paracetamol")
    assert s.parse_expected("illness:ibuprofen:asthma") == ("illness", "ibuprofen", "asthma")
    assert s.parse_expected("interaction:aspirin+warfarin") == ("interaction", "aspirin", "warfarin", None)
    assert s.parse_expected("interaction:aspirin+warfarin:Major") == ("interaction", "aspirin", "warfarin", "Major")


# ---------------------------------------------------------------- scoring

def test_matching_expectations_score_full_marks_even_with_other_spellings(tmp_path):
    result = score(tmp_path,
                   "P1,pen allergy,female,30,,90,penicillin,,amoxicillin,allergy:amoxicillin,,\n"
                   "P2,pair uses another name for aspirin,male,60,,90,,,warfarin;aspirin,interaction:aspirin+warfarin:Major,,\n"
                   "P3,nothing to warn about,male,40,,90,,,paracetamol,,,\n"
                   "P4,asthma,male,40,,90,,asthma|chronic|ongoing,ibuprofen,illness:ibuprofen:asthma,,\n")
    assert [r.passed for r in result.results] == [True, True, True, True]
    assert result.counts() == (3, 0, 0)


def test_a_miss_and_an_extra_are_told_apart(tmp_path):
    result = score(tmp_path,
                   "M1,expects a warning that never comes,male,40,,90,,,paracetamol,allergy:paracetamol,,\n"
                   "E1,expects nothing but the app warns,male,60,,90,,,warfarin;ibuprofen,,,\n")
    miss, extra = result.results
    assert not miss.passed and miss.missed == [("allergy", "paracetamol")] and miss.extra == []
    assert not extra.passed and extra.missed == [] and [e[0] for e in extra.extra] == ["interaction"]
    assert result.counts() == (0, 1, 1)


def test_a_wrong_severity_counts_as_both_a_miss_and_an_extra(tmp_path):
    result = score(tmp_path, "S1,severity,male,60,,90,,,warfarin;ibuprofen,interaction:ibuprofen+warfarin:Major,,\n")
    r = result.results[0]
    assert r.missed and r.extra and not r.passed                      # the app said Moderate, the case said Major
    ok = score(tmp_path, "S2,severity,male,60,,90,,,warfarin;ibuprofen,interaction:ibuprofen+warfarin:Moderate,,\n")
    assert ok.results[0].passed


def test_timing_and_the_illness_that_is_over_are_scored_too(tmp_path):
    result = score(tmp_path,
                   "T1,course ended long ago,male,66,,90,,,aspirin|60|5;warfarin|0|30,,,\n"
                   "T2,course just ended,male,66,,90,,,aspirin|10|5;warfarin|0|30,interaction:aspirin+warfarin,,\n"
                   "I1,short-term illness that is over,male,30,,90,,asthma|acute|resolved,ibuprofen,,,\n"
                   "I2,long-term illness marked over still counts,male,30,,90,,asthma|chronic|resolved,ibuprofen,illness:ibuprofen:asthma,,\n")
    assert [r.passed for r in result.results] == [True, True, True, True]


def test_every_case_is_a_separate_person_and_the_run_can_be_repeated(tmp_path):
    body = ("A1,one,male,40,,90,,,paracetamol;ibuprofen + paracetamol,duplicate:paracetamol,,\n"
            "A2,two has the same medicine but no duplicate,male,40,,90,,,paracetamol,,,\n")
    first, second = score(tmp_path, body), score(tmp_path, body)
    assert [r.passed for r in first.results] == [True, True] == [r.passed for r in second.results]


# ---------------------------------------------------------------- the printed result

def test_the_report_shows_the_numbers_and_the_failures(tmp_path):
    result = score(tmp_path,
                   "R1,fine,male,40,,90,,,paracetamol,,Dr. Rao,\n"
                   "R2,a miss,male,40,,90,,,paracetamol,allergy:paracetamol,,\n"
                   "R3,an extra,male,60,,90,,,warfarin;ibuprofen,,,\n")
    text = s.format_report(result)
    for needle in ("Cases passed:            1 of 3 (33.3%)", "Cases checked by a person: 1 of 3", "MISSED  allergy: paracetamol",
                   "EXTRA   interaction: ibuprofen + warfarin (Moderate)", "found (recall):        0 (0.0%)",
                   "2 case(s) did not match", "[R2] a miss", "3 rows"):
        assert needle in text, needle
    assert "AUTHOR" in text
    all_checked = s.format_report(score(tmp_path, "R4,fine,male,40,,90,,,paracetamol,,Dr. Rao,\n"))
    assert "AUTHOR" not in all_checked and "All cases passed." in all_checked


# ---------------------------------------------------------------- the shipped cases

def test_the_shipped_cases_cover_every_kind_and_are_ready_to_check():
    cases = s.load_cases()
    assert 30 <= len(cases) <= 60
    kinds = {s.parse_expected(key)[0] for case in cases for key in case.expect}
    assert kinds == {"allergy", "illness", "interaction", "duplicate"}
    assert any(not case.expect for case in cases)                       # cases where NO warning is the right answer
    assert any(case.pregnant for case in cases) and any(case.egfr for case in cases)


# ---------------------------------------------------------------- the command

def test_the_command_reads_the_interaction_table_and_can_save_the_report(tmp_path, monkeypatch, capsys):
    db_path = tmp_path / "pretend.db"
    engine = create_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine)() as db:
        db.add(models.DrugInteraction(drug_a="acetylsalicylic acid", drug_b="warfarin", level="Major"))
        db.commit()
    cases = write(tmp_path, "C1,pair,male,60,,90,,,warfarin;aspirin,interaction:aspirin+warfarin,,\n")
    report_file = tmp_path / "saved.md"
    monkeypatch.setattr(s, "REPORT_FILE", report_file)
    assert s.main(["--cases", str(cases), "--db", str(db_path), "--save"]) == 0
    out = capsys.readouterr().out
    assert "Cases passed:            1 of 1 (100.0%)" in out and "1 rows" in out
    assert "Cases passed" in report_file.read_text(encoding="utf-8")
