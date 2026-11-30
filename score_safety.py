"""Brick 32: the safety scorecard. It works like the reading score, but for the safety checks.

Each case in scorecard/safety_cases.csv is a fake person with known medicines and the warnings that SHOULD appear.
The scorer builds that person in a throw-away in-memory database, runs the REAL safety check, and compares.
It never touches your real patients: it only reads the interaction table from your database.

Run from the project folder:
    python score_safety.py                  score all cases and print the result
    python score_safety.py --save           also write scorecard/safety_score.md (for the report)
    python score_safety.py --cases other.csv --db other.db

How to read the result: a warning that was expected and found is right. A warning that was expected but not found is a MISS
(dangerous: the app stayed silent). A warning that was found but not expected is EXTRA (annoying, or the case is wrong).
The score is only as good as the expected answers: the 'verified_by' column shows which cases a person has checked.
"""
import argparse
import csv
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import models
from database import Base
from safety import check_for_user, clean, known_names, resolve

CASES_FILE = Path(__file__).parent / "scorecard" / "safety_cases.csv"
REPORT_FILE = Path(__file__).parent / "scorecard" / "safety_score.md"
KINDS = ("allergy", "illness", "interaction", "duplicate")


@dataclass
class Case:
    case_id: str
    what: str
    sex: str
    age: int
    pregnant: object
    egfr: object
    allergies: list
    conditions: list          # (name, acuity, status)
    medicines: list           # (salt, started_days_ago, days)
    expect: list              # raw keys such as 'allergy:amoxicillin'
    verified_by: str


def _split(text: str) -> list:
    return [part.strip() for part in (text or "").split(";") if part.strip()]


def load_cases(path=None) -> list:
    path = Path(path) if path else CASES_FILE
    cases, seen = [], set()
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            case_id = (row.get("case_id") or "").strip()
            if not case_id or case_id in seen:
                raise ValueError(f"safety_cases.csv row {number}: needs a case_id that is not used before")
            seen.add(case_id)
            medicines = []
            for item in _split(row.get("medicines")):
                bits = [b.strip() for b in item.split("|")]
                medicines.append((bits[0], int(bits[1]) if len(bits) > 1 and bits[1] else 0,
                                  int(bits[2]) if len(bits) > 2 and bits[2] else 30))
            if not medicines:
                raise ValueError(f"safety_cases.csv row {number}: needs at least one medicine")
            conditions = []
            for item in _split(row.get("conditions")):
                bits = [b.strip() for b in item.split("|")]
                if len(bits) != 3:
                    raise ValueError(f"safety_cases.csv row {number}: a condition is 'name|acuity|status'")
                conditions.append(tuple(bits))
            expect = _split(row.get("expect"))
            for key in expect:                                  # fails early on a typo in a key
                parse_expected(key)
            pregnant = {"yes": True, "no": False}.get((row.get("pregnant") or "").strip().lower())
            cases.append(Case(
                case_id=case_id, what=(row.get("what_it_tests") or "").strip(), sex=(row.get("sex") or "").strip() or None,
                age=int(row["age"]) if (row.get("age") or "").strip() else None, pregnant=pregnant,
                egfr=float(row["egfr"]) if (row.get("egfr") or "").strip() else None,
                allergies=_split(row.get("allergies")), conditions=conditions, medicines=medicines, expect=expect,
                verified_by=(row.get("verified_by") or "").strip()))
    return cases


def parse_expected(key: str) -> tuple:
    """'illness:ibuprofen:asthma' -> ('illness', 'ibuprofen', 'asthma'). Interactions: 'interaction:a+b' or 'interaction:a+b:Major'."""
    parts = [p.strip() for p in key.split(":")]
    kind = parts[0]
    if kind == "allergy" and len(parts) == 2:
        return ("allergy", parts[1])
    if kind == "duplicate" and len(parts) == 2:
        return ("duplicate", parts[1])
    if kind == "illness" and len(parts) == 3:
        return ("illness", parts[1], parts[2])
    if kind == "interaction" and len(parts) in (2, 3) and parts[1].count("+") == 1:
        a, b = [x.strip() for x in parts[1].split("+")]
        return ("interaction", a, b, parts[2] if len(parts) == 3 else None)
    raise ValueError(f"cannot understand the expected result '{key}'")


def build_person(db, case: Case, today: date) -> int:
    user = models.User(email=f"{case.case_id.lower()}@scorecard.test", hashed_password="x")
    db.add(user)
    db.flush()
    db.add(models.Profile(user_id=user.id, full_name=f"Case {case.case_id}", age=case.age, sex=case.sex,
                          is_pregnant=case.pregnant, kidney_egfr=case.egfr))
    for substance in case.allergies:
        db.add(models.Allergy(user_id=user.id, substance=substance))
    for name, acuity, status in case.conditions:
        db.add(models.Condition(user_id=user.id, name=name, acuity_type=acuity, status=status,
                                diagnosed_date=today - timedelta(days=100),
                                resolved_date=today - timedelta(days=60) if status == "resolved" else None))
    prescription = models.Prescription(user_id=user.id, prescription_date=today, reading_status="none", list_confirmed=True)
    db.add(prescription)
    db.flush()
    for salt, started_days_ago, days in case.medicines:
        start = today - timedelta(days=started_days_ago)
        db.add(models.Medicine(user_id=user.id, prescription_id=prescription.id, name=salt, salt_name=salt,
                               duration_days=days, start_date=start, end_date=start + timedelta(days=days - 1),
                               confirmed=True))
    db.commit()
    return user.id


def canon(name: str, known: set) -> str:
    """One spelling for each salt, the same way the app compares names."""
    text = clean(name)
    return resolve(text, known) or text


def found_in(report, known: set) -> list:
    """What the app reported, in the same tuple form as parse_expected (names made comparable)."""
    c = lambda name: canon(name, known)
    items = [("allergy", c(w.salt)) for w in report.allergy_warnings]
    items += [("illness", c(w.salt), w.illness.lower()) for w in report.illness_warnings]
    items += [("interaction", *sorted((c(i.salt_a), c(i.salt_b))), i.severity) for i in report.interactions]
    items += [("interaction", *sorted((c(i.salt_a), c(i.salt_b))), "Not rated") for i in report.unrated]
    items += [("duplicate", c(d.salt)) for d in report.duplicates]
    return list(dict.fromkeys(items))                                   # the same warning twice counts once


def expected_in_form(keys: list, known: set) -> list:
    c = lambda name: canon(name, known)
    out = []
    for key in keys:
        item = parse_expected(key)
        if item[0] in ("allergy", "duplicate"):
            out.append((item[0], c(item[1])))
        elif item[0] == "illness":
            out.append(("illness", c(item[1]), item[2].lower()))
        else:
            out.append(("interaction", *sorted((c(item[1]), c(item[2]))), item[3]))
    return out


def same(expected: tuple, found: tuple) -> bool:
    if expected[0] != found[0]:
        return False
    if expected[0] == "interaction":
        return expected[1:3] == found[1:3] and (expected[3] is None or expected[3] == found[3])
    return expected == found


def describe(item: tuple) -> str:
    if item[0] == "interaction":
        return f"interaction: {item[1]} + {item[2]}" + (f" ({item[3]})" if item[3] else "")
    return ": ".join(item)


@dataclass
class CaseResult:
    case: Case
    missed: list = field(default_factory=list)
    extra: list = field(default_factory=list)
    matched: list = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.missed and not self.extra


@dataclass
class ScoreResult:
    results: list
    interaction_rows: int
    day: date

    def counts(self, kind=None):
        pick = lambda items: [i for i in items if kind is None or i[0] == kind]
        matched = sum(len(pick(r.matched)) for r in self.results)
        missed = sum(len(pick(r.missed)) for r in self.results)
        extra = sum(len(pick(r.extra)) for r in self.results)
        return matched, missed, extra


def run_scorecard(cases: list, interaction_rows: list, today: date = None) -> ScoreResult:
    """interaction_rows: [(drug_a, drug_b, level)]. Everything happens in a temporary in-memory database."""
    today = today or date.today()
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=engine)
    results = []
    with sessionmaker(bind=engine)() as db:
        db.bulk_insert_mappings(models.DrugInteraction,
                                [{"drug_a": a, "drug_b": b, "level": level} for a, b, level in interaction_rows])
        db.commit()
        known = known_names(db)
        for case in cases:
            report = check_for_user(db, build_person(db, case, today), today=today)
            expected, found = expected_in_form(case.expect, known), found_in(report, known)
            result = CaseResult(case)
            unused = list(found)
            for item in expected:
                hit = next((f for f in unused if same(item, f)), None)
                if hit is None:
                    result.missed.append(item)
                else:
                    unused.remove(hit)
                    result.matched.append(item)
            result.extra = unused
            results.append(result)
    return ScoreResult(results=results, interaction_rows=len(interaction_rows), day=today)


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def format_report(score: ScoreResult) -> str:
    results = score.results
    passed = sum(1 for r in results if r.passed)
    matched, missed, extra = score.counts()
    checked = sum(1 for r in results if r.case.verified_by)
    lines = [f"MedSafety safety scorecard ({score.day})", "",
             f"Cases passed:            {passed} of {len(results)} ({percent(passed, len(results))})",
             f"Cases checked by a person: {checked} of {len(results)}"
             + ("   <- until a person checks the expected answers, this score only shows the app agrees with ITS AUTHOR" if checked < len(results) else ""),
             f"Warnings expected:       {matched + missed}",
             f"  found (recall):        {matched} ({percent(matched, matched + missed)})",
             f"  missed:                {missed}   <- the app stayed silent: the dangerous kind",
             f"  extra (precision):     {extra} ({percent(matched, matched + extra)} of what it reported was expected)",
             f"Interaction data used:   {score.interaction_rows:,} rows", "", "By kind (found / expected):"]
    for kind in KINDS:
        m, x, _ = score.counts(kind)
        if m + x:
            lines.append(f"  {kind:<12} {m} / {m + x}")
    failures = [r for r in results if not r.passed]
    lines += ["", "All cases passed." if not failures else f"{len(failures)} case(s) did not match:"]
    for r in failures:
        lines.append(f"  [{r.case.case_id}] {r.case.what}")
        for item in r.missed:
            lines.append(f"      MISSED  {describe(item)}")
        for item in r.extra:
            lines.append(f"      EXTRA   {describe(item)}")
    return "\n".join(lines)


def load_interaction_rows(session) -> list:
    return [(a, b, level) for a, b, level in session.query(
        models.DrugInteraction.drug_a, models.DrugInteraction.drug_b, models.DrugInteraction.level)]


def main(argv=None, session_factory=None) -> int:
    parser = argparse.ArgumentParser(description="Score the safety checks on known cases.")
    parser.add_argument("--cases", default=str(CASES_FILE))
    parser.add_argument("--db", default=None, help="a SQLite file to read the interaction table from (default: your database)")
    parser.add_argument("--save", action="store_true", help=f"also write {REPORT_FILE.name}")
    args = parser.parse_args(argv)
    if args.db:
        session_factory = sessionmaker(bind=create_engine(f"sqlite:///{args.db}"))
    elif session_factory is None:
        from database import SessionLocal as session_factory
    with session_factory() as session:
        rows = load_interaction_rows(session)
    score = run_scorecard(load_cases(args.cases), rows)
    text = format_report(score)
    print(text)
    if args.save:
        REPORT_FILE.write_text("```\n" + text + "\n```\n", encoding="utf-8")
        print(f"\nSaved to {REPORT_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
