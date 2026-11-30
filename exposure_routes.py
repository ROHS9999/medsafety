"""Read-only authenticated exposure calculation. No patient ID or AI call in the API."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import models
from daily_exposure import DailyExposureReport, build_daily_exposure
from database import get_db
from deps import current_user

router = APIRouter()


@router.get("/safety/daily-exposure", response_model=DailyExposureReport)
def daily_exposure(on_date: Optional[date] = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Use the client's local assessment date, as reminder routes do; default is server today.

    Evaluates currently saved instructions on that date, not historical consumed exposure.
    """
    return build_daily_exposure(db, user.id, on_date)
