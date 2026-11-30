"""Authenticated lookup and renewable schedule review. External services receive product names only."""
import json
import threading
import time
from datetime import date, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy.orm import Session
from database import get_db
from deps import current_user
import models
import medstate
import product_lookup
import schedule_ack
from smart_models import ScheduleAcknowledgement

router = APIRouter()
LOOKUP_CONSENT = '2026-11-india-product-lookup-v3'
LOOKUP_TEXT = ('Allow external product identification with supported official Indian manufacturer sources (Torrent Pharmaceuticals and Cipla) and US NLM RxNorm terminology. Only the saved medicine product name, strength or form needed for identification is used; a fixed manufacturer prescribing-information document may be fetched. No patient identity, history, prescription image or personalised instructions are sent. Coverage is limited and exact variants must be reviewed. You can withdraw at any time; local mappings and fresh public evidence remain available.')

_lock = threading.Lock()
_recent = {}

def own(db, user, ident):
    m = db.query(models.Medicine).filter_by(id=ident, user_id=user.id).first()
    if not m:
        raise HTTPException(404, 'Medicine not found')
    return m

def consent_row(db, uid):
    return db.query(models.Consent).filter_by(user_id=uid, version=LOOKUP_CONSENT).first()

@router.get('/medicine-lookup/consent')
def consent_status(user=Depends(current_user), db: Session=Depends(get_db)):
    return {'version': LOOKUP_CONSENT, 'text': LOOKUP_TEXT, 'accepted': consent_row(db, user.id) is not None}

class LookupConsent(BaseModel):
    version: str
    accept: bool

@router.post('/medicine-lookup/consent')
def consent_accept(body: LookupConsent, user=Depends(current_user), db: Session=Depends(get_db)):
    if body.version != LOOKUP_CONSENT or not body.accept:
        raise HTTPException(409, 'Read the current lookup consent before accepting.')
    if not consent_row(db, user.id):
        db.add(models.Consent(user_id=user.id, version=LOOKUP_CONSENT, accepted_at=product_lookup.now()))
        db.commit()
    return consent_status(user, db)

@router.delete('/medicine-lookup/consent', status_code=204)
def consent_withdraw(user=Depends(current_user), db: Session=Depends(get_db)):
    db.query(models.Consent).filter_by(user_id=user.id, version=LOOKUP_CONSENT).delete()
    db.commit()

class LookupIn(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    product_name: str = Field(min_length=1, max_length=120)
    external: bool = False

def request_evidence(db,user,name,external):
    # All external entry points share validation, rate budget and per-request consent checks.
    try:name=product_lookup.validate_query(name)
    except ValueError as error:raise HTTPException(422,str(error))
    if external and not consent_row(db, user.id):
        raise HTTPException(403, 'Accept product-name lookup consent first. Local lookup is still available.')
    if external:
        stamp = time.monotonic()
        with _lock:
            for uid in list(_recent):
                if stamp - _recent[uid][0] > 60:
                    _recent.pop(uid)
            started, count = _recent.get(user.id, (stamp, 0))
            if count >= 12:
                raise HTTPException(429, 'Please wait before trying another product lookup.')
            if len(_recent) >= 4096 and user.id not in _recent:
                raise HTTPException(429, 'Product lookup is busy. Try later.')
            _recent[user.id] = (started, count + 1)
    def still_allowed():
        db.expire_all()
        return consent_row(db,user.id)is not None
    token=product_lookup.permission_guard.set(still_allowed if external else None)
    try:
        result=product_lookup.lookup(db,name,external=external)
        if external:product_lookup.check_permission()
        return result
    except product_lookup.LookupConsentWithdrawn:
        db.rollback()
        raise HTTPException(403,'Lookup consent was withdrawn. No medicine changes were applied.')from None
    except ValueError as error:
        raise HTTPException(422,str(error))
    finally:product_lookup.permission_guard.reset(token)

@router.post('/medicine-lookup')
def lookup_product(body: LookupIn,user=Depends(current_user),db: Session=Depends(get_db)):
    """Stateless product preview for add/edit flows. Never edits or confirms a medicine."""
    evidence=request_evidence(db,user,body.product_name,body.external)
    db.commit()
    return evidence

@router.post('/medicines/{medicine_id}/autofill')
def autofill(medicine_id: int, body: LookupIn, user=Depends(current_user), db: Session=Depends(get_db)):
    m = own(db, user, medicine_id)
    if m.confirmed:
        raise HTTPException(409, 'Product autofill is available during draft review only. Confirmed instructions must be edited explicitly.')
    # The query must be the name under review, not arbitrary patient text.
    if body.product_name.strip().casefold() != m.name.strip().casefold():
        raise HTTPException(409, 'Save the product name you are reviewing first.')
    snapshot = (m.name, m.strength, m.salt_name, m.autofill_json)
    evidence = request_evidence(db, user, body.product_name, body.external)
    db.refresh(m)
    if m.confirmed or (m.name, m.strength, m.salt_name, m.autofill_json) != snapshot:
        raise HTTPException(409, 'The medicine changed during lookup. Reload and review again.')
    if body.external:
        # Recheck withdrawal after a slow external request, before applying results.
        db.expire_all()
        if not consent_row(db, user.id):
            raise HTTPException(403, 'Lookup consent was withdrawn. No medicine changes were applied.')
    product_lookup.apply_product(m, evidence)
    db.commit()
    return evidence

class AcknowledgeIn(BaseModel):
    ongoing: bool
    clinician_schedule_confirmed: bool
    on_date: date | None = None

@router.post('/medicines/{medicine_id}/schedule-acknowledgement')
def acknowledge(medicine_id: int, body: AcknowledgeIn, user=Depends(current_user), db: Session=Depends(get_db)):
    import reminders
    m = own(db, user, medicine_id)
    today = body.on_date or date.today()
    if abs((today-date.today()).days) > 1:
        raise HTTPException(422, 'Use your current local date for schedule review.')
    times = reminders.user_times_by_medicine(db, user.id).get(m.id)
    ev = reminders.evaluate(m, times)
    remaining = [issue for issue in ev.issues if issue != 'Duration or end date needs confirmation.']
    if not body.ongoing or not body.clinician_schedule_confirmed:
        raise HTTPException(422, 'Confirm that treatment is ongoing and the saved dose, start date and schedule match your clinician’s instructions.')
    if (not m.confirmed or not medstate.is_active(m, today) or not m.start_date or m.start_date > today or
            reminders.course_end(m) is not None or m.unclear or remaining or ev.info.as_needed or not schedule_ack.clear_dose(m)):
        raise HTTPException(409, 'Review dose, start date, frequency and reminder times first. Only a clear, active schedule with no recorded end date can be acknowledged.')
    rows = schedule_ack.rows_for(db, user.id)
    row = schedule_ack.valid(m, times, today, rows)
    if not row:
        row = ScheduleAcknowledgement(user_id=user.id, medicine_id=m.id, fingerprint=schedule_ack.fingerprint(m,times),
                                      valid_from=today, review_on=today+timedelta(days=schedule_ack.REVIEW_DAYS), accepted_at=product_lookup.now())
        db.add(row); db.commit()
    return {'review_on': row.review_on, 'note': schedule_ack.END_NOTE, 'prescribed_end_date': None}

from schemas import MedicineIn, MedicineOut
from smart_autofill import metadata

class SmartReviewIn(MedicineIn):
    dosage_form: str | None = Field(default=None, max_length=200)
    route: str | None = Field(default=None, max_length=100)

@router.put('/medicines/{medicine_id}/smart-review', response_model=MedicineOut)
def review_details(medicine_id: int, body: SmartReviewIn, user=Depends(current_user), db: Session=Depends(get_db)):
    # The same validation, ownership and stop-preserving rules as the established edit API.
    from main import update_medicine
    own(db, user, medicine_id)
    basic = MedicineIn.model_validate(body.model_dump(exclude={'dosage_form', 'route'}, exclude_unset=True))
    m = update_medicine(medicine_id=medicine_id, body=basic, confirm=False, user=user, db=db)
    meta = metadata(m)
    if meta:
        for field in ('dosage_form', 'route'):
            if field in body.model_fields_set:
                meta[field] = getattr(body, field) or None
                meta.setdefault('field_sources', {})[field] = 'patient review'
        m.autofill_json = json.dumps(meta)
        db.commit(); db.refresh(m)
    return m
