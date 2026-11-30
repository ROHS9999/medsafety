"""Brick 34: the emergency card. One short page a helper or a doctor can read fast: who the person is, allergies,
long-term or ongoing illnesses, medicines now, doctors and emergency contacts. Made by plain code from the person's own data (no AI).

Safety wording: an empty list means 'nothing recorded', never 'no allergies' or 'no illness'. The card says so.
Short-term illnesses that are over are left out (the same rule as the safety check).
"""
import re
from datetime import date
from typing import Optional

from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

import models
from reminders import running_medicines
from safety import egfr_of, split_conditions

MAX_CONTACTS = 5                       # DESIGN CHOICE
DISCLAIMER = ("Made from what the person entered in the app. It may be incomplete or out of date. "
              "It does not replace a doctor, a pharmacist or a medical ID.")
NOTHING = "none recorded"


class ContactIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    relation: Optional[str] = Field(default=None, max_length=50)
    phone: str = Field(min_length=6, max_length=20)

    @field_validator("name", "relation", "phone", mode="before")
    @classmethod
    def trim(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("phone")
    @classmethod
    def phone_looks_right(cls, value):
        if not re.fullmatch(r"\+?[0-9(][0-9 ()\-]{4,18}[0-9]", value):
            raise ValueError("The phone number may only have digits, spaces, brackets and dashes (a + may start it).")
        return value


class ContactOut(ContactIn):
    id: int


class ContactError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code, self.message = status_code, message


def add_contact(db: Session, user_id: int, body: ContactIn) -> models.EmergencyContact:
    if db.query(models.EmergencyContact).filter(models.EmergencyContact.user_id == user_id).count() >= MAX_CONTACTS:
        raise ContactError(409, f"You can save up to {MAX_CONTACTS} emergency contacts. Delete one first.")
    row = models.EmergencyContact(user_id=user_id, name=body.name, relation=body.relation or None, phone=body.phone)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def list_contacts(db: Session, user_id: int) -> list:
    return (db.query(models.EmergencyContact).filter(models.EmergencyContact.user_id == user_id)
            .order_by(models.EmergencyContact.id).all())


# ---------------------------------------------------------------- the card

class EmergencyCard(BaseModel):
    made_on: date
    name: Optional[str] = None
    age: Optional[int] = None
    sex: Optional[str] = None
    blood_group: Optional[str] = None
    pregnant: Optional[bool] = None
    kidney_note: Optional[str] = None
    allergies: list[str]
    conditions: list[str]
    medicines: list[str]
    doctors: list[str]
    contacts: list[ContactOut]
    missing: list[str]                 # what the person should still fill in
    text: str                          # the same card as plain text, ready to print or read out
    disclaimer: str = DISCLAIMER


def _allergy_line(a) -> str:
    extra = ", ".join(x for x in (a.reaction, f"{a.severity}" if a.severity else None) if x)
    return a.substance + (f" ({extra})" if extra else "")


def _medicine_line(m) -> str:
    salt = f" [{m.salt_name}]" if m.salt_name and m.salt_name.strip().lower() != m.name.strip().lower() else ""
    detail = " ".join(x for x in (m.strength, m.dose) if x)
    when = f", {m.frequency}" if m.frequency else ""
    until = f", until {m.end_date}" if m.end_date else ""
    return f"{m.name}{salt}" + (f" {detail}" if detail else "") + when + until


def _doctor_line(d) -> str:
    return d.name + (f" ({d.speciality})" if d.speciality else "") + (f", {d.phone}" if d.phone else "")


def build_card(db: Session, user_id: int, today: Optional[date] = None) -> EmergencyCard:
    today = today or date.today()
    profile = db.query(models.Profile).filter(models.Profile.user_id == user_id).first()
    allergies = [_allergy_line(a) for a in db.query(models.Allergy).filter(models.Allergy.user_id == user_id)
                 .order_by(models.Allergy.id)]
    counted, _ = split_conditions(db.query(models.Condition).filter(models.Condition.user_id == user_id)
                                  .order_by(models.Condition.id).all())
    conditions = [f"{c.name} ({', '.join(x for x in (c.acuity_type, c.status, c.severity) if x)})" for c in counted]
    medicines = running_medicines(db, user_id, today)
    medicine_lines = [_medicine_line(m) for m in medicines]
    doctors = [_doctor_line(d) for d in db.query(models.Doctor).filter(models.Doctor.user_id == user_id).order_by(models.Doctor.id)]
    contacts = [ContactOut(id=c.id, name=c.name, relation=c.relation, phone=c.phone) for c in list_contacts(db, user_id)]
    egfr, source = egfr_of(db, user_id)
    kidney = f"eGFR {egfr:g} ({source})" if egfr is not None else None
    waiting = db.query(models.Medicine).filter(models.Medicine.user_id == user_id, models.Medicine.confirmed.is_(False)).count()

    missing = []
    if profile is None:
        missing.append("Profile (name, age, sex)")
    elif not profile.blood_group:
        missing.append("Blood group")
    if not contacts:
        missing.append("Emergency contact")
    if waiting:
        missing.append(f"{waiting} medicine(s) are not confirmed, so they are not on this card")

    name = profile.full_name if profile else None
    lines = ["EMERGENCY CARD" + (f" - {name}" if name else ""), f"Made on {today}"]
    if profile is not None:
        bits = [f"{profile.age} years" if profile.age is not None else None, profile.sex,
                f"blood group {profile.blood_group}" if profile.blood_group else None,
                "pregnant" if profile.is_pregnant else None]
        lines.append(", ".join(b for b in bits if b))
    if kidney:
        lines.append(f"Kidney value: {kidney}")
    lines += ["", "ALLERGIES: " + ("; ".join(allergies) if allergies else NOTHING + " (this does not prove there are none)"),
              "ILLNESSES (long-term or ongoing): " + ("; ".join(conditions) if conditions else NOTHING),
              "MEDICINES NOW:" + ("" if medicine_lines else " " + NOTHING)]
    lines += [f"  - {line}" for line in medicine_lines]
    lines.append("DOCTORS:" + ("" if doctors else " " + NOTHING))
    lines += [f"  - {line}" for line in doctors]
    lines.append("EMERGENCY CONTACTS:" + ("" if contacts else " " + NOTHING))
    lines += [f"  - {c.name}" + (f" ({c.relation})" if c.relation else "") + f": {c.phone}" for c in contacts]
    lines += ["", DISCLAIMER]

    return EmergencyCard(
        made_on=today, name=name, age=profile.age if profile else None, sex=profile.sex if profile else None,
        blood_group=profile.blood_group if profile else None, pregnant=profile.is_pregnant if profile else None,
        kidney_note=kidney, allergies=allergies, conditions=conditions, medicines=medicine_lines, doctors=doctors,
        contacts=contacts, missing=missing, text="\n".join(lines))
