"""Brick 35: consent for AI features, and 'delete my data'."""
import os
import shutil
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

import models
from auth_identity import AccountIdentity
from smart_models import ScheduleAcknowledgement

CONSENT_VERSION = "2026-11-v1"      # change it when the text changes, so everyone is asked again
CONSENT_TEXT = (
    "MedSafety helps you check your medicines. It is decision support. It does not replace your doctor or pharmacist.\n\n"
    "If you allow AI reading and AI explanations:\n"
    "1. When you upload a prescription, the photo is sent to Google's Gemini service so it can read the medicines. "
    "The photo may show personal details written on the prescription, such as your name or your doctor's name.\n"
    "2. To explain warnings in simple words, the names of your medicines, allergies and illnesses may be sent to Gemini. "
    "Your name and email are not sent.\n"
    "3. On Google's free plan, Google may use what it receives to improve its products. "
    "Do not upload a prescription if you do not want this.\n\n"
    "You can withdraw this consent at any time. Without it, the app does not use AI: you can still type your medicines "
    "and get the safety check with the standard messages. You can also delete all your data at any time."
)


def consent_required() -> bool:
    """On by default. Only a test or a local demo should switch it off (CONSENT_REQUIRED=0)."""
    return os.getenv("CONSENT_REQUIRED", "1").strip().lower() not in ("0", "false", "no", "off")


class ConsentStatus(BaseModel):
    version: str
    text: str
    accepted: bool
    accepted_at: Optional[datetime] = None


class ConsentIn(BaseModel):
    accept: bool
    version: str          # the version of the text the person saw


def latest_consent(db: Session, user_id: int):
    return (
        db.query(models.Consent)
        .filter(models.Consent.user_id == user_id, models.Consent.version == CONSENT_VERSION)
        .order_by(models.Consent.id.desc())
        .first()
    )


def has_consent(db: Session, user_id: int) -> bool:
    return (not consent_required()) or latest_consent(db, user_id) is not None


def require_consent(db: Session, user_id: int) -> None:
    if not has_consent(db, user_id):
        raise HTTPException(
            status_code=403,
            detail="Please accept the AI consent first (GET /consent, then POST /consent). "
                   "Without it you can still add medicines by hand.")


def consent_status(db: Session, user_id: int) -> ConsentStatus:
    row = latest_consent(db, user_id)
    return ConsentStatus(version=CONSENT_VERSION, text=CONSENT_TEXT, accepted=row is not None,
                         accepted_at=row.accepted_at if row else None)


def give_consent(db: Session, user_id: int, body: ConsentIn) -> ConsentStatus:
    if not body.accept:
        raise HTTPException(status_code=400, detail="To withdraw consent, use DELETE /consent")
    if body.version != CONSENT_VERSION:
        raise HTTPException(status_code=409, detail="The consent text has changed. Load GET /consent again.")
    if latest_consent(db, user_id) is None:
        db.add(models.Consent(user_id=user_id, version=CONSENT_VERSION, accepted_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.commit()
    return consent_status(db, user_id)


def withdraw_consent(db: Session, user_id: int) -> None:
    db.query(models.Consent).filter(models.Consent.user_id == user_id).delete(synchronize_session=False)
    db.commit()


class DeleteIn(BaseModel):
    password: str         # the password is asked again, so a stolen token alone cannot delete an account


class DeleteResult(BaseModel):
    deleted: bool
    removed: dict[str, int]       # how many rows were removed from each table


# Children first, so a database that checks links (PostgreSQL) does not complain.
DELETE_ORDER = [
    ("account_identities", AccountIdentity),
    ("medicines", models.Medicine),
    ("prescriptions", models.Prescription),
    ("doctors", models.Doctor),
    ("conditions", models.Condition),
    ("allergies", models.Allergy),
    ("lab_results", models.LabResult),
    ("profiles", models.Profile),
    ("patient_answers", models.PatientAnswer),
    ("reading_attempts", models.ReadingAttempt),
    ("consents", models.Consent),
    ("emergency_contacts", models.EmergencyContact),
    ("vaccinations", models.Vaccination),
    ("stored_files", models.StoredFile),
    ("dose_logs", models.DoseLog),
    ("medicine_times", models.MedicineTime),
    ("dose_tracking", models.DoseTracking),
]


def delete_everything(db: Session, user: models.User, upload_dir: str) -> dict:
    """Removes the person and everything we hold about them: all rows and all uploaded photos."""
    user_id = user.id
    files = [p.file_path for p in db.query(models.Prescription).filter(models.Prescription.user_id == user_id)
             if p.file_path]
    removed = {"schedule_acknowledgements": db.query(ScheduleAcknowledgement).filter_by(user_id=user_id).delete(synchronize_session=False)}
    for label, model in DELETE_ORDER:
        removed[label] = db.query(model).filter(model.user_id == user_id).delete(synchronize_session=False)
    db.query(models.User).filter(models.User.id == user_id).delete(synchronize_session=False)
    db.commit()
    # The photos go only after the database change succeeded.
    for path in files:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
    shutil.rmtree(os.path.join(upload_dir, str(user_id)), ignore_errors=True)
    return removed
