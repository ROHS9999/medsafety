"""Brick 33: timeline, search and a short written summary of one person's records.
Nothing here is sent to Google: the summary is written by plain code from the person's own data."""
from collections import defaultdict
from datetime import date, timedelta
from typing import Optional

from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

import medstate
import models
from safety import egfr_of
from schemas import LabOut

DISCLAIMER = "Made from what the patient entered. It is decision support and does not replace a doctor or pharmacist."
KIND_ORDER = {"prescription": 0, "lab": 1, "condition_started": 2, "condition_resolved": 3}
RECENT_DAYS = 90
Day = date            # the response models below have fields called "date", which would hide the type


# ---------------------------------------------------------------- timeline

class TimelineEvent(BaseModel):
    date: Day
    kind: str                  # prescription, lab, condition_started, condition_resolved
    title: str
    detail: Optional[str] = None
    ref_id: int                # the id of the prescription, lab result or condition


def lab_flag(row) -> Optional[str]:
    return LabOut(id=row.id, test_name=row.test_name, value=row.value, unit=row.unit, taken_on=row.taken_on,
                  reference_low=row.reference_low, reference_high=row.reference_high).flag


def lab_title(row) -> str:
    return f"{row.test_name}: {row.value:g}" + (f" {row.unit}" if row.unit else "")


def build_timeline(db: Session, user_id: int, kind: Optional[str] = None, from_date: Optional[date] = None,
                   to_date: Optional[date] = None, limit: int = 100) -> list:
    doctors = {d.id: d.name for d in db.query(models.Doctor).filter(models.Doctor.user_id == user_id)}
    medicines = defaultdict(list)
    for medicine in db.query(models.Medicine).filter(models.Medicine.user_id == user_id).order_by(models.Medicine.id):
        medicines[medicine.prescription_id].append(medicine)

    events = []
    for p in db.query(models.Prescription).filter(models.Prescription.user_id == user_id):
        meds = medicines.get(p.id, [])
        parts = ["Medicines: " + ", ".join(m.name for m in meds) if meds else "No medicines saved"]
        waiting = sum(1 for m in meds if not m.confirmed)
        if waiting:
            parts.append(f"{waiting} not confirmed yet")
        if p.notes:
            parts.append(f"Notes: {p.notes}")
        who = doctors.get(p.doctor_id)
        events.append(TimelineEvent(date=p.prescription_date, kind="prescription", ref_id=p.id,
                                    title=f"Prescription from {who}" if who else "Prescription", detail=". ".join(parts)))
    for row in db.query(models.LabResult).filter(models.LabResult.user_id == user_id):
        flag = lab_flag(row)
        events.append(TimelineEvent(date=row.taken_on, kind="lab", ref_id=row.id, title=lab_title(row),
                                    detail=f"Result is {flag}" if flag and flag != "normal" else flag))
    for c in db.query(models.Condition).filter(models.Condition.user_id == user_id):
        info = ", ".join(x for x in (c.acuity_type, c.severity) if x)
        if c.diagnosed_date:
            events.append(TimelineEvent(date=c.diagnosed_date, kind="condition_started", ref_id=c.id,
                                        title=f"{c.name} started", detail=info))
        if c.resolved_date:
            events.append(TimelineEvent(date=c.resolved_date, kind="condition_resolved", ref_id=c.id,
                                        title=f"{c.name} resolved", detail=info))

    events = [e for e in events
              if (kind is None or e.kind == kind)
              and (from_date is None or e.date >= from_date)
              and (to_date is None or e.date <= to_date)]
    events.sort(key=lambda e: (e.date, -KIND_ORDER[e.kind], e.ref_id), reverse=True)       # newest first
    return events[:limit]


# ---------------------------------------------------------------- search

class SearchHit(BaseModel):
    kind: str                            # medicine, prescription, doctor, condition, allergy, lab
    id: int
    title: str
    detail: Optional[str] = None
    date: Optional[Day] = None
    prescription_id: Optional[int] = None    # for a medicine: the prescription to open


def contains(column, text: str):
    """Case-insensitive 'contains'. The % and _ characters typed by the person are NOT wildcards."""
    return func.lower(column).contains(text.lower(), autoescape=True)


def search_records(db: Session, user_id: int, q: str, limit: int = 50) -> list:
    text = q.strip()
    hits = []

    meds = (db.query(models.Medicine)
            .filter(models.Medicine.user_id == user_id,
                    or_(contains(models.Medicine.name, text), contains(models.Medicine.salt_name, text),
                        contains(models.Medicine.written_text, text)))
            .order_by(models.Medicine.id.desc()).limit(limit).all())
    dates = {p.id: p.prescription_date for p in db.query(models.Prescription).filter(
        models.Prescription.id.in_({m.prescription_id for m in meds}))} if meds else {}
    for m in meds:
        parts = [f"Active salt: {m.salt_name}" if m.salt_name else None,
                 f"From the prescription of {dates.get(m.prescription_id)}",
                 None if m.confirmed else "Not confirmed yet"]
        hits.append(SearchHit(kind="medicine", id=m.id, title=m.name, detail=". ".join(x for x in parts if x),
                              date=m.start_date or dates.get(m.prescription_id), prescription_id=m.prescription_id))

    for p in (db.query(models.Prescription)
              .filter(models.Prescription.user_id == user_id,
                      or_(contains(models.Prescription.notes, text), contains(models.Prescription.doctor_as_written, text)))
              .order_by(models.Prescription.prescription_date.desc()).limit(limit)):
        hits.append(SearchHit(kind="prescription", id=p.id, title=f"Prescription of {p.prescription_date}",
                              detail=p.notes, date=p.prescription_date, prescription_id=p.id))

    for d in (db.query(models.Doctor)
              .filter(models.Doctor.user_id == user_id,
                      or_(contains(models.Doctor.name, text), contains(models.Doctor.speciality, text),
                          contains(models.Doctor.clinic, text)))
              .order_by(models.Doctor.name).limit(limit)):
        hits.append(SearchHit(kind="doctor", id=d.id, title=d.name,
                              detail=" at ".join(x for x in (d.speciality, d.clinic) if x) or None))

    for c in (db.query(models.Condition)
              .filter(models.Condition.user_id == user_id, contains(models.Condition.name, text))
              .order_by(models.Condition.id.desc()).limit(limit)):
        hits.append(SearchHit(kind="condition", id=c.id, title=c.name, date=c.diagnosed_date,
                              detail=f"{c.acuity_type}, {c.status}"))

    for a in (db.query(models.Allergy)
              .filter(models.Allergy.user_id == user_id,
                      or_(contains(models.Allergy.substance, text), contains(models.Allergy.reaction, text)))
              .order_by(models.Allergy.id.desc()).limit(limit)):
        hits.append(SearchHit(kind="allergy", id=a.id, title=a.substance,
                              detail=" - ".join(x for x in (a.reaction, a.severity) if x) or None))

    for row in (db.query(models.LabResult)
                .filter(models.LabResult.user_id == user_id, contains(models.LabResult.test_name, text))
                .order_by(models.LabResult.taken_on.desc(), models.LabResult.id.desc()).limit(limit)):
        hits.append(SearchHit(kind="lab", id=row.id, title=lab_title(row), date=row.taken_on, detail=lab_flag(row)))

    return hits[:limit]


# ---------------------------------------------------------------- summary

class SummarySection(BaseModel):
    title: str
    lines: list[str]


class Summary(BaseModel):
    generated_on: Day
    sections: list[SummarySection]
    text: str                  # the same, as plain text to show or print


def medicine_line(m) -> str:
    text = m.name + (f" ({m.salt_name})" if m.salt_name else "")
    for extra in (m.strength, m.frequency):
        if extra:
            text += f", {extra}"
    return text + (f", until {m.end_date}" if m.end_date else ", end date not recorded")


def build_summary(db: Session, user_id: int, today: Optional[date] = None) -> Summary:
    today = today or date.today()
    profile = db.query(models.Profile).filter(models.Profile.user_id == user_id).first()
    sections = []

    person = []
    if profile is None:
        person.append("No profile yet.")
    else:
        bits = [profile.full_name]
        if profile.age is not None:
            bits.append(f"{profile.age} years")
        if profile.sex:
            bits.append(profile.sex)
        if profile.blood_group:
            bits.append(f"blood group {profile.blood_group}")
        person.append(", ".join(bits))
        if profile.is_pregnant is not None:
            person.append("Pregnant: " + ("yes" if profile.is_pregnant else "no"))
    egfr, source = egfr_of(db, user_id)
    if egfr is not None:
        person.append(f"Kidney value (eGFR): {egfr:g} ({source})")
    sections.append(SummarySection(title="Person", lines=person))

    allergies = [a.substance + (f": {a.reaction}" if a.reaction else "") + (f" ({a.severity})" if a.severity else "")
                 for a in db.query(models.Allergy).filter(models.Allergy.user_id == user_id).order_by(models.Allergy.id)]
    sections.append(SummarySection(title="Allergies", lines=allergies or ["None recorded."]))

    conditions = db.query(models.Condition).filter(models.Condition.user_id == user_id).order_by(models.Condition.id).all()

    def condition_line(c, ending=""):
        info = ", ".join(x for x in (c.acuity_type, c.severity) if x)
        return f"{c.name} ({info})" + (f", since {c.diagnosed_date}" if c.diagnosed_date else "") + ending

    ongoing = [condition_line(c) for c in conditions if c.status == "ongoing"]
    over = [condition_line(c, f", resolved {c.resolved_date}" if c.resolved_date else ", resolved")
            for c in conditions if c.status != "ongoing"]
    sections.append(SummarySection(title="Ongoing illnesses", lines=ongoing or ["None recorded."]))
    if over:
        sections.append(SummarySection(title="Past illnesses", lines=over))

    confirmed = (db.query(models.Medicine)
                 .filter(models.Medicine.user_id == user_id, models.Medicine.confirmed.is_(True))
                 .order_by(models.Medicine.start_date.desc(), models.Medicine.id.desc()).all())
    current = [m for m in confirmed if medstate.is_active(m, today) and (m.start_date is None or m.start_date <= today)]
    sections.append(SummarySection(title="Medicines now", lines=[medicine_line(m) for m in current] or ["None."]))
    not_started = [m for m in confirmed if medstate.is_active(m, today) and m.start_date and m.start_date > today]
    if not_started:
        sections.append(SummarySection(title="Medicines not started", lines=[f"{m.name}, starts {m.start_date}" for m in not_started]))
    past = [m for m in confirmed if not medstate.is_active(m, today)]
    if past:
        sections.append(SummarySection(title="Past medicines (stopped or completed)", lines=[
            f"{m.name}" + (f" ({m.salt_name})" if m.salt_name else "") + ", "
            + (f"stopped on {m.stopped_on}" if medstate.state_of(m, today) == medstate.STOPPED
               else f"completed {medstate.planned_end(m)}") for m in past]))

    prescriptions = (db.query(models.Prescription).filter(models.Prescription.user_id == user_id)
                     .order_by(models.Prescription.prescription_date.desc(), models.Prescription.id.desc()).all())
    lines = [f"{len(prescriptions)} saved in total"]
    if prescriptions:
        doctors = {d.id: d.name for d in db.query(models.Doctor).filter(models.Doctor.user_id == user_id)}
        last = prescriptions[0]
        who = doctors.get(last.doctor_id)
        lines.append(f"Latest: {last.prescription_date}" + (f" from {who}" if who else ""))
        recent = sum(1 for p in prescriptions if p.prescription_date >= today - timedelta(days=RECENT_DAYS))
        lines.append(f"In the last {RECENT_DAYS} days: {recent}")
    sections.append(SummarySection(title="Prescriptions", lines=lines))

    newest = {}
    for row in db.query(models.LabResult).filter(models.LabResult.user_id == user_id):
        key = row.test_name.strip().lower()
        if key not in newest or (row.taken_on, row.id) > (newest[key].taken_on, newest[key].id):
            newest[key] = row
    labs = []
    for row in sorted(newest.values(), key=lambda r: (r.taken_on, r.id), reverse=True)[:10]:
        flag = lab_flag(row)
        labs.append(f"{lab_title(row)}" + (f" ({flag})" if flag else "") + f" on {row.taken_on}")
    sections.append(SummarySection(title="Latest test results", lines=labs or ["None recorded."]))

    name = profile.full_name if profile else "this person"
    text = f"Summary for {name} (made on {today})\n\n"
    text += "\n\n".join(s.title.upper() + "\n" + "\n".join("- " + line for line in s.lines) for s in sections)
    text += "\n\n" + DISCLAIMER
    return Summary(generated_on=today, sections=sections, text=text)
