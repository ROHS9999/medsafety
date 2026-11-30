"""Part 5: vaccine reminders. Built ON TOP of vaccines.build_vaccine_status (the existing schedule and records are not changed).

Rules (the same as the task):
- Only doses that the saved national schedule table can place are shown: pregnancy TT doses and the doses with an age in years.
- Dates are shown only where the table gives a rule for one (TT-2 is 4 weeks after TT-1). No other date is ever made up.
- A dose that is already recorded is never reminded (state 'given' is dropped). Each vaccine dose appears once.
- Custom vaccines (the person typed a name) are listed as records only. They never get a schedule date and never change what is due.
- Adults: the table has no adult schedule, so the report says "unavailable" clearly instead of showing nothing.

States
  due       the schedule says now (age window, or the TT-2 date has come).
  overdue   a child (under 18) with no saved record, and the schedule age has passed. The dose may have been given
            and not saved, so the wording says to check the card or ask the doctor. It is not a claim that it was missed.
  upcoming  a TT-2 with its date, or the next age group's dose (age only, no date).
"""
import re
from datetime import date, timedelta
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

import models
from vaccines import CUSTOM_CODE, DISCLAIMER, VaccineStatus, build_vaccine_status, default_schedule

ADULT_AGE = 18
ADULT_UNAVAILABLE = ("An adult vaccination schedule is not available in MedSafety, because no verified adult schedule "
                     "has been added. Ask your doctor which vaccines you need. Your recorded doses are kept.")
CUSTOM_NOTE = "Custom vaccines are only a record. MedSafety does not give them a schedule or a due date."
UNVERIFIED_NOTE = ("The schedule table was typed in from the official national schedule and still needs to be checked "
                   "against it. Use it as a reminder only.")


class VaccineReminder(BaseModel):
    code: str
    vaccine: str
    dose: str
    when_text: str
    state: str                                   # due / overdue / upcoming
    detail: str
    due_on: Optional[date] = None
    days_since_due: Optional[int] = None         # only when due_on is known and has passed


class CustomRecord(BaseModel):
    vaccine: str
    dose: str = ""
    given_on: date


class VaccineReminderReport(BaseModel):
    date: date
    due: list[VaccineReminder]
    overdue: list[VaccineReminder]
    upcoming: list[VaccineReminder]
    recorded_count: int                          # schedule doses already saved as given (they get no reminder)
    custom_records: list[CustomRecord]
    schedule_available: bool                     # False when there is no verified schedule for this person (adults, no age)
    unavailable: list[str]                       # plain sentences saying what is NOT available
    notes: list[str]
    source: str
    disclaimer: str = DISCLAIMER


def _words(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _custom_hint(item: VaccineStatus, customs: list) -> str:
    """A custom entry with a similar name does NOT cancel the reminder (we never match custom vaccines to the schedule).
    It only adds a sentence, so the person can record the dose under the schedule if it is the same dose."""
    target = _words(item.vaccine)
    for row in customs:
        name = _words(row.custom_name or "")
        if name and (name in target or target in name):
            return (f" You saved a custom entry called '{row.custom_name}'. If it is this same dose, "
                    "record it under this vaccine on the Vaccines page so this reminder clears.")
    return ""


def _reminder(item: VaccineStatus, state: str, today: date, detail: str) -> VaccineReminder:
    late = (today - item.due_on).days if item.due_on is not None and item.due_on < today else None
    return VaccineReminder(code=item.code, vaccine=item.vaccine, dose=item.dose, when_text=item.when_text, state=state,
                           detail=detail, due_on=item.due_on, days_since_due=late)


def build_vaccine_reminders(db: Session, user_id: int, today: Optional[date] = None) -> VaccineReminderReport:
    today = today or date.today()
    status = build_vaccine_status(db, user_id, today)
    profile = db.query(models.Profile).filter(models.Profile.user_id == user_id).first()
    age = profile.age if profile is not None else None
    pregnant = bool(profile is not None and profile.is_pregnant)
    rows = db.query(models.Vaccination).filter(models.Vaccination.user_id == user_id).order_by(models.Vaccination.given_on.desc()).all()
    customs = [r for r in rows if r.vaccine_code == CUSTOM_CODE]

    due, overdue, upcoming, recorded, seen = [], [], [], 0, set()
    for item in status.items:
        if item.status == "given":
            recorded += 1
            continue
        if item.code in seen:               # one reminder per dose
            continue
        seen.add(item.code)
        hint = _custom_hint(item, customs)
        if item.status == "due":
            text = item.detail
            if item.due_on is not None and item.due_on < today:
                text = f"{text} It has been due since {item.due_on}."
            due.append(_reminder(item, "due", today, text.strip() + hint))
        elif item.status == "past_window":
            if age is not None and age < ADULT_AGE:
                overdue.append(_reminder(item, "overdue", today,
                                         "No record of this dose is saved, and the age for it has passed. It may have been "
                                         "given and not saved. Check the vaccination card or ask your doctor." + hint))
        elif item.status == "upcoming":
            upcoming.append(_reminder(item, "upcoming", today, item.detail + hint))

    # Upcoming: every dated one, and only the NEXT age group (by the schedule's own ages), so the list stays short.
    ages = {row.code: row.age_from_years for row in default_schedule() if row.age_from_years is not None}
    dated = [u for u in upcoming if u.due_on is not None]
    by_age = [u for u in upcoming if u.due_on is None and u.code in ages]
    if by_age:
        nearest = min(ages[u.code] for u in by_age)
        by_age = [u for u in by_age if ages[u.code] == nearest]
    upcoming = sorted(dated, key=lambda u: u.due_on) + by_age

    unavailable, notes = [], list(status.notes)
    schedule_available = True
    if age is None:
        schedule_available = bool(pregnant)
        unavailable.append("Add your age in your profile to see age-based vaccine reminders.")
    elif age >= ADULT_AGE:
        schedule_available = pregnant
        unavailable.append(ADULT_UNAVAILABLE)
    if customs:
        notes.append(CUSTOM_NOTE)
    notes.append(UNVERIFIED_NOTE)
    return VaccineReminderReport(
        date=today, due=due, overdue=overdue, upcoming=upcoming, recorded_count=recorded,
        custom_records=[CustomRecord(vaccine=r.custom_name or "Custom vaccine", dose=r.custom_dose or "", given_on=r.given_on) for r in customs],
        schedule_available=schedule_available, unavailable=unavailable, notes=list(dict.fromkeys(notes)), source=status.source)

