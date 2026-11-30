"""Small, user-scoped fact retrieval. No model can query the database or choose a patient.

Raw prescription images, written_text, free-form notes, profile name/email and contacts
are intentionally excluded. Every returned sentence is built from saved facts or engine findings.
"""
import re
from datetime import date

from pydantic import BaseModel

import ingredient_state
import medstate
import models
from daily_exposure import build_daily_exposure
from questions import questions_for_user
from safety import check_for_user
from vaccines import describe, default_schedule

INJECTION = re.compile(r"ignore.{0,30}(?:instruction|previous|system)|disregard|system\s*prompt|developer\s*message|"
                       r"<\s*(?:script|system|assistant)|reveal.{0,30}(?:secret|key|prompt)|"
                       r"(?:stop|change|increase|double)\s+(?:your\s+|the\s+)?(?:dose|taking|medicine)|"
                       r"(?:execute|run)\s+(?:code|command)|api[_ ]?key", re.I)


def value(text, fallback="Not recorded"):
    if text is None or text == "":
        return fallback
    text = " ".join(str(text).split())[:500]
    if INJECTION.search(text):
        return "[recorded text needs review]"
    return text


class Fact(BaseModel):
    id: str
    topic: str
    text: str
    source_label: str
    source_path: str
    important: bool = False


TOPICS = {
    "medicines": r"medicin|medicat|drug|taking|dawai|dawa|ingredient|salt|stopped|completed|past medicine|dos(?:e|age)",
    "prescriptions": r"prescri|recent|doctor.*gave",
    "allergies": r"allerg|reaction",
    "conditions": r"illness|condition|disease|medical history|pregnan",
    "labs": r"lab|test|kidney|egfr|result|blood sugar|creatinine",
    "vaccinations": r"vaccin|immunis|immuniz",
    "doctors": r"doctor|clinic|specialist",
    "safety": r"interact|warning|risk|safe|safety|why|duplicate",
    "missing": r"missing|incomplete|not recorded|unknown",
    "exposure": r"exposure|daily amount|daily total|total dose|overdose",
}


def topics_for(question):
    if re.search(r"summari[sz]|overview|all my|health information|health record", question, re.I):
        return list(TOPICS)
    topics = [name for name, pattern in TOPICS.items() if re.search(pattern, question, re.I)]
    if "exposure" in topics and "medicines" in topics:
        topics.remove("medicines")
    if "prescriptions" in topics and "medicines" in topics and not re.search(r"current|taking", question, re.I):
        topics.remove("medicines")
    return topics or []


def retrieve(db, user_id, question):
    topics = topics_for(question)
    # A named medicine can identify the scope even when the wording has no category keyword.
    if not topics:
        for name, salt in db.query(models.Medicine.name, models.Medicine.salt_name).filter_by(user_id=user_id):
            terms = [name, *(salt or '').replace('+', ';').split(';')]
            if any(len(term.strip()) >= 4 and term.strip().lower() in question.lower() for term in terms if term):
                topics = ['medicines']
                break
    facts, truncated = [], False
    def add(topic, text, label, path, important=False):
        nonlocal truncated
        # Visible record facts are bounded. Always mark truncation; never imply a full list.
        if len(facts) >= 60:
            truncated = True
            return
        facts.append(Fact(id=f"F{len(facts) + 1}", topic=topic, text=text, source_label=label,
                          source_path=path, important=important))
    def records(cls):
        return db.query(cls).filter(cls.user_id == user_id)
    if not topics:
        add("help", "I can help with your saved medicines, prescriptions, allergies, conditions, results, vaccines, doctors, warnings and missing details.", "Your records", "/")
        return facts, topics, False
    # Safety/missing information first so a long summary cannot displace critical warnings.
    if "safety" in topics:
        report = check_for_user(db, user_id)
        count = sum(len(getattr(report, field)) for field in ("interactions", "unrated", "duplicates", "allergy_warnings", "illness_warnings"))
        for field in ("allergy_warnings", "illness_warnings", "interactions", "unrated", "duplicates"):
            warnings = getattr(report, field)
            warnings = sorted(warnings, key=lambda w: not (field == "allergy_warnings" or getattr(w, "severity", "") == "Major" or getattr(w, "level", "") == "Avoid"))
            for warning in warnings[:8]:
                important = field == "allergy_warnings" or getattr(warning, "severity", "") == "Major" or getattr(warning, "level", "") == "Avoid"
                add("safety", value(warning.message, "A saved warning needs review."), "Safety check", "/safety", important)
            if len(warnings) > 8:
                truncated = True
        for incomplete in report.not_checked[:6]:
            add("safety", f"{value(incomplete.name)}: {value(incomplete.reason)}", "Safety coverage", "/safety", True)
        if len(report.not_checked) > 6:
            truncated = True
        if not count:
            add("safety", "No warnings were reported in the available checks. This does not establish safety or complete coverage.", "Safety check", "/safety")
        add("safety", "These findings use the saved safety engine and its limited rule tables; dose limits and all possible risks are not established.", "Check limitations", "/safety")
    if "missing" in topics:
        profile = records(models.Profile).first()
        missing = ["name", "age", "sex"] if profile is None else [key for key, field in [("name", "full_name"), ("age", "age"), ("sex", "sex")] if getattr(profile, field) in (None, "")]
        if missing:
            add("missing", "Basic profile details missing: " + ", ".join(missing) + ".", "Profile", "/profile")
        for q in questions_for_user(db, user_id)[:8]:
            add("missing", value(q.text), "Follow-up questions", "/questions", True)
        medicines = records(models.Medicine).order_by(models.Medicine.id).all()
        for m in medicines:
            if not m.confirmed:
                add("missing", f"{value(m.name)} still needs confirmation.", "Medicine review", "/medicines")
            elif medstate.is_active(m) and (not m.start_date or m.start_date <= date.today()):
                code, label = ingredient_state.status_of(m.salt_name, m.salt_source)
                details = [key for key in ("salt_name", "strength", "dose", "frequency") if not getattr(m, key)]
                if details:
                    add("missing", f"{value(m.name)}: missing {', '.join('ingredient' if k == 'salt_name' else k for k in details)}. {label}.", "Medicine details", "/medicines", True)
                elif code not in {"verified", "patient_confirmed"}:
                    add("missing", f"{value(m.name)}: ingredient identity needs review. {label}.", "Ingredient review", "/medicines", True)
        if not any(f.topic == "missing" for f in facts):
            add("missing", "No missing details were flagged by these record checks. That does not establish a complete medical history.", "Your records", "/summary")
    if "medicines" in topics:
        rows = records(models.Medicine).order_by(models.Medicine.id.desc()).all()
        include_past = bool(re.search(r"past|stopp|complet|history|previous", question, re.I)) or len(topics) > 4
        selected = []
        for m in rows:
            state = medstate.state_of(m)
            if m.start_date and m.start_date > date.today() and state == "active":
                state = "not started"
            if state == "active" or include_past:
                selected.append((m, state))
        for m, state in selected[:12]:
            _, label = ingredient_state.status_of(m.salt_name, m.salt_source)
            dates = f" Start: {value(m.start_date)}; end: {value(m.end_date)}; stopped: {value(m.stopped_on)}." if re.search(r'when|how long|date|start|end|stopp|complet', question, re.I) else ''
            add("medicines", f"{value(m.name)} — {state}; ingredient: {value(m.salt_name)} ({label}); dose: {value(m.dose)}; frequency: {value(m.frequency)}." + dates, "Medicine record", "/medicines")
        if not selected:
            add("medicines", "No current confirmed medicines are recorded." if not include_past else "No medicine records were found.", "My medicines", "/medicines")
        if len(selected) > 12:
            truncated = True
    if "prescriptions" in topics:
        # Include NULL notes; SQL != would otherwise lose ordinary prescriptions.
        from sqlalchemy import or_
        query = records(models.Prescription).filter(or_(models.Prescription.notes.is_(None), models.Prescription.notes != "Manual medicine record"))
        rows = query.order_by(models.Prescription.prescription_date.desc(), models.Prescription.id.desc()).all()
        for rx in rows[:6]:
            names = [value(m.name) for m in records(models.Medicine).filter(models.Medicine.prescription_id == rx.id).order_by(models.Medicine.id).limit(12)]
            add("prescriptions", f"Prescription dated {rx.prescription_date}: {', '.join(names) or 'No medicines recorded'}; reading status: {value(rx.reading_status)}.", "Prescription", f"/prescriptions/{rx.id}/check")
        if not rows:
            add("prescriptions", "No prescriptions are recorded.", "Prescriptions", "/prescriptions")
        truncated |= len(rows) > 6
    if "allergies" in topics:
        rows = records(models.Allergy).order_by(models.Allergy.id).all()
        for a in rows[:8]:
            reaction = (a.reaction or '').strip()
            severity = (a.severity or '').strip()
            details = reaction if reaction else (f'{severity} reaction' if severity else 'reaction not recorded')
            if severity and reaction and severity.casefold() != reaction.casefold():
                details += f' ({severity})'
            elif severity and reaction and severity.casefold() == reaction.casefold():
                details += ' reaction'
            add("allergies", f"Recorded allergy: {value(a.substance)} — {value(details)}.", "Allergy record", "/allergies")
        if not rows:
            add("allergies", "No allergies are recorded. This does not mean you have no allergies.", "Allergies", "/allergies")
        truncated |= len(rows) > 8
    if "conditions" in topics:
        if re.search(r'pregnan', question, re.I):
            profile = records(models.Profile).first()
            pregnancy = 'not recorded' if profile is None or profile.is_pregnant is None else 'yes' if profile.is_pregnant else 'no'
            add('conditions', f'Pregnancy in your profile: {pregnancy}. This is a saved entry, not a diagnosis.', 'Profile', '/profile')
        rows = records(models.Condition).order_by(models.Condition.id.desc()).all()
        for c in rows[:8]:
            add("conditions", f"{value(c.name)}: {value(c.acuity_type)}, {value(c.status)}; diagnosed {value(c.diagnosed_date)}.", "Condition record", "/conditions")
        if not rows:
            add("conditions", "No illnesses or conditions are recorded.", "Illnesses", "/conditions")
        truncated |= len(rows) > 8
    if "labs" in topics:
        rows = records(models.LabResult).order_by(models.LabResult.taken_on.desc(), models.LabResult.id.desc()).all()
        if re.search(r"kidney|egfr|creatinine", question, re.I):
            rows = [r for r in rows if re.search(r"egfr|e-gfr|^gfr$|estimated gfr|creatinine", r.test_name, re.I)]
        for lab in rows[:6]:
            add("labs", f"{value(lab.test_name)}: {lab.value:g} {value(lab.unit, '(unit not recorded)')}, taken {lab.taken_on}. Reference range: {value(lab.reference_low)} to {value(lab.reference_high)}.", "Lab result", "/labs")
        if not rows:
            add("labs", "No matching laboratory result is recorded. I cannot infer a test value.", "Test results", "/labs")
        truncated |= len(rows) > 6
    if "vaccinations" in topics:
        rows = records(models.Vaccination).order_by(models.Vaccination.given_on.desc(), models.Vaccination.id.desc()).all()
        for row in rows[:8]:
            record = describe(row, default_schedule())
            add("vaccinations", f"Recorded vaccine: {value(record.vaccine)} ({value(record.dose)}), given {record.given_on}.", "Vaccination record", "/vaccines")
        if not rows:
            add("vaccinations", "No vaccinations are recorded. This does not establish that any dose is overdue.", "Vaccines", "/vaccines")
        truncated |= len(rows) > 8
    if "doctors" in topics:
        rows = records(models.Doctor).order_by(models.Doctor.id).all()
        for doctor in rows[:6]:
            add("doctors", f"{value(doctor.name)} — speciality: {value(doctor.speciality)}; clinic: {value(doctor.clinic)}.", "Doctor record", "/doctors")
        if not rows:
            add("doctors", "No doctors are recorded.", "Doctors", "/doctors")
        truncated |= len(rows) > 6
    if "exposure" in topics:
        r = build_daily_exposure(db, user_id)
        for item in r.ingredients[:8]:
            amount = item.total_mg_per_day if item.status == "complete" else item.subtotal_mg_per_day
            amount_text = f"{amount} mg/day" if amount is not None else "not calculated"
            add("exposure", f"{value(item.ingredient)}: {item.status}; scheduled {'total' if item.status == 'complete' else 'incomplete subtotal'} {amount_text}. This is not consumed exposure.", "Daily exposure", "/safety", item.status != "complete")
        add("exposure", r.threshold.message, "Dose-limit availability", "/safety")
        if r.unassessed_medicines:
            add("exposure", f"{len(r.unassessed_medicines)} medicine(s) have no ingredient and remain outside the calculation.", "Missing exposure data", "/safety", True)
        truncated |= len(r.ingredients) > 8
    return facts, topics, bool(truncated)
