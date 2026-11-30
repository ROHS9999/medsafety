import os
import uuid

import doses
import smart_routes
import smart_models
import smart_autofill
import dose_routes
import exposure_routes
import chat_routes
from auth_identity import bind_account

from datetime import date, timedelta
from typing import Literal, Optional

from fastapi import (
    BackgroundTasks,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import FileResponse, Response
from fastapi.security import OAuth2PasswordRequestForm
from fastapi.middleware.cors import CORSMiddleware

from sqlalchemy import func, or_, text
from sqlalchemy.orm import Session

import medstate
from ingredient_state import PATIENT
import models
import manual_medicines
import photos
import production
import reading_job
# from safety import SafetyReport, SaltIn, current_confirmed, run_safety_check
from alternatives import AlternativeItem, alternatives_for_user
from brands import BrandLookup, matcher_for
import product_lookup
from history import SearchHit, Summary, TimelineEvent, build_summary, build_timeline, search_records
from emergency import ContactError, ContactIn, ContactOut, EmergencyCard, add_contact, build_card, list_contacts
from reminders import Reminder, TodayPlan, build_reminders, todays_plan
from vaccines import (ScheduleItem, VaccinationIn, VaccinationOut, VaccineError, VaccineReport, add_record,build_vaccine_status, default_schedule, list_records)
import logsafe
from privacy import (
    ConsentIn,
    ConsentStatus,
    DeleteIn,
    DeleteResult,
    consent_status,
    delete_everything,
    give_consent,
    has_consent,
    require_consent,
    withdraw_consent,
)
from rate_limit import login_failures, login_key, refuse_if_blocked, client_ip, signups
from reading_limit import LimitReached, ReadingUsage, reserve_read, usage_for
# from reading_limit import LimitReached, ReadingUsage, reserve_read, usage_for
from questions import AnswerError, AnswerIn, AnswerOut, AnswerSaved, list_answers, questions_for_user, save_answer
from safety import Question, SafetyReport, SaltIn, check_for_user
# from safety import SafetyReport, SaltIn, check_for_user
from explainer import ExplainedReport, explain_for_user
from durations import suggest_days
from database import Base, engine, get_db
from deps import current_user

from schemas import (
    AllergyIn,
    AllergyOut,
    ConditionIn,
    ConfirmListIn,
    ConditionOut,
    DoctorIn,
    DoctorOut,
    LabIn,
    LabOut,
    MedicineIn,
    MedicineOut,
    PrescriptionOut,
    StopIn,
    ProfileIn,
    ProfileOut,
    SignupIn,
    TokenOut,
    UserOut,
)

from security import create_token, hash_password, verify_password

production.enforce()      # when APP_ENV=production: refuses to start with unsafe or data-losing settings
Base.metadata.create_all(bind=engine)
manual_medicines.upgrade_medicine_columns(engine)
smart_models.upgrade(engine)

app = FastAPI()
app.include_router(smart_routes.router)
app.include_router(dose_routes.router)
app.include_router(exposure_routes.router)
app.include_router(chat_routes.router)
app.include_router(manual_medicines.router)
logsafe.install()      # keeps search words out of the server log

# Lets the teammates' React screens (a different address) call this API from the browser.
# Add more addresses in .env: CORS_ORIGINS=http://localhost:3000,http://192.168.1.5:3000
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:3000,http://localhost:5173").split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,      # we use a token in a header, not cookies
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health/db")
def health_db(db: Session = Depends(get_db)):
    """Checks that the database answers. Use it by hand: do not point the host's health check here, it would keep the database awake."""
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": db.get_bind().dialect.name}


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/signup", response_model=UserOut, status_code=201)
def signup(body: SignupIn, request: Request, db: Session = Depends(get_db)):
    refuse_if_blocked(signups, client_ip(request))
    signups.hit(client_ip(request))
    email = body.email.lower()

    if len(body.password.encode()) > 72:
        raise HTTPException(status_code=400, detail="Password is too long")

    if db.query(models.User).filter(models.User.email == email).first():
        raise HTTPException(status_code=409, detail="This email is already registered")

    user = models.User(email=email, hashed_password=hash_password(body.password))
    db.add(user)
    db.flush()
    bind_account(db, user.id, new=True)
    db.commit()
    db.refresh(user)
    return user


@app.post("/login", response_model=TokenOut)
def login(request: Request, form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    email = form.username.lower()
    key = login_key(request, email)
    refuse_if_blocked(login_failures, key)          # too many wrong passwords: wait
    user = db.query(models.User).filter(models.User.email == email).first()

    if (
        not user
        or len(form.password.encode()) > 72
        or not verify_password(form.password, user.hashed_password)
    ):
        login_failures.hit(key)
        raise HTTPException(status_code=401, detail="Wrong email or password")

    login_failures.reset(key)
    identity = bind_account(db, user.id)
    db.commit()
    return TokenOut(access_token=create_token(user.id, identity))


@app.get("/me", response_model=UserOut)
def me(user: models.User = Depends(current_user)):
    return user


@app.put("/profile", response_model=ProfileOut)
def save_profile(
    body: ProfileIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    profile = db.query(models.Profile).filter(models.Profile.user_id == user.id).first()

    if profile is None:
        profile = models.Profile(user_id=user.id, **body.model_dump())
        db.add(profile)
    else:
        for key, value in body.model_dump().items():
            setattr(profile, key, value)

    db.commit()
    db.refresh(profile)
    return profile


@app.get("/profile", response_model=ProfileOut)
def get_profile(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    profile = db.query(models.Profile).filter(models.Profile.user_id == user.id).first()
    if profile is None:
        raise HTTPException(status_code=404, detail="Profile not created yet")
    return profile


@app.post("/conditions", response_model=ConditionOut, status_code=201)
def add_condition(
    body: ConditionIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    condition = models.Condition(user_id=user.id, **body.model_dump())
    db.add(condition)
    db.commit()
    db.refresh(condition)
    return condition


@app.get("/conditions", response_model=list[ConditionOut])
def list_conditions(
    status: Optional[Literal["ongoing", "resolved"]] = None,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.Condition).filter(models.Condition.user_id == user.id)
    if status:
        query = query.filter(models.Condition.status == status)
    return query.order_by(models.Condition.id).all()

def find_condition(db: Session, user: models.User, condition_id: int):
    condition = (
        db.query(models.Condition)
        .filter(models.Condition.id == condition_id, models.Condition.user_id == user.id)
        .first()
    )
    if condition is None:
        raise HTTPException(status_code=404, detail="Illness not found")
    return condition


@app.put("/conditions/{condition_id}", response_model=ConditionOut)
def update_condition(
    condition_id: int,
    body: ConditionIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    condition = find_condition(db, user, condition_id)
    for key, value in body.model_dump().items():
        setattr(condition, key, value)
    db.commit()
    db.refresh(condition)
    return condition


@app.delete("/conditions/{condition_id}", status_code=204)
def delete_condition(
    condition_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    condition = find_condition(db, user, condition_id)
    db.delete(condition)
    db.commit()



def allergy_exists(db: Session, user: models.User, substance: str, ignore_id: Optional[int] = None):
    query = db.query(models.Allergy).filter(
        models.Allergy.user_id == user.id,
        func.lower(models.Allergy.substance) == substance.lower(),
    )
    if ignore_id is not None:
        query = query.filter(models.Allergy.id != ignore_id)
    return query.first() is not None


def find_allergy(db: Session, user: models.User, allergy_id: int):
    allergy = (
        db.query(models.Allergy)
        .filter(models.Allergy.id == allergy_id, models.Allergy.user_id == user.id)
        # .filter(models.Allergy.id x== allergy_id)
        .first()
    )
    if allergy is None:
        raise HTTPException(status_code=404, detail="Allergy not found")
    return allergy


@app.post("/allergies", response_model=AllergyOut, status_code=201)
def add_allergy(
    body: AllergyIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if allergy_exists(db, user, body.substance):
        raise HTTPException(status_code=409, detail="You already added this allergy")

    allergy = models.Allergy(user_id=user.id, **body.model_dump())
    db.add(allergy)
    db.commit()
    db.refresh(allergy)
    return allergy


@app.get("/allergies", response_model=list[AllergyOut])
def list_allergies(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return (
        db.query(models.Allergy)
        .filter(models.Allergy.user_id == user.id)
        .order_by(models.Allergy.id)
        .all()
    )


@app.put("/allergies/{allergy_id}", response_model=AllergyOut)
def update_allergy(
    allergy_id: int,
    body: AllergyIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    allergy = find_allergy(db, user, allergy_id)

    if allergy_exists(db, user, body.substance, ignore_id=allergy.id):
        raise HTTPException(status_code=409, detail="You already added this allergy")

    for key, value in body.model_dump().items():
        setattr(allergy, key, value)
    db.commit()
    db.refresh(allergy)
    return allergy


@app.delete("/allergies/{allergy_id}", status_code=204)
def delete_allergy(
    allergy_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    allergy = find_allergy(db, user, allergy_id)
    db.delete(allergy)
    db.commit()



def find_lab(db: Session, user: models.User, lab_id: int):
    lab = (
        db.query(models.LabResult)
        .filter(models.LabResult.id == lab_id, models.LabResult.user_id == user.id)
        .first()
    )
    if lab is None:
        raise HTTPException(status_code=404, detail="Test result not found")
    return lab


@app.post("/labs", response_model=LabOut, status_code=201)
def add_lab(
    body: LabIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    lab = models.LabResult(user_id=user.id, **body.model_dump())
    db.add(lab)
    db.commit()
    db.refresh(lab)
    return lab


@app.get("/labs", response_model=list[LabOut])
def list_labs(
    test_name: Optional[str] = None,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.LabResult).filter(models.LabResult.user_id == user.id)
    if test_name:
        query = query.filter(func.lower(models.LabResult.test_name) == test_name.strip().lower())
    return query.order_by(models.LabResult.taken_on.desc(), models.LabResult.id.desc()).all()


@app.get("/labs/latest", response_model=list[LabOut])
def latest_labs(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """The newest result for each different test."""
    rows = (
        db.query(models.LabResult)
        .filter(models.LabResult.user_id == user.id)
        .order_by(models.LabResult.taken_on.desc(), models.LabResult.id.desc())
        .all()
    )
    newest = {}
    for row in rows:
        newest.setdefault(row.test_name.lower(), row)
    return list(newest.values())


@app.put("/labs/{lab_id}", response_model=LabOut)
def update_lab(
    lab_id: int,
    body: LabIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    lab = find_lab(db, user, lab_id)
    for key, value in body.model_dump().items():
        setattr(lab, key, value)
    db.commit()
    db.refresh(lab)
    return lab


@app.delete("/labs/{lab_id}", status_code=204)
def delete_lab(
    lab_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    lab = find_lab(db, user, lab_id)
    db.delete(lab)
    db.commit()



def find_doctor(db: Session, user: models.User, doctor_id: int):
    doctor = (
        db.query(models.Doctor)
        .filter(models.Doctor.id == doctor_id, models.Doctor.user_id == user.id)
        .first()
    )
    if doctor is None:
        raise HTTPException(status_code=404, detail="Doctor not found")
    return doctor


@app.post("/doctors", response_model=DoctorOut, status_code=201)
def add_doctor(
    body: DoctorIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    doctor = models.Doctor(user_id=user.id, **body.model_dump())
    db.add(doctor)
    db.commit()
    db.refresh(doctor)
    return doctor


@app.get("/doctors", response_model=list[DoctorOut])
def list_doctors(
    q: Optional[str] = None,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    query = db.query(models.Doctor).filter(models.Doctor.user_id == user.id)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(
            or_(
                models.Doctor.name.ilike(like),
                models.Doctor.speciality.ilike(like),
                models.Doctor.clinic.ilike(like),
            )
        )
    return query.order_by(func.lower(models.Doctor.name)).all()


@app.put("/doctors/{doctor_id}", response_model=DoctorOut)
def update_doctor(
    doctor_id: int,
    body: DoctorIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    doctor = find_doctor(db, user, doctor_id)
    for key, value in body.model_dump().items():
        setattr(doctor, key, value)
    db.commit()
    db.refresh(doctor)
    return doctor


@app.delete("/doctors/{doctor_id}", status_code=204)
def delete_doctor(
    doctor_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    doctor = find_doctor(db, user, doctor_id)
    db.query(models.Prescription).filter(models.Prescription.doctor_id == doctor.id).update(
        {"doctor_id": None}
    )
    db.delete(doctor)
    db.commit()




UPLOAD_DIR = "uploads"
MAX_BYTES = 10 * 1024 * 1024
FILE_SIGNATURES = {
    ".jpg": b"\xff\xd8\xff",
    ".jpeg": b"\xff\xd8\xff",
    ".png": b"\x89PNG\r\n\x1a\n",
    ".pdf": b"%PDF-",
}


def find_prescription(db: Session, user: models.User, prescription_id: int):
    prescription = (
        db.query(models.Prescription)
        .filter(models.Prescription.id == prescription_id, models.Prescription.user_id == user.id)
        .first()
    )
    if prescription is None:
        raise HTTPException(status_code=404, detail="Prescription not found")
    return prescription


@app.post("/prescriptions", response_model=PrescriptionOut, status_code=201)
async def add_prescription(
    background_tasks: BackgroundTasks,
    prescription_date: date = Form(...),
    doctor_id: Optional[int] = Form(None),
    notes: Optional[str] = Form(None),
    file: Optional[UploadFile] = File(None),
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if prescription_date > date.today():
        raise HTTPException(status_code=422, detail="Prescription date cannot be in the future")
    
    if doctor_id == 0:
        doctor_id = None
        
    if doctor_id is not None:
        find_doctor(db, user, doctor_id)

    saved_path = None
    
    if file is not None and file.filename:
        require_consent(db, user.id)        # the photo goes to Google, so the person must have agreed
        extension = os.path.splitext(file.filename)[1].lower()
        
        signature = FILE_SIGNATURES.get(extension)
        if signature is None:
            raise HTTPException(status_code=400, detail="Upload a JPG, PNG or PDF file")

        data = await file.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="File is larger than 10 MB")
        if not data.startswith(signature):
            raise HTTPException(status_code=400, detail="The file content does not match its type")

        # folder = os.path.join(UPLOAD_DIR, str(user.id))
        # os.makedirs(folder, exist_ok=True)
        # saved_path = os.path.join(folder, uuid.uuid4().hex + extension)
        # with open(saved_path, "wb") as f:
        #     f.write(data)
        
        saved_path = photos.save(db, user.id, data, extension, UPLOAD_DIR)

    prescription = models.Prescription(
        user_id=user.id,
        doctor_id=doctor_id,
        prescription_date=prescription_date,
        notes=notes,
        file_path=saved_path,
        reading_status="reading" if saved_path else "none",
    )
    db.add(prescription)
    db.commit()
    db.refresh(prescription)
    if saved_path:
        try:
            reserve_read(db, user.id, prescription.id)
        except LimitReached as limit:
            # The file is kept. The screen shows the error and the person can add medicines by hand.
            prescription.reading_status = "failed"
            prescription.reading_error = limit.message
            db.commit()
            db.refresh(prescription)
        else:
            reading_job.schedule_reading(background_tasks, prescription.id)
    return prescription



@app.get("/prescriptions", response_model=list[PrescriptionOut])
def list_prescriptions(
    doctor_id: Optional[int] = None,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    reading_job.expire_stale_readings(db, user.id)

    manual_parent = db.query(models.Medicine.id).filter(models.Medicine.prescription_id == models.Prescription.id, models.Medicine.manual_entry.is_(True)).exists()
    query = db.query(models.Prescription).filter(models.Prescription.user_id == user.id, ~manual_parent)
    if doctor_id is not None:
        query = query.filter(models.Prescription.doctor_id == doctor_id)
    return query.order_by(
        models.Prescription.prescription_date.desc(), models.Prescription.id.desc()
    ).all()

@app.get("/prescriptions/{prescription_id}/file")
def get_prescription_file(
    prescription_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prescription = find_prescription(db, user, prescription_id)
    if photos.is_db_key(prescription.file_path):
        data = photos.read(db, prescription.file_path)
        if data is None:
            raise HTTPException(status_code=404, detail="No file for this prescription")
        return Response(content=data, media_type=photos.media_type(prescription.file_path),
                        headers={"X-Content-Type-Options": "nosniff"})
    if not prescription.file_path or not os.path.exists(prescription.file_path):
        raise HTTPException(status_code=404, detail="No file for this prescription")
    return FileResponse(prescription.file_path)

@app.delete("/prescriptions/{prescription_id}", status_code=204)
def delete_prescription(
    prescription_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prescription = find_prescription(db, user, prescription_id)
    # if prescription.file_path and os.path.exists(prescription.file_path):
    #     os.remove(prescription.file_path)
    photos.remove(db, prescription.file_path)
    doses.forget_medicines(db, [i for (i,) in db.query(models.Medicine.id).filter(models.Medicine.prescription_id == prescription.id)])
    db.query(models.Medicine).filter(models.Medicine.prescription_id == prescription.id).delete()
    db.delete(prescription)
    db.commit()


    

def fill_dates(data: dict, prescription_date: date) -> dict:
    """Start defaults to the prescription date. End is the last day of the course."""
    if data["start_date"] is None:
        data["start_date"] = prescription_date
    if data["end_date"] is None and data["duration_days"] is not None:
        data["end_date"] = data["start_date"] + timedelta(days=data["duration_days"] - 1)
    if data["end_date"] is not None and data["end_date"] < data["start_date"]:
        raise HTTPException(status_code=422, detail="End date cannot be before the start date")
    return data


def find_medicine(db: Session, user: models.User, medicine_id: int):
    medicine = (
        db.query(models.Medicine)
        .filter(models.Medicine.id == medicine_id, models.Medicine.user_id == user.id)
        .first()
    )
    if medicine is None:
        raise HTTPException(status_code=404, detail="Medicine not found")
    return medicine


@app.post(
    "/prescriptions/{prescription_id}/medicines",
    response_model=MedicineOut,
    status_code=201,
)
def add_medicine(
    prescription_id: int,
    body: MedicineIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prescription = find_prescription(db, user, prescription_id)
    data = fill_dates(body.model_dump(), prescription.prescription_date)

    medicine = models.Medicine(
        user_id=user.id, prescription_id=prescription.id, confirmed=True, **data
    )
    if "salt_name" in body.model_fields_set:
        medicine.salt_name = body.salt_name
        medicine.salt_source = PATIENT if (body.salt_name or "").strip() else None      # typed by the person
    else:
        medicine.salt_name, medicine.salt_source = product_lookup.identify(db, medicine.name)    # brand table or a known salt name
    db.add(medicine)
    db.commit()
    db.refresh(medicine)
    return medicine


@app.get("/prescriptions/{prescription_id}/medicines", response_model=list[MedicineOut])
def list_prescription_medicines(
    prescription_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prescription = find_prescription(db, user, prescription_id)
    return (
        db.query(models.Medicine)
        .filter(models.Medicine.prescription_id == prescription.id)
        .order_by(models.Medicine.id)
        .all()
    )


@app.get("/medicines/current", response_model=list[MedicineOut])
def current_medicines(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Medicines the patient is taking now: confirmed, not stopped, course not ended (see medstate.py)."""
    rows = (
        db.query(models.Medicine)
        .filter(models.Medicine.user_id == user.id, models.Medicine.confirmed.is_(True))
        .order_by(models.Medicine.start_date.desc(), models.Medicine.id.desc())
        .all()
    )
    return [m for m in rows if medstate.is_active(m, date.today())]


@app.post("/medicines/{medicine_id}/stop", response_model=MedicineOut)
def stop_medicine(
    medicine_id: int,
    body: Optional[StopIn] = None,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """The patient stopped taking this medicine. It stays in the history; reminders stop; the safety check
    keeps counting it only while it may still be in the body."""
    medicine = find_medicine(db, user, medicine_id)
    try:
        medstate.stop(medicine, on=body.stopped_on if body else None)
    except medstate.StateError as problem:
        raise HTTPException(status_code=problem.status_code, detail=problem.message)
    db.commit()
    db.refresh(medicine)
    return medicine


@app.post("/medicines/{medicine_id}/resume", response_model=MedicineOut)
def resume_medicine(
    medicine_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Undo a stop that was pressed by mistake."""
    medicine = find_medicine(db, user, medicine_id)
    try:
        medstate.resume(medicine)
    except medstate.StateError as problem:
        raise HTTPException(status_code=problem.status_code, detail=problem.message)
    db.commit()
    db.refresh(medicine)
    return medicine


@app.put("/medicines/{medicine_id}", response_model=MedicineOut)
def update_medicine(
    medicine_id: int,
    body: MedicineIn,
    confirm: bool = False,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Edit a medicine. Add ?confirm=true to also confirm it, in one step."""
    medicine = find_medicine(db, user, medicine_id)
    prescription = find_prescription(db, user, medicine.prescription_id)
    manual_medicines.validate_name(body.name)
    data = body.model_dump()
    if not medicine.manual_entry and not medicine.autofill_json:
        data = fill_dates(data, prescription.prescription_date)
    elif data["end_date"] is None and data["start_date"] and data["duration_days"]:
        data["end_date"] = data["start_date"] + timedelta(days=data["duration_days"] - 1)
    if (medicine.autofill_json and data.get('start_date') and data.get('end_date') and data.get('duration_days') and
            (data['end_date'] - data['start_date']).days + 1 != data['duration_days']):
        raise HTTPException(status_code=422, detail='Duration and treatment dates conflict. Review the prescription before saving.')
    for optional in ("salt_name", "instructions"):
        if optional not in body.model_fields_set:
            data.pop(optional, None)
    if body.name.strip().lower() in {"", "(unreadable)", "[unclear]", "not specified", "?"}:
        raise HTTPException(status_code=422, detail="Enter the medicine name from the prescription.")
    smart_autofill.edited(medicine, data, body.model_fields_set)
    old_name = medicine.name
    stopped_end = medicine.end_date if medicine.stopped_on else None     # an edit must not undo a stop

    for key, value in data.items():
        setattr(medicine, key, value)
    if medicine.stopped_on:
        medicine.end_date = stopped_end
        
    matcher = matcher_for(db)
    
    if "salt_name" in body.model_fields_set:
        medicine.salt_name = body.salt_name or None
        medicine.salt_source = PATIENT if medicine.salt_name else None
    elif not medicine.salt_name:
        medicine.salt_name, medicine.salt_source = product_lookup.identify(db, medicine.name)
        
    elif medicine.name != old_name and medicine.salt_name == matcher.exact_salt(old_name):
        # The name changed and the salt only followed the old name: it follows the new name (or goes, if none matches).
        medicine.salt_name, medicine.salt_source = product_lookup.identify(db, medicine.name)
        
        
    if not medicine.confirmed:
        # The person has looked at it, so the warning flag is cleared.
        medicine.unclear = False
        medicine.problems_text = None
        if confirm:
            medicine.confirmed = True

    db.commit()
    db.refresh(medicine)
    return medicine

@app.delete("/medicines/{medicine_id}", status_code=204)
def delete_medicine(
    medicine_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    medicine = find_medicine(db, user, medicine_id)
    parent_id, was_manual = medicine.prescription_id, medicine.manual_entry
    doses.forget_medicines(db, [medicine.id])
    db.delete(medicine)
    db.flush()
    if was_manual and not db.query(models.Medicine.id).filter_by(prescription_id=parent_id).first():
        parent = find_prescription(db, user, parent_id)
        if parent.file_path is None and parent.notes == "Manual medicine record":
            db.delete(parent)
    db.commit()
    


@app.get("/prescriptions/{prescription_id}", response_model=PrescriptionOut)
def get_prescription(
    prescription_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    # return find_prescription(db, user, prescription_id)
    reading_job.expire_stale_readings(db, user.id)
    return find_prescription(db, user, prescription_id)


@app.post("/prescriptions/{prescription_id}/read", response_model=PrescriptionOut, status_code=202)
def read_again(
    prescription_id: int,
    background_tasks: BackgroundTasks,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    prescription = find_prescription(db, user, prescription_id)
    # if not prescription.file_path or not os.path.exists(prescription.file_path):
    reading_job.expire_stale_readings(db, user.id)
    if not photos.exists(db, prescription.file_path):
        
        raise HTTPException(status_code=400, detail="This prescription has no file to read")
    
    require_consent(db, user.id)
    
    
    claimed = db.query(models.Prescription).filter(
        models.Prescription.id == prescription.id,
        models.Prescription.reading_status != "reading",
    ).update({"reading_status": "reading", "list_confirmed": False, "reading_error": None}, synchronize_session=False)
    if not claimed:
        raise HTTPException(status_code=409, detail="This prescription is already being read. Wait for it to finish.")
    
    try:
        reserve_read(db, user.id, prescription.id)
    except LimitReached as limit:
        raise HTTPException(status_code=429, detail=limit.message)

    prescription.list_confirmed = False
    prescription.reading_status = "reading"
    
    prescription.reading_error = None
    db.commit()
    db.refresh(prescription)
    reading_job.schedule_reading(background_tasks, prescription.id)
    return prescription




def confirm_as_read(medicine: models.Medicine, prescription: models.Prescription):
    """Confirm a medicine exactly as it was read. A clear duration is turned into dates."""
    data = {
        "start_date": medicine.start_date,
        "end_date": medicine.end_date,
        "duration_days": medicine.duration_days,
    }
    if data["duration_days"] is None and data["end_date"] is None:
        data["duration_days"] = (smart_autofill.duration_days(medicine.duration_text) if medicine.autofill_json else suggest_days(medicine.duration_text))
    if not medicine.manual_entry and not medicine.autofill_json:
        data = fill_dates(data, prescription.prescription_date)
    elif data["start_date"] and data["end_date"] is None and data["duration_days"]:
        data["end_date"] = data["start_date"] + timedelta(days=data["duration_days"] - 1)
    for key, value in data.items():
        setattr(medicine, key, value)
    medicine.confirmed = True
    medicine.unclear = False
    medicine.problems_text = None


@app.post("/medicines/{medicine_id}/confirm", response_model=MedicineOut)
def confirm_medicine(
    medicine_id: int,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    medicine = find_medicine(db, user, medicine_id)
    prescription = find_prescription(db, user, medicine.prescription_id)

    if medicine.confirmed:
        raise HTTPException(status_code=409, detail="This medicine is already confirmed")
    if medicine.unclear or medicine.name == "(unreadable)":
        raise HTTPException(
            status_code=409,
            detail="This medicine was flagged. Check it against the photo, then use "
            "PUT /medicines/{id}?confirm=true with the correct details.",
        )

    confirm_as_read(medicine, prescription)
    db.commit()
    db.refresh(medicine)
    return medicine


@app.post("/prescriptions/{prescription_id}/confirm", response_model=PrescriptionOut)
def confirm_list(
    prescription_id: int,
    body: ConfirmListIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """The person says: I checked the photo, every medicine is listed and correct."""
    prescription = find_prescription(db, user, prescription_id)

    if prescription.reading_status == "reading":
        raise HTTPException(status_code=409, detail="The prescription is still being read")
    if not body.nothing_is_missing:
        raise HTTPException(
            status_code=400,
            detail="Check the photo for missing medicines first. Add any that are missing.",
        )

    waiting = (
        db.query(models.Medicine)
        .filter(models.Medicine.prescription_id == prescription.id, models.Medicine.confirmed.is_(False))
        .all()
    )
    if not waiting and not db.query(models.Medicine.id).filter_by(prescription_id=prescription.id).first():
        raise HTTPException(status_code=409, detail="Add at least one medicine before confirming.")
    flagged = [m for m in waiting if m.unclear or m.name == "(unreadable)"]
    if flagged:
        ids = ", ".join(str(m.id) for m in flagged)
        raise HTTPException(
            status_code=409,
            detail=f"{len(flagged)} medicine(s) are flagged (ids: {ids}). Check them first.",
        )

    for medicine in waiting:
        confirm_as_read(medicine, prescription)
    prescription.list_confirmed = True
    db.commit()
    db.refresh(prescription)
    return prescription




@app.put("/medicines/{medicine_id}/salt", response_model=MedicineOut)
def set_salt(
    medicine_id: int,
    body: SaltIn,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Set the salt (active ingredient) by hand. Send null or an empty text to clear it.
    Saving a salt here is the person checking or correcting it, so it is recorded as 'patient'."""
    medicine = find_medicine(db, user, medicine_id)
    medicine.salt_name = body.salt_name or None
    medicine.salt_source = PATIENT if medicine.salt_name else None
    db.commit()
    db.refresh(medicine)
    return medicine


@app.get("/safety/check", response_model=SafetyReport)
def safety_check(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Checks medicines, allergies, illnesses and timing. Also lists the facts we are missing (questions)."""
    report = check_for_user(db, user.id)
    report.questions = questions_for_user(db, user.id)
    return report



@app.get("/safety/explain", response_model=ExplainedReport)
def safety_explain(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """The safety report in simple words. Also lists the facts we are missing (questions)."""
    # explained = explain_for_user(db, user.id)
    explained = explain_for_user(db, user.id, ai_allowed=has_consent(db, user.id))
    explained.questions = questions_for_user(db, user.id)
    return explained


@app.get("/questions", response_model=list[Question])
def open_questions(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Facts we are missing, which the patient can answer."""
    return questions_for_user(db, user.id)


@app.post("/questions/answer", response_model=AnswerSaved)
def answer_question(body: AnswerIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Saves the patient's answer (marked 'told by the patient') and returns the questions still open."""
    try:
        saved = save_answer(db, user.id, body)
    except AnswerError as problem:
        raise HTTPException(status_code=problem.status, detail=problem.message)
    return AnswerSaved(saved=saved, source="told by the patient", remaining=questions_for_user(db, user.id))


@app.get("/answers", response_model=list[AnswerOut])
def told_by_the_patient(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Everything the patient told us through the questions, newest first."""
    return list_answers(db, user.id)


@app.get("/brands/lookup", response_model=BrandLookup)
def brand_lookup(
    name: str = Query(..., min_length=1, max_length=200),
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Which salt does this medicine name stand for? A 'close' match is only a suggestion.
    match.verified says whether the mapping comes from a manufacturer or official source. If several products share the
    name with different salts, there is no match and ambiguous_salts lists the choices."""
    import product_lookup
    try:
        result = product_lookup.brand_lookup(db, name)
    except ValueError as error:
        raise HTTPException(422, str(error))
    db.commit()  # Only public product evidence is cached; patient medicine records are unchanged.
    return result


@app.get("/reading/usage", response_model=ReadingUsage)
def reading_usage(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """How many prescription readings this person has used today, and how many are left."""
    return usage_for(db, user.id)

@app.get("/consent", response_model=ConsentStatus)
def get_consent(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """The consent text for AI features, and whether this person has accepted it."""
    return consent_status(db, user.id)


@app.post("/consent", response_model=ConsentStatus)
def accept_consent(body: ConsentIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return give_consent(db, user.id, body)


@app.delete("/consent", status_code=204)
def withdraw_my_consent(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    withdraw_consent(db, user.id)


@app.post("/me/delete", response_model=DeleteResult)
def delete_my_data(
    body: DeleteIn,
    request: Request,
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Deletes the person and ALL their data and photos for good. The password is asked again."""
    key = login_key(request, user.email)
    refuse_if_blocked(login_failures, key)
    if len(body.password.encode()) > 72 or not verify_password(body.password, user.hashed_password):
        login_failures.hit(key)
        raise HTTPException(status_code=401, detail="Wrong password")
    login_failures.reset(key)
    return DeleteResult(deleted=True, removed=delete_everything(db, user, UPLOAD_DIR))

@app.get("/timeline", response_model=list[TimelineEvent])
def timeline(
    kind: Optional[Literal["prescription", "lab", "condition_started", "condition_resolved"]] = None,
    from_date: Optional[date] = None,
    to_date: Optional[date] = None,
    limit: int = Query(100, ge=1, le=500),
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Prescriptions, test results and illnesses in one list, newest first."""
    if from_date and to_date and from_date > to_date:
        raise HTTPException(status_code=422, detail="from_date is after to_date")
    return build_timeline(db, user.id, kind, from_date, to_date, limit)


@app.get("/search", response_model=list[SearchHit])
def search(
    q: str = Query(..., min_length=2, max_length=100),
    limit: int = Query(50, ge=1, le=200),
    user: models.User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Looks for the words in medicines, prescriptions, doctors, illnesses, allergies and test results."""
    return search_records(db, user.id, q, limit)


@app.get("/summary", response_model=Summary)
def summary(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """A short written history of this person, made by the app (no AI)."""
    return build_summary(db, user.id)

@app.get("/safety/alternatives", response_model=list[AlternativeItem])
def safety_alternatives(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """For each medicine with a warning: other medicines of the same group that pass every check. Ask a doctor first."""
    return alternatives_for_user(db, user.id)


# ---------------------------------------------------------------- Brick 34: emergency card, reminders, vaccines

@app.post("/emergency-contacts", response_model=ContactOut, status_code=201)
def add_emergency_contact(body: ContactIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Someone to call in an emergency. Up to 5."""
    try:
        return add_contact(db, user.id, body)
    except ContactError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message)


@app.get("/emergency-contacts", response_model=list[ContactOut])
def get_emergency_contacts(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return list_contacts(db, user.id)


@app.delete("/emergency-contacts/{contact_id}", status_code=204)
def delete_emergency_contact(contact_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    row = (db.query(models.EmergencyContact)
           .filter(models.EmergencyContact.id == contact_id, models.EmergencyContact.user_id == user.id).first())
    if row is None:
        raise HTTPException(status_code=404, detail="Emergency contact not found")
    db.delete(row)
    db.commit()


@app.get("/emergency-card", response_model=EmergencyCard)
def emergency_card(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Allergies, long-term illnesses, medicines now, doctors and contacts on one page, plus the same as plain text."""
    return build_card(db, user.id)


@app.get("/reminders", response_model=list[Reminder])
def reminders(on_date: Optional[date] = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Courses ending soon, medicines waiting to be confirmed, open questions and vaccines that are due."""
    return build_reminders(db, user.id, on_date)


@app.get("/reminders/today", response_model=TodayPlan)
def reminders_today(on_date: Optional[date] = None, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Today's medicines by time of day, read from the frequency written on the prescription."""
    return todays_plan(db, user.id, on_date)


@app.get("/vaccines/schedule", response_model=list[ScheduleItem])
def vaccine_schedule():
    """The official national schedule table (infants, children, pregnant women). No login needed: it has no personal data."""
    return default_schedule()


@app.get("/vaccines", response_model=VaccineReport)
def vaccines(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """What is given, due or upcoming for this person, from age, pregnancy and the doses they saved."""
    return build_vaccine_status(db, user.id)


@app.post("/vaccinations", response_model=VaccinationOut, status_code=201)
def add_vaccination(body: VaccinationIn, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    """Save a dose the person had. vaccine_code comes from GET /vaccines/schedule."""
    try:
        return add_record(db, user.id, body)
    except VaccineError as error:
        raise HTTPException(status_code=error.status_code, detail=error.message)


@app.get("/vaccinations", response_model=list[VaccinationOut])
def get_vaccinations(user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    return list_records(db, user.id)


@app.delete("/vaccinations/{vaccination_id}", status_code=204)
def delete_vaccination(vaccination_id: int, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    row = (db.query(models.Vaccination)
           .filter(models.Vaccination.id == vaccination_id, models.Vaccination.user_id == user.id).first())
    if row is None:
        raise HTTPException(status_code=404, detail="Vaccination not found")
    db.delete(row)
    db.commit()
