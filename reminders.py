"""Brick 34: reminders. The backend only SAYS what is coming up; the phone screen decides how to alert the person.
Nothing here is sent to any AI.

- GET /reminders        recorded schedules, incomplete schedules, course endings, confirmation, questions and vaccines
- GET /reminders/today  today's medicine plan, read from the frequency the doctor wrote (1-0-1, OD, BD ...)

Only explicit supported timing is used for scheduled items. Daily counts without timing require confirmation.
"""
import re
from datetime import date, timedelta
from typing import Optional

from pydantic import BaseModel
from sqlalchemy import or_
from sqlalchemy.orm import Session

import medstate
import models
from questions import questions_for_user
from vaccines import build_vaccine_status

Day = date            # the models below have fields called "date", which would hide the type
COURSE_ENDING_DAYS = 3                       # DESIGN CHOICE: warn this many days before a course ends
DISCLAIMER = "Made from what is saved in the app. Follow your doctor's prescription. It does not replace a doctor or pharmacist."
SLOTS_4 = ("morning", "afternoon", "evening", "night")
AS_NEEDED = r"\b(?:sos|prn|as needed|if needed|when required|when needed)\b"
DASHES = str.maketrans({"\u2013": "-", "\u2014": "-", "\u2012": "-", "\u2212": "-"})


class FrequencyInfo(BaseModel):
    times_per_day: Optional[int] = None
    slots: list[str] = []
    as_needed: bool = False
    understood: bool = False


def parse_frequency(text: Optional[str]) -> FrequencyInfo:
    """Only supported, complete expressions are understood. No clock times are guessed."""
    lowered = " ".join((text or "").lower().translate(DASHES).split()).strip()
    lowered = re.sub(r"\s+(?:after|before|with)\s+(?:food|meals?|breakfast|dinner)$", "", lowered)
    if re.fullmatch(AS_NEEDED, lowered):
        return FrequencyInfo(as_needed=True, understood=True)
    paired = re.fullmatch(r'(.+?)\s*\((od|qd|bd|bid|tds|tid|qid)\)', lowered)
    if paired:
        left, right = parse_frequency(paired[1]), parse_frequency(paired[2])
        return left if left.understood and not left.slots and left.times_per_day == right.times_per_day else FrequencyInfo()
    pattern = re.fullmatch(r"(\d)\s*-\s*(\d)\s*-\s*(\d)(?:\s*-\s*(\d))?", lowered)
    if pattern:
        counts = [int(value) for value in pattern.groups() if value is not None]
        administrations = sum(value > 0 for value in counts)
        return FrequencyInfo(times_per_day=administrations, understood=True) if administrations else FrequencyInfo()
    named = re.fullmatch(r"(?:in the |at )?(morning|afternoon|evening|night|bedtime)(?:(?:\s+and\s+|,\s*)(morning|afternoon|evening|night|bedtime))*", lowered)
    if named:
        slots = list(dict.fromkeys("night" if value == "bedtime" else value
                                  for value in re.findall(r"morning|afternoon|evening|night|bedtime", lowered)))
        return FrequencyInfo(times_per_day=len(slots), slots=slots, understood=True)
    if re.fullmatch(r"(?:at )?(?:[01]\d|2[0-3]):[0-5]\d(?:(?:\s+and\s+|,\s*)(?:[01]\d|2[0-3]):[0-5]\d)*", lowered):
        slots = sorted(set(re.findall(r"\d{2}:\d{2}", lowered)))
        return FrequencyInfo(times_per_day=len(slots), slots=slots, understood=True)
    if re.fullmatch(r"(?:1\s+)?(?:hs)", lowered):
        return FrequencyInfo(times_per_day=1, slots=["night"], understood=True)
    daily = [
        (r"(?:1\s+)?(?:od|qd)|once(?: daily| a day)", 1),
        (r"(?:1\s+)?(?:bd|bid)|twice(?: daily| a day)", 2),
        (r"(?:1\s+)?(?:tds|tid)|(?:thrice|three times)(?: daily| a day)", 3),
        (r"(?:1\s+)?qid|four times(?: daily| a day)", 4),
    ]
    for expression, times in daily:
        if re.fullmatch(expression, lowered):
            return FrequencyInfo(times_per_day=times, understood=True)
    return FrequencyInfo()


def course_end(medicine):
    return medstate.planned_end(medicine)


def running_medicines(db: Session, user_id: int, today: date) -> list:
    """Keep incomplete confirmed records visible, but exclude future, finished and STOPPED courses."""
    candidates = (db.query(models.Medicine)
                  .filter(models.Medicine.user_id == user_id, models.Medicine.confirmed.is_(True),
                          or_(models.Medicine.start_date.is_(None), models.Medicine.start_date <= today))
                  .order_by(models.Medicine.name, models.Medicine.id).all())
    return [medicine for medicine in candidates if medstate.is_active(medicine, today)]


# ---------------------------------------------------------------- today's plan

class PlanItem(BaseModel):
    medicine_id: int
    name: str
    salt_name: Optional[str] = None
    dose: Optional[str] = None
    frequency: Optional[str] = None             # as written
    times_per_day: Optional[int] = None
    slots: list[str] = []
    as_needed: bool = False
    ends_on: Optional[Day] = None
    note: Optional[str] = None
    duration_text: Optional[str] = None
    starts_on: Optional[Day] = None
    schedule_status: str = "needs_confirmation"
    schedule_issues: list[str] = []
    times_chosen_by_user: bool = False          # Part 5: the clock times were picked by the patient, not read from the prescription
    end_date_note: Optional[str] = None
    acknowledgement_review_on: Optional[Day] = None
    can_acknowledge_ongoing: bool = False
    times_per_day_needed: Optional[int] = None  # Part 5: how many times the patient may choose (only for a count-only frequency)


class TodayPlan(BaseModel):
    date: Day
    items: list[PlanItem]
    by_slot: dict[str, list[str]]               # explicit saved day periods or clock times -> medicine names
    no_fixed_time: list[str]                    # taken a number of times a day, but no time of day written
    not_clear: list[str]                        # confirmed medicines with incomplete scheduling information
    as_needed: list[str]
    disclaimer: str = DISCLAIMER


class Evaluation(BaseModel):
    """What the saved details of ONE medicine allow. One place decides this for the plan and for dose tracking."""
    info: FrequencyInfo
    issues: list[str]
    status: str                                 # scheduled / as_needed / needs_confirmation
    slots: list[str]
    end: Optional[Day] = None
    chosen_by_user: bool = False
    can_choose_times: bool = False              # count-only frequency (OD, BD, 1-0-1 ...): the patient may pick the times


CLOCK_TIME = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")


def user_times_by_medicine(db: Session, user_id: int) -> dict:
    rows = db.query(models.MedicineTime).filter(models.MedicineTime.user_id == user_id).all()
    return {row.medicine_id: [t for t in row.times.split(",") if CLOCK_TIME.fullmatch(t)] for row in rows}


def evaluate(m, chosen_times=None, ignore_duration_mismatch: bool = False, acknowledged: bool = False) -> Evaluation:
    """Never invents anything. A count such as BD gets clock times ONLY if the patient chose them (chosen_times)."""
    info = parse_frequency(m.frequency)
    count_only = info.understood and not info.as_needed and not info.slots
    chosen = False
    mismatch = False
    if count_only and chosen_times:
        if info.times_per_day == len(chosen_times):
            info = FrequencyInfo(times_per_day=info.times_per_day, slots=sorted(chosen_times), understood=True)
            chosen = True
        else:
            mismatch = True
    end = course_end(m)
    issues = []
    if not m.start_date:
        issues.append("Start date is not specified.")
    ongoing = (m.duration_text or "").strip().lower() in {"continue", "ongoing", "long term", "long-term"}
    if end is None and not ongoing and not acknowledged:
        issues.append("Duration or end date needs confirmation.")
    if m.start_date and end and end < m.start_date:
        issues.append("The end date is before the start date.")
    if (not ignore_duration_mismatch and m.start_date and m.end_date and m.duration_days and
            (m.end_date - m.start_date).days + 1 != m.duration_days):
        issues.append("Duration and dates do not match.")
    if not (m.dose or "").strip():
        issues.append("Dose is not specified.")
    if not info.understood:
        issues.append("The frequency is missing or not clear.")
    elif not info.as_needed and not info.slots:
        issues.append("Frequency is recorded, but medicine timing needs confirmation.")
    if mismatch:
        issues.append("The times you chose no longer match the frequency. Choose them again.")
    if m.unclear:
        issues.append("The medicine details still need review.")
    status = "needs_confirmation" if issues else "as_needed" if info.as_needed else "scheduled"
    return Evaluation(info=info, issues=issues, status=status, slots=info.slots if status == "scheduled" else [], end=end,
                      chosen_by_user=chosen and status == "scheduled", can_choose_times=count_only)


def todays_plan(db: Session, user_id: int, today: Optional[date] = None) -> TodayPlan:
    today = today or date.today()
    items, by_slot, no_fixed, not_clear, as_needed = [], {}, [], [], []
    chosen_times = user_times_by_medicine(db, user_id)
    import schedule_ack
    acknowledgements = schedule_ack.rows_for(db, user_id)
    for m in running_medicines(db, user_id, today):
        ack = schedule_ack.valid(m, chosen_times.get(m.id), today, acknowledgements)
        ev = evaluate(m, chosen_times.get(m.id), acknowledged=ack is not None)
        info, issues, status, slots, end = ev.info, ev.issues, ev.status, ev.slots, ev.end
        if issues:
            not_clear.append(m.name)
            if info.understood and not info.slots and not info.as_needed:
                no_fixed.append(m.name)
        elif info.as_needed:
            as_needed.append(m.name)
        else:
            for slot in slots:
                by_slot.setdefault(slot, []).append(m.name)
        note = "Schedule needs confirmation. " + " ".join(issues) if issues else (
            "As needed, according to your saved instructions. No fixed reminder time." if info.as_needed else None)
        items.append(PlanItem(medicine_id=m.id, name=m.name, salt_name=m.salt_name, dose=m.dose,
                              frequency=m.frequency, times_per_day=info.times_per_day,
                              slots=slots, as_needed=info.as_needed, ends_on=end, starts_on=m.start_date,
                              duration_text=m.duration_text,
                              note=note, schedule_status=status, schedule_issues=issues,
                              end_date_note=schedule_ack.END_NOTE if end is None else None,
                              acknowledgement_review_on=ack.review_on if ack else None,
                              can_acknowledge_ongoing=(end is None and not ack and schedule_ack.clear_dose(m) and
                                  issues == ['Duration or end date needs confirmation.']),
                              times_chosen_by_user=ev.chosen_by_user,
                              times_per_day_needed=info.times_per_day if ev.can_choose_times else None))
    ordered = {slot: by_slot[slot] for slot in sorted(by_slot, key=lambda slot: (
        SLOTS_4.index(slot) if slot in SLOTS_4 else -1, slot))}
    return TodayPlan(date=today, items=items, by_slot=ordered, no_fixed_time=no_fixed,
                     not_clear=not_clear, as_needed=as_needed)


# ---------------------------------------------------------------- things that need attention

class Reminder(BaseModel):
    kind: str                       # course_ending, medicine_schedule, schedule_needs_confirmation, not_confirmed, questions, vaccine
    title: str
    detail: str
    date: Optional[Day] = None
    ref_id: Optional[int] = None


def build_reminders(db: Session, user_id: int, today: Optional[date] = None) -> list:
    today = today or date.today()
    found = []
    last_day = today + timedelta(days=COURSE_ENDING_DAYS)
    plan = todays_plan(db, user_id, today)
    ending = [item for item in plan.items if item.ends_on is not None and item.ends_on <= last_day]
    for m in sorted(ending, key=lambda item: (item.ends_on, item.medicine_id)):
        left = (m.ends_on - today).days
        when = "today" if left == 0 else f"in {left} day(s)"
        found.append(Reminder(kind="course_ending", title=f"{m.name}: the course ends {when}", date=m.ends_on, ref_id=m.medicine_id,
                              detail="If you still need it, ask your doctor. Do not extend a course on your own."))
    for item in plan.items:
        if item.schedule_status == "scheduled":
            found.append(Reminder(kind="medicine_schedule", title=f"{item.name}: today's recorded schedule",
                                  detail=f"Timing as recorded: {', '.join(item.slots)}. Dose as recorded: {item.dose}. Frequency: {item.frequency}.",
                                  date=today, ref_id=item.medicine_id))
        elif item.schedule_status == "needs_confirmation":
            found.append(Reminder(kind="schedule_needs_confirmation",
                                  title=f"{item.name}: Schedule needs confirmation",
                                  detail=" ".join(item.schedule_issues), ref_id=item.medicine_id))
    waiting = db.query(models.Medicine).filter(models.Medicine.user_id == user_id, models.Medicine.confirmed.is_(False)).count()
    if waiting:
        found.append(Reminder(kind="not_confirmed", title=f"{waiting} medicine(s) are waiting for you to confirm",
                              detail="Medicines that are not confirmed are not used in the safety check."))
    open_questions = questions_for_user(db, user_id, today)
    if open_questions:
        found.append(Reminder(kind="questions", title=f"{len(open_questions)} follow-up question(s) are waiting",
                              detail="Your answers make the safety check more complete. See GET /questions."))
    for item in build_vaccine_status(db, user_id, today).items:
        if item.status == "due":
            found.append(Reminder(kind="vaccine", title=f"{item.vaccine} ({item.dose}) is due", detail=item.detail,
                                  date=item.due_on))
    return found
