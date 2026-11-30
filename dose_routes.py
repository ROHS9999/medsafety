"""Part 5 routes, kept in their own file so main.py only needs ONE line:  app.include_router(dose_routes.router)

  GET    /doses                    today's doses (and earlier days) as Taken / Pending / Missed, plus the plan items
  POST   /doses/take               'Mark as taken' (safe to press twice)
  POST   /doses/undo               take it back (pressed by mistake)
  PUT    /medicines/{id}/times     the patient chooses clock times for a count-only frequency (BD, 1-0-1 ...)
  DELETE /medicines/{id}/times     remove the chosen times
  GET    /vaccines/reminders       due / overdue / upcoming vaccine doses, adult schedule marked unavailable
"""
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

import doses
import models
from database import get_db
from deps import current_user
from vaccine_reminders import VaccineReminderReport, build_vaccine_reminders

router = APIRouter()


def _fail(problem: doses.DoseError):
    raise HTTPException(status_code=problem.status_code, detail=problem.message)


def _medicine(db: Session, user: models.User, medicine_id: int):
    row = db.query(models.Medicine).filter(models.Medicine.id == medicine_id, models.Medicine.user_id == user.id).first()
    if row is None:
        raise HTTPException(status_code=404, detail="Medicine not found")
    return row


@router.get("/doses", response_model=doses.DoseReport)
def get_doses(on_date: Optional[date] = None, at: Optional[str] = None, days_back: int = Query(0, ge=0, le=doses.MAX_DAYS_BACK),
              user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """on_date and at (HH:MM) are the person's own local day and time, sent by the app, so Missed is judged on their clock."""
    try:
        now_minutes = doses.parse_at(at)
    except doses.DoseError as problem:
        _fail(problem)
    return doses.build_report(db, user.id, on_date, now_minutes, days_back)


@router.post("/doses/take", status_code=204)
def take_dose(body: doses.TakeIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        doses.take(db, user.id, body)
    except doses.DoseError as problem:
        _fail(problem)


@router.post("/doses/undo", status_code=204)
def undo_dose(body: doses.TakeIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        doses.undo(db, user.id, body)
    except doses.DoseError as problem:
        _fail(problem)


@router.put("/medicines/{medicine_id}/times", response_model=doses.TimesOut)
def choose_times(medicine_id: int, body: doses.TimesIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return doses.set_times(db, _medicine(db, user, medicine_id), body.times)
    except doses.DoseError as problem:
        _fail(problem)


@router.delete("/medicines/{medicine_id}/times", status_code=204)
def remove_times(medicine_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    doses.clear_times(db, _medicine(db, user, medicine_id))


@router.get("/vaccines/reminders", response_model=VaccineReminderReport)
def vaccine_reminders(on_date: Optional[date] = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return build_vaccine_reminders(db, user.id, on_date)
