"""One definition of 'is the patient taking this medicine?', used by the safety check, reminders,
the medicine list, the emergency card and the summary.

States of a CONFIRMED medicine:
  active     not stopped, and the course has not ended (no end date = long-term, still active)
  stopped    the patient pressed 'Stop medicine' (medicines.stopped_on is set)
  completed  the course end date has passed
Medicines that are not confirmed have state 'unconfirmed'. They are never tracked or checked.

Stopped and completed medicines are NEVER deleted. They stay in the medical history.
The safety check still looks at them while they may be in the body (washout), see safety.active_entries.

'stopped_on' is the first day the patient no longer takes the medicine. The last day taken (end_date)
is the day before. A medicine stopped today is therefore stopped today, with no waiting until tomorrow.
"""
from datetime import date, timedelta
from typing import Optional

ACTIVE, STOPPED, COMPLETED, UNCONFIRMED = "active", "stopped", "completed", "unconfirmed"


class StateError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code, self.message = status_code, message


def planned_end(medicine) -> Optional[date]:
    """The last day of the course: the saved end date, else start + duration. None = no end known."""
    end = getattr(medicine, "end_date", None)
    if end is not None:
        return end
    start, days = getattr(medicine, "start_date", None), getattr(medicine, "duration_days", None)
    if start is not None and days:
        try:
            return start + timedelta(days=days - 1)
        except OverflowError:
            return None
    return None


def state_of(medicine, today: Optional[date] = None) -> str:
    today = today or date.today()
    if not getattr(medicine, "confirmed", True):
        return UNCONFIRMED
    stopped_on = getattr(medicine, "stopped_on", None)
    if stopped_on is not None and stopped_on <= today:
        return STOPPED
    end = planned_end(medicine)
    if end is not None and end < today:
        return COMPLETED
    return ACTIVE


def is_active(medicine, today: Optional[date] = None) -> bool:
    return state_of(medicine, today) == ACTIVE


def last_day_taken(medicine) -> Optional[date]:
    """Last day the medicine was (or is planned to be) taken. Used for the washout calculation."""
    stopped_on = getattr(medicine, "stopped_on", None)
    if stopped_on is not None:
        end = getattr(medicine, "end_date", None)
        return end if end is not None else stopped_on - timedelta(days=1)
    return planned_end(medicine)


def never_taken(medicine) -> bool:
    """Stopped on or before its own start date: it was never taken, so it is not recent exposure."""
    stopped_on, start = getattr(medicine, "stopped_on", None), getattr(medicine, "start_date", None)
    return stopped_on is not None and start is not None and start >= stopped_on


def stop(medicine, today: Optional[date] = None, on: Optional[date] = None) -> None:
    """Mark a medicine as stopped. Raises StateError with a plain message if that is not possible."""
    today = today or date.today()
    on = on or today
    current = state_of(medicine, today)
    if current == UNCONFIRMED:
        raise StateError(409, "Confirm this medicine first. Medicines that are not confirmed are not tracked.")
    if current == STOPPED:
        raise StateError(409, "This medicine is already stopped.")
    if current == COMPLETED:
        raise StateError(409, "This course has already finished, so there is nothing to stop.")
    if on > today:
        raise StateError(422, "The stop date cannot be in the future.")
    start = getattr(medicine, "start_date", None)
    if start is not None and on < start:
        raise StateError(422, "The stop date cannot be before the start date.")
    medicine.stopped_on = on
    last = on - timedelta(days=1)
    medicine.end_date = max(last, start) if start is not None else last


def resume(medicine) -> None:
    """Undo a stop (for a mistake). The course end goes back to what the start date and duration say."""
    if getattr(medicine, "stopped_on", None) is None:
        raise StateError(409, "This medicine is not stopped.")
    medicine.stopped_on = None
    start, days = medicine.start_date, medicine.duration_days
    medicine.end_date = start + timedelta(days=days - 1) if start is not None and days else None
