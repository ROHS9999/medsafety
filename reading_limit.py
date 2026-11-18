"""Brick 30: a daily limit on prescription reading.

Why: reading a photo calls Gemini, and the free plan has a daily quota. If one person (or a bug) uses it all,
nobody can read anything. So we count every reading we start and stop when a limit is reached.

Two limits, both counted per UTC day (the day changes at 00:00 UTC, which is 05:30 in India):
  READS_PER_USER_PER_DAY   readings one person may start per day   (default 10)
  READS_PER_DAY_TOTAL      readings the whole app may start per day (default 100)
Change them in .env. These defaults are our design choice: check them against the quota shown in your
Google AI Studio account (verify). A value of 0 switches reading off completely.

Reading that is blocked does not lose anything: the person can still add medicines by hand.
The counts live in the database (table reading_attempts), so they survive a server restart.
Note: two requests at the very same moment could both pass the check. With a few users this does not matter.
"""
import os
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

import models

DEFAULT_PER_USER = 10
DEFAULT_TOTAL = 100


def limit_from_env(name: str, default: int) -> int:
    """The number in .env, or the default if it is missing, not a number, or negative."""
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value >= 0 else default


def per_user_limit() -> int:
    return limit_from_env("READS_PER_USER_PER_DAY", DEFAULT_PER_USER)


def total_limit() -> int:
    return limit_from_env("READS_PER_DAY_TOTAL", DEFAULT_TOTAL)


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def start_of_day(now: datetime) -> datetime:
    return now.replace(hour=0, minute=0, second=0, microsecond=0)


def count_today(db: Session, now: datetime, user_id: Optional[int] = None) -> int:
    query = db.query(models.ReadingAttempt).filter(models.ReadingAttempt.started_at >= start_of_day(now))
    if user_id is not None:
        query = query.filter(models.ReadingAttempt.user_id == user_id)
    return query.count()


class LimitReached(Exception):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def reserve_read(db: Session, user_id: int, prescription_id: int, now: Optional[datetime] = None) -> None:
    """Counts one reading, or raises LimitReached. Call it just before a reading is started.
    A reading that fails still counts, because Google counted it too."""
    now = now or utc_now()
    user_limit = per_user_limit()
    if count_today(db, now, user_id) >= user_limit:
        raise LimitReached(f"Reading limit reached: {user_limit} prescription(s) per day. "
                           "Add the medicines by hand, or try again tomorrow.")
    if count_today(db, now) >= total_limit():
        raise LimitReached("The app has reached its reading limit for today. "
                           "Add the medicines by hand, or try again tomorrow.")
    db.add(models.ReadingAttempt(user_id=user_id, prescription_id=prescription_id, started_at=now))
    db.commit()


class ReadingUsage(BaseModel):
    used_today: int
    limit_per_day: int
    remaining: int            # how many more readings this person can start today
    resets_at: datetime       # when the count starts again (UTC)


def usage_for(db: Session, user_id: int, now: Optional[datetime] = None) -> ReadingUsage:
    now = now or utc_now()
    used = count_today(db, now, user_id)
    left_for_person = per_user_limit() - used
    left_for_app = total_limit() - count_today(db, now)
    return ReadingUsage(
        used_today=used, limit_per_day=per_user_limit(),
        remaining=max(0, min(left_for_person, left_for_app)),
        resets_at=start_of_day(now) + timedelta(days=1))
