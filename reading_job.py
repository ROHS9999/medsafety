from google.genai import errors
from pydantic import ValidationError


import os
from datetime import timedelta
from collections import Counter
from sqlalchemy import func
from reading_limit import utc_now

import brands
import product_lookup
import models
import photos
from logsafe import describe_error
from checker import check_prescription
from database import SessionLocal
from reader import read_prescription

MAX_MEDICINES = 30
DEFAULT_TIMEOUT_MINUTES = 12  # change with READING_TIMEOUT_MINUTES in .env
TIMEOUT_MESSAGE = "Reading took too long and was stopped. Press Read again, or add the medicines by hand."

# The tests replace this with a pretend reader, so no test calls Google.
read_with_ai = read_prescription


def clip(text, limit):
    """Cut very long text, so one bad answer cannot fill the database."""
    return text[:limit] if text else text


def friendly_error(error: Exception) -> str:
    """A short message that is safe to show. It never shows file paths or Google's raw reply."""
    if isinstance(error, errors.APIError):
        if error.code == 429:
            return "Google's free reading limit was reached. Try again later."
        if error.code in (500, 503, 504):
            return "Google was too busy to read this. Try again in a few minutes."
        return "Google could not read this file."
    if isinstance(error, ValidationError):
        return "The reading came back in a wrong shape. Try again."
    if isinstance(error, ValueError):
        return "This file cannot be read. Use a JPG, PNG or PDF under 10 MB."
    return "The prescription could not be read. Try again."


def save_reading(db, prescription, checked):
    # Remove an earlier reading that nobody confirmed yet.
    # Medicines the person typed or confirmed are never touched.
    db.query(models.Medicine).filter(
        models.Medicine.prescription_id == prescription.id,
        models.Medicine.confirmed.is_(False),
    ).delete()

    confirmed_lines = Counter(
        line for (line,) in db.query(models.Medicine.written_text).filter_by(
            prescription_id=prescription.id, confirmed=True
        ) if line
    )
    matcher = brands.matcher_for(db)
    for med in checked.medicines[:MAX_MEDICINES]:
        if confirmed_lines[med.written_text]:
            confirmed_lines[med.written_text] -= 1
            continue
        if getattr(checked, 'extraction_version', None) == 'smart-v1':
            from smart_autofill import prepare
            data = prepare(med, matcher)
            data['name'] = clip(data['name'], 200) or '(unreadable)'
            draft = models.Medicine(user_id=prescription.user_id, prescription_id=prescription.id, **data)
            # Local official rows and fresh public product cache only: background reading never opens a new external query.
            from smart_autofill import metadata
            if 'name' not in metadata(draft).get('review_fields', []):
                try:
                    evidence = product_lookup.lookup(db, draft.name, external=False)
                    product_lookup.apply_product(draft, evidence)
                except ValueError:
                    pass  # Long or non-product text remains for patient review, never sent externally.
            db.add(draft)
            continue
        name = clip(med.name, 200) or "(unreadable)"
        # Only a sure match (brand row or ingredient name) is saved; a guess is never saved. The person checks it on screen.
        salt, salt_source = product_lookup.identify(db, name)
        if salt is None and getattr(med, "match_name", None):
            salt, salt_source = product_lookup.identify(db, med.match_name)
        db.add(
            models.Medicine(
                user_id=prescription.user_id,
                prescription_id=prescription.id,
                name=name,
                # salt_name=matcher.exact_salt(name),     # only a sure match is saved; the person checks it on screen
                salt_name=salt,
                salt_source=salt_source,
                strength=clip(med.strength, 200),
                dose=clip(med.dose, 200),
                frequency=clip(med.frequency, 200),
                duration_text=clip(med.duration, 200),
                written_text=med.written_text,
                unclear=med.unclear,
                problems_text=clip("\n".join(med.problems), 1000) or None,
                confirmed=False,
            )
        )

    prescription.date_as_written = clip(checked.prescription_date, 100)
    prescription.doctor_as_written = clip(checked.doctor_name, 200)
    prescription.reading_status = "ready"
    prescription.reading_error = None
    prescription.list_confirmed = False
    warnings = list(checked.warnings)
    if len(checked.medicines) > MAX_MEDICINES:
        warnings.append(f"Only the first {MAX_MEDICINES} lines were imported. Add the remaining medicines before confirming.")
    prescription.reading_note = " ".join(warnings) or None
    db.commit()


def claim_result(db, prescription_id, attempt):
    latest = db.query(func.max(models.ReadingAttempt.id)).filter_by(prescription_id=prescription_id).scalar_subquery()
    return db.query(models.Prescription).filter(
        models.Prescription.id == prescription_id,
        models.Prescription.reading_status == "reading",
        latest == attempt,
    ).update({"reading_status": "reading"}, synchronize_session=False)


def read_in_background(prescription_id: int, attempt=None):
    """Runs after the upload has already been answered. Reading can take a minute or more."""
    db = SessionLocal()
    try:
        prescription = db.get(models.Prescription, prescription_id)
        if prescription is None or not prescription.file_path:
            return
        if attempt is None:
            attempt = latest_attempt(db, prescription_id)
        try:
            # checked = check_prescription(read_with_ai(prescription.file_path))

            with photos.local_copy(db, prescription.file_path) as path:
                checked = check_prescription(read_with_ai(path))

            db.rollback()
            if claim_result(db, prescription_id, attempt):
                save_reading(db, prescription, checked)
        except Exception as error:
            # print(f"[reading] prescription {prescription_id} failed: {error!r}")
            print(
                f"[reading] prescription {prescription_id} failed: {describe_error(error)}"
            )
            db.rollback()
            if not claim_result(db, prescription_id, attempt):
                return
            prescription = db.get(models.Prescription, prescription_id)
            prescription.reading_status = "failed"
            prescription.reading_error = friendly_error(error)
            db.commit()
    finally:
        db.close()


def reading_timeout_minutes() -> int:
    try:
        value = int(os.getenv("READING_TIMEOUT_MINUTES", str(DEFAULT_TIMEOUT_MINUTES)))
    except ValueError:
        return DEFAULT_TIMEOUT_MINUTES
    return value if value >= 1 else DEFAULT_TIMEOUT_MINUTES


def expire_stale_readings(db, user_id: int) -> None:
    """If the server slept or restarted, a reading would stay 'reading' for ever. Mark old ones failed."""
    cutoff = utc_now() - timedelta(minutes=reading_timeout_minutes())
    latest_start = (
        db.query(func.max(models.ReadingAttempt.started_at))
        .filter(models.ReadingAttempt.prescription_id == models.Prescription.id)
        .correlate(models.Prescription)
        .scalar_subquery()
    )
    expired = db.query(models.Prescription).filter(
        models.Prescription.user_id == user_id,
        models.Prescription.reading_status == "reading",
        latest_start < cutoff,
    ).update({"reading_status": "failed", "reading_error": TIMEOUT_MESSAGE}, synchronize_session=False)
    if expired:
        db.commit()


def latest_attempt(db, prescription_id):
    return db.query(func.max(models.ReadingAttempt.id)).filter_by(prescription_id=prescription_id).scalar()


def schedule_reading(background_tasks, prescription_id: int):
    with SessionLocal() as db:
        attempt = latest_attempt(db, prescription_id)
    background_tasks.add_task(read_in_background, prescription_id, attempt)
