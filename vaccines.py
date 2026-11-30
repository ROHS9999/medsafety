"""Brick 34: vaccines. The schedule is knowledge/vaccine_schedule.csv, typed in from the official MoHFW National
Immunization Schedule (infants, children and pregnant women). The person records the doses they had; the app says what is due.

What this does NOT do (say it in the report):
- Age is saved in years, so doses given by weeks or months (babies, toddlers) are listed but not tracked.
- That official schedule has no adult doses, so adults only see the child doses as 'past' and the pregnancy doses.
- It is a reminder from a table. It does not replace the child's health card, a doctor or a nurse.
"""
import csv
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import models

SCHEDULE_FILE = Path(__file__).parent / "knowledge" / "vaccine_schedule.csv"
GROUPS = ("pregnancy", "infant", "child")
TT2_GAP_DAYS = 28                    # the PDF says "4 weeks after TT-1"
THIS_PREGNANCY_DAYS = 300            # DESIGN CHOICE: a dose given in the last 300 days counts as 'this pregnancy'
BOOSTER_LOOKBACK_DAYS = 3 * 365      # the PDF says "within the last 3 yrs"
DISCLAIMER = ("Made from the national schedule table and the doses you entered. It does not replace the vaccination card, "
              "a doctor or a nurse. Ask them if you are not sure.")
NO_ADULT_NOTE = ("The national schedule used here covers babies, children and pregnant women. It has no adult doses, "
                 "so ask your doctor about vaccines for adults.")
BABY_NOTE = ("Age is saved in years. Doses for babies and young children are given by weeks or months, so they are not "
             "tracked here. See GET /vaccines/schedule for the full official list.")


class ScheduleItem(BaseModel):
    code: str
    vaccine: str
    dose: str
    group: str
    when_text: str
    age_from_years: Optional[int] = None
    age_to_years: Optional[int] = None
    note: Optional[str] = None
    source: str


def load_schedule(path=None) -> list:
    path = Path(path) if path else SCHEDULE_FILE
    items, seen = [], set()
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            code = (row.get("code") or "").strip()
            if not code or code in seen:
                raise ValueError(f"vaccine_schedule.csv row {number}: needs a code that is not used before")
            seen.add(code)
            group = (row.get("group") or "").strip()
            if group not in GROUPS:
                raise ValueError(f"vaccine_schedule.csv row {number}: group must be one of {', '.join(GROUPS)}")
            start, end = (row.get("age_from_years") or "").strip(), (row.get("age_to_years") or "").strip()
            if bool(start) != bool(end) or (start and int(start) > int(end)):
                raise ValueError(f"vaccine_schedule.csv row {number}: give both ages in years (from <= to), or none")
            if not (row.get("vaccine") or "").strip() or not (row.get("when_text") or "").strip() or not (row.get("source") or "").strip():
                raise ValueError(f"vaccine_schedule.csv row {number}: needs vaccine, when_text and source")
            items.append(ScheduleItem(
                code=code, vaccine=row["vaccine"].strip(), dose=(row.get("dose") or "").strip(), group=group,
                when_text=row["when_text"].strip(), age_from_years=int(start) if start else None,
                age_to_years=int(end) if end else None, note=(row.get("note") or "").strip() or None,
                source=row["source"].strip()))
    return items


@lru_cache(maxsize=1)
def default_schedule() -> list:
    return load_schedule()


# ---------------------------------------------------------------- the person's records
CUSTOM_CODE = "custom"   # a vaccine not in the schedule: name and dose are kept in custom_name / custom_dose


class VaccinationIn(BaseModel):
    vaccine_code: str = Field(min_length=1, max_length=40)
    given_on: date
    note: Optional[str] = Field(default=None, max_length=200)
    custom_name: Optional[str] = Field(default=None, max_length=80)
    custom_dose: Optional[str] = Field(default=None, max_length=80)


class VaccinationOut(BaseModel):
    id: int
    vaccine_code: str
    vaccine: str
    dose: str
    given_on: date
    note: Optional[str] = None
    is_custom: bool = False
    
class VaccineError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code, self.message = status_code, message

def describe(row, schedule: list) -> VaccinationOut:
    if row.vaccine_code == CUSTOM_CODE:
        return VaccinationOut(id=row.id, vaccine_code=row.vaccine_code, vaccine=row.custom_name or "Custom vaccine",
                              dose=row.custom_dose or "", given_on=row.given_on, note=row.note, is_custom=True)
    item = next((i for i in schedule if i.code == row.vaccine_code), None)
    return VaccinationOut(id=row.id, vaccine_code=row.vaccine_code, vaccine=item.vaccine if item else row.vaccine_code,
                          dose=item.dose if item else "", given_on=row.given_on, note=row.note)


def add_record(db: Session, user_id: int, body: VaccinationIn, today: Optional[date] = None,
               schedule: Optional[list] = None) -> VaccinationOut:
    today, schedule = today or date.today(), schedule or default_schedule()
    code = body.vaccine_code.strip().lower()
    name, dose = (body.custom_name or "").strip(), (body.custom_dose or "").strip()
    if code == CUSTOM_CODE:
        if not name:
            raise VaccineError(422, "Enter the vaccine name.")
    else:
        if name or dose:
            raise VaccineError(422, "custom_name and custom_dose can only be used with vaccine_code 'custom'.")
        if code not in {i.code for i in schedule}:
            raise VaccineError(422, "Unknown vaccine_code. Ask GET /vaccines/schedule for the codes.")
    if body.given_on > today:
        raise VaccineError(422, "The date is in the future.")
    same_day = (db.query(models.Vaccination)
                .filter(models.Vaccination.user_id == user_id, models.Vaccination.vaccine_code == code,
                        models.Vaccination.given_on == body.given_on))
    if code == CUSTOM_CODE:
        saved = [r for r in same_day if (r.custom_name or "").lower() == name.lower() and (r.custom_dose or "").lower() == dose.lower()]
    else:
        saved = same_day.all()
    if saved:
        raise VaccineError(409, "This dose is already saved for that date.")
    row = models.Vaccination(user_id=user_id, vaccine_code=code, given_on=body.given_on,
                             note=(body.note or "").strip() or None,
                             custom_name=name or None, custom_dose=dose or None)
    db.add(row)
    db.commit()
    db.refresh(row)
    return describe(row, schedule)

def list_records(db: Session, user_id: int, schedule: Optional[list] = None) -> list:
    schedule = schedule or default_schedule()
    rows = (db.query(models.Vaccination).filter(models.Vaccination.user_id == user_id)
            .order_by(models.Vaccination.given_on.desc(), models.Vaccination.id.desc()))
    return [describe(row, schedule) for row in rows]


# ---------------------------------------------------------------- what is due

class VaccineStatus(BaseModel):
    code: str
    vaccine: str
    dose: str
    when_text: str
    status: str                          # given, due, upcoming, past_window
    detail: str
    given_on: Optional[date] = None
    due_on: Optional[date] = None


class VaccineReport(BaseModel):
    items: list[VaccineStatus]
    notes: list[str]
    source: str
    disclaimer: str = DISCLAIMER


def _status(item: ScheduleItem, status: str, detail: str, given_on=None, due_on=None) -> VaccineStatus:
    return VaccineStatus(code=item.code, vaccine=item.vaccine, dose=item.dose, when_text=item.when_text, status=status,
                         detail=detail, given_on=given_on, due_on=due_on)


def _pregnancy_item(by_code: dict, today: date, schedule: list) -> Optional[VaccineStatus]:
    """One item for the pregnancy: the dose the person is at. Windows are our design choice (see the constants)."""
    item = {i.code: i for i in schedule if i.group == "pregnancy"}
    in_window = lambda code: [d for d in by_code.get(code, []) if 0 <= (today - d).days <= THIS_PREGNANCY_DAYS]
    for code in ("tt_booster", "tt_2"):
        if in_window(code):
            return _status(item[code], "given", "Saved as given in this pregnancy.", given_on=max(in_window(code)))
    first = min(in_window("tt_1"), default=None)             # TT-2 counts from the FIRST TT-1 of this pregnancy
    if first:
        due_on = first + timedelta(days=TT2_GAP_DAYS)
        if today >= due_on:
            return _status(item["tt_2"], "due", "TT-2 is due (4 weeks after TT-1). " + (item["tt_2"].note or ""), due_on=due_on)
        return _status(item["tt_2"], "upcoming", f"TT-2 is due on {due_on} (4 weeks after TT-1).", due_on=due_on)
    earlier = [d for d in by_code.get("tt_2", []) if 0 < (today - d).days <= BOOSTER_LOOKBACK_DAYS]
    if earlier:
        return _status(item["tt_booster"], "due", "Your records show TT-2 within the last 3 years, so the schedule says "
                       "a booster. " + (item["tt_booster"].note or ""))
    return _status(item["tt_1"], "due", "TT-1 is due early in pregnancy. " + (item["tt_2"].note or ""))


def build_vaccine_status(db: Session, user_id: int, today: Optional[date] = None,
                         schedule: Optional[list] = None) -> VaccineReport:
    today, schedule = today or date.today(), schedule or default_schedule()
    profile = db.query(models.Profile).filter(models.Profile.user_id == user_id).first()
    by_code = {}
    for row in db.query(models.Vaccination).filter(models.Vaccination.user_id == user_id):
        by_code.setdefault(row.vaccine_code, []).append(row.given_on)
    items, notes = [], []

    if profile is not None and profile.is_pregnant:
        found = _pregnancy_item(by_code, today, schedule)
        if found:
            items.append(found)

    age = profile.age if profile is not None else None
    if age is None:
        notes.append("Add the age in the profile to see the age-based doses.")
    else:
        if age < 5:
            notes.append(BABY_NOTE)
        for item in schedule:
            if item.age_from_years is None:
                continue
            given = max(by_code.get(item.code, []), default=None)
            if given:
                items.append(_status(item, "given", "Saved as given.", given_on=given))
            elif age < item.age_from_years:
                items.append(_status(item, "upcoming", f"Due at age {item.when_text}."))
            elif age <= item.age_to_years:
                items.append(_status(item, "due", "The age for this dose is now. Ask your doctor or nurse."))
            else:
                items.append(_status(item, "past_window", "No record of this dose, and the schedule age has passed. "
                                     "If you are not sure you had it, ask your doctor."))
        if age >= 18:
            notes.append(NO_ADULT_NOTE)
    return VaccineReport(items=items, notes=notes, source=schedule[0].source if schedule else "")
