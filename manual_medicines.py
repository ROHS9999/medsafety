"""Manual entry uses file-free parent records to preserve existing medicine foreign keys."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

import models
import product_lookup
from database import get_db
from deps import current_user
from ingredient_state import PATIENT
from schemas import MedicineIn, MedicineOut

router = APIRouter()


def upgrade_medicine_columns(engine):
    """Add fields without rewriting existing records, on SQLite and PostgreSQL."""
    with engine.begin() as connection:
        columns = {column["name"] for column in inspect(connection).get_columns("medicines")}
        additions = {
            "manual_entry": "BOOLEAN NOT NULL DEFAULT FALSE",
            "instructions": "VARCHAR",
            "stopped_on": "DATE",
            "salt_source": "VARCHAR",
        }
        for name, definition in additions.items():
            if name not in columns:
                connection.execute(text(f"ALTER TABLE medicines ADD COLUMN {name} {definition}"))


class ManualMedicineIn(MedicineIn):
    confirmed: bool = False


def validate_name(name):
    if name.strip().lower() in {"(unreadable)", "[unclear]", "not specified", "?"}:
        raise HTTPException(status_code=422, detail="Enter the medicine name from the label.")


@router.post("/medicines/manual", response_model=MedicineOut, status_code=201)
def create_manual_medicine(body: ManualMedicineIn, user=Depends(current_user), db: Session = Depends(get_db)):
    validate_name(body.name)
    data = body.model_dump(exclude={"confirmed"})
    # Missing dates stay missing. Only derive an end date from an explicit start and duration.
    if data["end_date"] is None and data["start_date"] and data["duration_days"]:
        data["end_date"] = data["start_date"] + timedelta(days=data["duration_days"] - 1)
    parent = models.Prescription(user_id=user.id, prescription_date=body.start_date or date.today(),
                                 notes="Manual medicine record", reading_status="none",
                                 list_confirmed=body.confirmed)
    try:
        db.add(parent)
        db.flush()
        if "salt_name" not in body.model_fields_set:
            data["salt_name"], data["salt_source"] = product_lookup.identify(db, body.name)
        else:
            data["salt_source"] = PATIENT if (body.salt_name or "").strip() else None      # typed by the person
        medicine = models.Medicine(user_id=user.id, prescription_id=parent.id,
                                   manual_entry=True, confirmed=body.confirmed, **data)
        if not body.confirmed and 'salt_name' not in body.model_fields_set:
            try:
                evidence=product_lookup.lookup(db,body.name,external=False)
                if evidence['status']=='exact' and evidence.get('identity_scope')=='exact_product':
                    # Discard only the brand guess just made for this new draft, never patient-entered data.
                    medicine.salt_name=medicine.salt_source=None
                    product_lookup.apply_product(medicine,evidence)
            except ValueError:
                pass
        db.add(medicine)
        db.commit()
    except Exception:
        db.rollback()
        raise
    db.refresh(medicine)
    return medicine


@router.get("/medicines", response_model=list[MedicineOut])
def list_medicines(user=Depends(current_user), db: Session = Depends(get_db)):
    """Include drafts and finished courses so manual records remain editable."""
    return db.query(models.Medicine).filter_by(user_id=user.id).order_by(models.Medicine.id.desc()).all()
