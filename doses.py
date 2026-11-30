
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import medstate
import models
import reminders
import schedule_ack
from reminders import CLOCK_TIME, SLOTS_4

GRACE_MINUTES = 120          # DESIGN CHOICE: a dose with a clock time becomes 'missed' this long after that time
MAX_DAYS_BACK = 30           # how far back the history and 'mark as taken' go
SLOT_LABEL = {"morning": "Morning", "afternoon": "Afternoon", "evening": "Evening", "night": "Night"}
DISCLAIMER = ("Made from the schedule saved in the app and the doses you mark as taken. Follow your doctor's "
              "prescription. It does not replace a doctor or pharmacist.")
CLOCK_NOTE = ("Times chosen by you are shown as chosen by you. They are not a doctor's instruction.")


class DoseError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code, self.message = status_code, message


# ---------------------------------------------------------------- output shapes

class Dose(BaseModel):
    key: str                                    # medicine_id|date|slot  (stable; used to avoid duplicate notifications)
    medicine_id: int
    name: str
    dose: Optional[str] = None                  # as saved; never filled in
    frequency: Optional[str] = None
    scheduled_date: date
    slot: str
    time: Optional[str] = None                  # 'HH:MM' only when a clock time exists
    label: str                                  # '08:00' or 'Morning'
    status: str                                 # taken / pending / missed
    taken_at: Optional[datetime] = None
    times_chosen_by_user: bool = False
    medicine_state: str = "active"              # active / stopped / completed (a stopped medicine keeps its old doses)


class DoseDay(BaseModel):
    date: date
    doses: list[Dose]
    taken: int = 0
    pending: int = 0
    missed: int = 0


class DoseReport(BaseModel):
    date: date
    days: list[DoseDay]                         # newest first; days[0] is the requested day
    plan_items: list[reminders.PlanItem]        # the same items as GET /reminders/today (scheduled / as_needed / needs_confirmation)
    grace_minutes: int = GRACE_MINUTES
    notes: list[str]
    disclaimer: str = DISCLAIMER


class TakeIn(BaseModel):
    medicine_id: int
    scheduled_date: date
    slot: str = Field(min_length=1, max_length=20)


class TimesIn(BaseModel):
    times: list[str] = Field(min_length=1, max_length=4)


class TimesOut(BaseModel):
    medicine_id: int
    times: list[str]
    chosen_by_user: bool = True
    note: str = CLOCK_NOTE


# ---------------------------------------------------------------- helpers

def _minutes(clock: str) -> int:
    return int(clock[:2]) * 60 + int(clock[3:])


def parse_at(text: Optional[str]) -> Optional[int]:
    """'14:30' -> minutes since midnight. None when not given. Raises DoseError for nonsense."""
    if text is None or text == "":
        return None
    if not CLOCK_TIME.fullmatch(text):
        raise DoseError(422, "The time must look like 14:30.")
    return _minutes(text)


def _on_course(m, day: date) -> bool:
    """Was the person meant to take this medicine on that day? (start, last day taken, never started)"""
    if medstate.never_taken(m):
        return False
    if m.start_date is not None and day < m.start_date:
        return False
    last = medstate.last_day_taken(m)
    return last is None or day <= last


def _status(day: date, slot: str, taken: bool, today: date, now_minutes: Optional[int]) -> str:
    if taken:
        return "taken"
    if day < today:
        return "missed"
    if day == today and CLOCK_TIME.fullmatch(slot) and now_minutes is not None:
        return "missed" if now_minutes > _minutes(slot) + GRACE_MINUTES else "pending"
    return "pending"


def _order(slot: str):
    if CLOCK_TIME.fullmatch(slot):
        return (0, _minutes(slot), slot)
    return (1, SLOTS_4.index(slot) if slot in SLOTS_4 else 9, slot)


def _confirmed(db: Session, user_id: int) -> list:
    return (db.query(models.Medicine)
            .filter(models.Medicine.user_id == user_id, models.Medicine.confirmed.is_(True))
            .order_by(models.Medicine.name, models.Medicine.id).all())


def _scheduled_slots(m, chosen_times: dict, day=None, acknowledgements=()) -> tuple:
    """(slots, chosen_by_user) for a medicine, or ([], False) when its saved details do not allow reminders."""
    ev = reminders.evaluate(m, chosen_times.get(m.id), ignore_duration_mismatch=m.stopped_on is not None,
                            acknowledged=schedule_ack.valid(m, chosen_times.get(m.id), day or date.today(), acknowledgements) is not None)
    if ev.status != "scheduled":
        return [], False
    return list(ev.slots), ev.chosen_by_user


def _tracking(db: Session, user_id: int) -> dict:
    return {r.medicine_id: r.tracked_from for r in db.query(models.DoseTracking).filter(models.DoseTracking.user_id == user_id)}


def _ensure_tracking(db: Session, user_id: int, medicines: list, chosen_times: dict, day: date, tracked: dict) -> None:
    """A medicine starts being tracked on the first day its schedule is complete and it is on course. Earlier days stay empty."""
    added = False
    acknowledgements = schedule_ack.rows_for(db, user_id)
    for m in medicines:
        if m.id in tracked:
            continue
        slots, _ = _scheduled_slots(m, chosen_times, day, acknowledgements)
        if slots and _on_course(m, day):
            db.add(models.DoseTracking(user_id=user_id, medicine_id=m.id, tracked_from=day))
            tracked[m.id] = day
            added = True
    if added:
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            tracked.update(_tracking(db, user_id))


def _day_doses(medicines: list, chosen_times: dict, logs: dict, day: date, today: date, now_minutes: Optional[int],
               tracked: dict, acknowledgements=()) -> list:
    out, seen = [], set()
    by_id = {m.id: m for m in medicines}
    for m in medicines:
        slots, chosen = _scheduled_slots(m, chosen_times, day, acknowledgements)
        if not slots or not _on_course(m, day) or m.id not in tracked or day < tracked[m.id]:
            continue
        for slot in slots:
            seen.add((m.id, slot))
            out.append(_make(m, day, slot, chosen, logs, today, now_minutes))
    for (medicine_id, log_day, slot), taken_at in logs.items():       # taken doses are history: they never disappear
        if log_day == day and (medicine_id, slot) not in seen and medicine_id in by_id:
            out.append(_make(by_id[medicine_id], day, slot, False, logs, today, now_minutes))
    out.sort(key=lambda d: (_order(d.slot), d.name.lower(), d.medicine_id))
    return out


def _make(m, day: date, slot: str, chosen: bool, logs: dict, today: date, now_minutes: Optional[int]) -> Dose:
    taken_at = logs.get((m.id, day, slot))
    clock = CLOCK_TIME.fullmatch(slot) is not None
    return Dose(key=f"{m.id}|{day}|{slot}", medicine_id=m.id, name=m.name, dose=m.dose, frequency=m.frequency,
                scheduled_date=day, slot=slot, time=slot if clock else None,
                label=slot if clock else SLOT_LABEL.get(slot, slot.title()),
                status=_status(day, slot, taken_at is not None, today, now_minutes), taken_at=taken_at,
                times_chosen_by_user=chosen, medicine_state=medstate.state_of(m, today))


def _logs(db: Session, user_id: int, first: date, last: date) -> dict:
    rows = (db.query(models.DoseLog)
            .filter(models.DoseLog.user_id == user_id, models.DoseLog.scheduled_date >= first,
                    models.DoseLog.scheduled_date <= last).all())
    return {(r.medicine_id, r.scheduled_date, r.slot): r.taken_at for r in rows}


# ---------------------------------------------------------------- the report

def build_report(db: Session, user_id: int, today: Optional[date] = None, now_minutes: Optional[int] = None,
                 days_back: int = 0) -> DoseReport:
    today = today or date.today()
    days_back = max(0, min(days_back, MAX_DAYS_BACK))
    medicines, chosen_times = _confirmed(db, user_id), reminders.user_times_by_medicine(db, user_id)
    first = today - timedelta(days=days_back)
    logs = _logs(db, user_id, first, today)
    tracked = _tracking(db, user_id)
    _ensure_tracking(db, user_id, medicines, chosen_times, today, tracked)
    acknowledgements = schedule_ack.rows_for(db, user_id)
    days = []
    for offset in range(days_back + 1):
        day = today - timedelta(days=offset)
        doses = _day_doses(medicines, chosen_times, logs, day, today, now_minutes, tracked, acknowledgements)
        days.append(DoseDay(date=day, doses=doses, taken=sum(d.status == "taken" for d in doses),
                            pending=sum(d.status == "pending" for d in doses), missed=sum(d.status == "missed" for d in doses)))
    notes = ["Doses are counted from the first day MedSafety had a complete schedule for the medicine. Earlier days are not counted as missed.",
             f"A dose with a clock time shows as Missed {GRACE_MINUTES // 60} hours after that time if it was not marked as taken.",
             "A dose with only a time of day (for example morning) has no clock time, so it stays Pending until the day ends."]
    if now_minutes is None:
        notes.append("The current time was not sent, so today's doses are all shown as Pending or Taken.")
    return DoseReport(date=today, days=days, plan_items=reminders.todays_plan(db, user_id, today).items, notes=notes)


# ---------------------------------------------------------------- mark as taken / undo

def _check_day(day: date) -> None:
    server_today = date.today()
    if day > server_today + timedelta(days=1):        # one day of slack for time zones: the person's today may be ahead of the server's
        raise DoseError(422, "You cannot mark a dose that is in the future.")
    if day < server_today - timedelta(days=MAX_DAYS_BACK + 1):
        raise DoseError(422, f"Doses older than {MAX_DAYS_BACK} days cannot be changed.")


def _expected_keys(db: Session, user_id: int, day: date) -> set:
    medicines, chosen_times = _confirmed(db, user_id), reminders.user_times_by_medicine(db, user_id)
    logs = _logs(db, user_id, day, day)
    tracked = _tracking(db, user_id)
    _ensure_tracking(db, user_id, medicines, chosen_times, day, tracked)       # acting on a dose starts tracking that day
    return {(d.medicine_id, d.slot) for d in _day_doses(medicines, chosen_times, logs, day, day, None, tracked, schedule_ack.rows_for(db, user_id))}


def take(db: Session, user_id: int, body: TakeIn, now: Optional[datetime] = None) -> None:
    """Save 'taken'. Safe to press twice. Only a dose that really is on the schedule can be marked."""
    _check_day(body.scheduled_date)
    slot = body.slot.strip().lower()
    if (body.medicine_id, slot) not in _expected_keys(db, user_id, body.scheduled_date):
        raise DoseError(404, "That dose is not on your schedule.")
    existing = (db.query(models.DoseLog)
                .filter_by(user_id=user_id, medicine_id=body.medicine_id, scheduled_date=body.scheduled_date, slot=slot).first())
    if existing:
        return
    db.add(models.DoseLog(user_id=user_id, medicine_id=body.medicine_id, scheduled_date=body.scheduled_date, slot=slot,
                          taken_at=(now or datetime.now(timezone.utc)).replace(tzinfo=None)))
    try:
        db.commit()
    except IntegrityError:                            # pressed twice at the same moment: already saved
        db.rollback()


def undo(db: Session, user_id: int, body: TakeIn) -> None:
    """For a press by mistake. Removes the 'taken' record; the dose goes back to Pending or Missed."""
    _check_day(body.scheduled_date)
    db.query(models.DoseLog).filter_by(user_id=user_id, medicine_id=body.medicine_id, scheduled_date=body.scheduled_date,
                                       slot=body.slot.strip().lower()).delete()
    db.commit()


def forget_medicines(db: Session, medicine_ids: list) -> None:
    """Called when a medicine is deleted for good. Does not commit; the caller does. NOT called for Stop or Complete."""
    if not medicine_ids:
        return
    db.query(schedule_ack.ScheduleAcknowledgement).filter(schedule_ack.ScheduleAcknowledgement.medicine_id.in_(medicine_ids)).delete(synchronize_session=False)
    db.query(models.DoseLog).filter(models.DoseLog.medicine_id.in_(medicine_ids)).delete(synchronize_session=False)
    db.query(models.MedicineTime).filter(models.MedicineTime.medicine_id.in_(medicine_ids)).delete(synchronize_session=False)
    db.query(models.DoseTracking).filter(models.DoseTracking.medicine_id.in_(medicine_ids)).delete(synchronize_session=False)


# ---------------------------------------------------------------- times chosen by the patient

def set_times(db: Session, medicine, times: list) -> TimesOut:
    if not medicine.confirmed:
        raise DoseError(409, "Confirm this medicine first. Medicines that are not confirmed are not tracked.")
    if not medstate.is_active(medicine):
        raise DoseError(409, "This medicine is stopped or finished, so its times cannot be changed.")
    info = reminders.parse_frequency(medicine.frequency)
    if not info.understood or info.as_needed or info.slots:
        raise DoseError(422, "You can only choose times when the saved frequency has no time, for example BD or 1-0-1.")
    cleaned = []
    for value in times:
        value = (value or "").strip()
        if not CLOCK_TIME.fullmatch(value):
            raise DoseError(422, "Each time must look like 08:00 (24-hour clock).")
        cleaned.append(value)
    if len(set(cleaned)) != len(cleaned):
        raise DoseError(422, "Each time must be different.")
    if len(cleaned) != info.times_per_day:
        raise DoseError(422, f"The saved frequency '{medicine.frequency}' means {info.times_per_day} dose(s) a day, "
                             f"so choose exactly {info.times_per_day} time(s).")
    cleaned.sort()
    row = db.query(models.MedicineTime).filter_by(medicine_id=medicine.id).first()
    if row:
        row.times = ",".join(cleaned)
    else:
        db.add(models.MedicineTime(user_id=medicine.user_id, medicine_id=medicine.id, times=",".join(cleaned)))
    db.commit()
    return TimesOut(medicine_id=medicine.id, times=cleaned)


def clear_times(db: Session, medicine) -> None:
    db.query(models.MedicineTime).filter_by(medicine_id=medicine.id, user_id=medicine.user_id).delete()
    db.commit()
