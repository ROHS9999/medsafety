"""Brick 36: fake demo patients.

Everything here is made up. These are not real people and not real prescriptions.
Run from the project folder:
    python demo_data.py            create (or refresh) the demo patients, then print what the app finds for each
    python demo_data.py verify     only print that check
    python demo_data.py reset      delete the demo patients and all their data
Every demo patient logs in with the email below and the password  Demo@12345

The dates are always relative to today, so the demo works on any day.
The medicine names and the tables are starter data marked 'verify': the demo shows how the app behaves
with them. It is not a medical statement.
"""
import sys
from datetime import date, datetime, timedelta, timezone

import models
import privacy
from brands import matcher_for
from safety import check_for_user
from questions import questions_for_user
from security import hash_password

DEMO_PASSWORD = "Demo@12345"
UPLOAD_DIR = "uploads"


def demo_patients() -> list:
    """The fake patients. Each shows different things the app can do."""
    return [
        {   # an allergy warning and a medicine-with-medicine warning
            "email": "meera.demo@example.com",
            "profile": {"full_name": "Meera Sharma", "age": 34, "sex": "female", "blood_group": "B+",
                        "is_pregnant": False, "kidney_egfr": 90},
            "conditions": [("Hypertension", "moderate", "chronic", "ongoing", 2000)],
            "allergies": [("Penicillin", "Rash", "moderate")],
            "labs": [("Hemoglobin", 11.2, "g/dL", 30, 12, 15.5)],
            "doctor": ("Dr. Rao", "General physician", "City Clinic", "+91 98765 43210"),
            "prescriptions": [(2, "Fever and pain", [
                ("Ecosprin 75", "75 mg", "1-0-0", 2, 30, "Aspirin"),
                ("Warf 5", "5 mg", "0-0-1", 2, 30, "Warfarin"),
                ("Augmentin 625", "625 mg", "1-0-1", 2, 5, "Amoxicillin + Clavulanic acid"),
            ])],
        },
        {   # missing facts, so the app asks questions; illness rules
            "email": "ravi.demo@example.com",
            "profile": {"full_name": "Ravi Kumar", "age": 58, "sex": "male", "blood_group": "O+"},
            "conditions": [("Chronic kidney disease", "moderate", "chronic", "ongoing", 900),
                           ("Diabetes", "moderate", "chronic", "ongoing", 1500),
                           ("Asthma", "mild", "acute", "ongoing", 60)],
            "allergies": [],
            "labs": [("Fasting glucose", 150, "mg/dL", 10, 70, 100)],
            "doctor": ("Dr. Mehta", "Diabetologist", "Care Hospital", None),
            "prescriptions": [(1, "Pain and sugar", [
                ("Brufen 400", "400 mg", "1-1-1", 1, 5, "Ibuprofen"),
                ("Glycomet 500", "500 mg", "1-0-1", 1, 30, "Metformin"),
                ("Pan 40", "40 mg", "1-0-0", 1, 10, "Pantoprazole"),
            ])],
        },
        {   # pregnancy rules
            "email": "sita.demo@example.com",
            "profile": {"full_name": "Sita Devi", "age": 27, "sex": "female", "blood_group": "A+",
                        "is_pregnant": True, "kidney_egfr": 95},
            "conditions": [],
            "allergies": [],
            "labs": [],
            "doctor": ("Dr. Nair", "Gynaecologist", "Mother Care", None),
            "prescriptions": [(1, "Back pain and blood pressure", [
                ("Brufen 400", "400 mg", "1-0-1", 1, 3, "Ibuprofen"),
                ("Telmisartan 40 mg", "40 mg", "1-0-0", 1, 30, "Telmisartan"),
            ])],
        },
        {   # the same salt twice, timing (an earlier course may still act), and a partly checked combination
            "email": "arjun.demo@example.com",
            "profile": {"full_name": "Arjun Patel", "age": 45, "sex": "male", "blood_group": "AB+", "kidney_egfr": 88},
            "conditions": [],
            "allergies": [],
            "labs": [],
            "doctor": ("Dr. Rao", "General physician", "City Clinic", None),
            "prescriptions": [
                (33, "Earlier course", [("Ecosprin 75", "75 mg", "1-0-0", 33, 30, "Aspirin")]),
                (0, "New prescription", [
                    ("Warf 5", "5 mg", "0-0-1", 0, 30, "Warfarin"),
                    ("Dolo 650", "650 mg", "1-1-1", 0, 3, "Paracetamol"),
                    ("Crocin 500", "500 mg", "1-0-1", 0, 3, "Paracetamol"),
                    ("Combiflam", None, "1-0-1", 0, 3, "Ibuprofen + Paracetamol"),
                    ("Neurokind LC", None, "1-0-0", 0, 30, "Levocarnitine + Folic acid + Methylcobalamin"),
                ]),
            ],
        },
    ]


# What each patient should show. Each line: (email, what we expect, test on the safety report and the open questions).
EXPECTED = [
    ("meera.demo@example.com", "Allergy: Augmentin is in the penicillin family",
     lambda r, q: any(w.medicine == "Augmentin 625" and w.match == "same family" for w in r.allergy_warnings)),
    ("meera.demo@example.com", "Interaction: Ecosprin 75 with Warf 5",
     lambda r, q: any({i.medicine_a, i.medicine_b} == {"Ecosprin 75", "Warf 5"} for i in r.interactions)),
    ("ravi.demo@example.com", "Question: the app asks for the kidney value",
     lambda r, q: any(x.key == "kidney_egfr" for x in q)),
    ("ravi.demo@example.com", "Question: is the asthma still going on?",
     lambda r, q: any(x.key == "condition_ongoing" for x in q)),
    ("ravi.demo@example.com", "Illness rule: Brufen with kidney disease",
     lambda r, q: any(w.medicine == "Brufen 400" and w.illness == "kidney problems" for w in r.illness_warnings)),
    ("sita.demo@example.com", "Pregnancy: Brufen",
     lambda r, q: any(w.medicine == "Brufen 400" and w.illness == "pregnancy" for w in r.illness_warnings)),
    ("sita.demo@example.com", "Pregnancy: Telmisartan (Avoid)",
     lambda r, q: any(w.medicine == "Telmisartan 40 mg" and w.level == "Avoid" for w in r.illness_warnings)),
    ("arjun.demo@example.com", "Same salt twice: paracetamol",
     lambda r, q: any("paracetamol" in d.salt.lower() for d in r.duplicates)),
    ("arjun.demo@example.com", "Timing: the earlier aspirin course may still act",
     lambda r, q: bool(r.still_in_body) or any(i.timing for i in r.interactions)),
    ("arjun.demo@example.com", "Not fully checked: Neurokind LC",
     lambda r, q: any(n.name == "Neurokind LC" for n in r.not_checked)),
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def demo_emails() -> list:
    return [p["email"] for p in demo_patients()]


def reset_demo(db, upload_dir: str = UPLOAD_DIR) -> int:
    """Deletes the demo patients, with the same code as 'delete my data'. Other users are not touched."""
    removed = 0
    for user in db.query(models.User).filter(models.User.email.in_(demo_emails())).all():
        privacy.delete_everything(db, user, upload_dir)
        removed += 1
    return removed


def build_demo(db, today: date = None, upload_dir: str = UPLOAD_DIR) -> dict:
    """Creates the demo patients again from scratch. Returns {email: user id}."""
    today = today or date.today()
    reset_demo(db, upload_dir)
    matcher = matcher_for(db)
    ids = {}
    for patient in demo_patients():
        user = models.User(email=patient["email"], hashed_password=hash_password(DEMO_PASSWORD))
        db.add(user)
        db.flush()
        db.add(models.Profile(user_id=user.id, **patient["profile"]))
        for name, severity, acuity, status, days_ago in patient["conditions"]:
            db.add(models.Condition(user_id=user.id, name=name, severity=severity, acuity_type=acuity, status=status,
                                    diagnosed_date=today - timedelta(days=days_ago)))
        for substance, reaction, severity in patient["allergies"]:
            db.add(models.Allergy(user_id=user.id, substance=substance, reaction=reaction, severity=severity))
        for test, value, unit, days_ago, low, high in patient["labs"]:
            db.add(models.LabResult(user_id=user.id, test_name=test, value=value, unit=unit,
                                    taken_on=today - timedelta(days=days_ago), reference_low=low, reference_high=high))
        doctor_name, speciality, clinic, phone = patient["doctor"]
        doctor = models.Doctor(user_id=user.id, name=doctor_name, speciality=speciality, clinic=clinic, phone=phone)
        db.add(doctor)
        db.flush()
        for days_ago, notes, medicines in patient["prescriptions"]:
            prescription = models.Prescription(user_id=user.id, doctor_id=doctor.id, notes=notes,
                                               prescription_date=today - timedelta(days=days_ago),
                                               reading_status="none", list_confirmed=True)
            db.add(prescription)
            db.flush()
            for name, strength, frequency, start_days_ago, days, salt in medicines:
                start = today - timedelta(days=start_days_ago)
                db.add(models.Medicine(
                    user_id=user.id, prescription_id=prescription.id, name=name, strength=strength,
                    frequency=frequency, duration_days=days, start_date=start,
                    end_date=start + timedelta(days=days - 1),
                    salt_name=matcher.exact_salt(name) or salt, confirmed=True))
        db.add(models.Consent(user_id=user.id, version=privacy.CONSENT_VERSION, accepted_at=utc_now()))
        ids[patient["email"]] = user.id
    db.commit()
    return ids


def verify_demo(db, today: date = None) -> list:
    """Runs the real safety check for each demo patient. Returns [(email, what we expect, True or False)]."""
    today = today or date.today()
    users = {u.email: u.id for u in db.query(models.User).filter(models.User.email.in_(demo_emails())).all()}
    results = []
    for email, expected, test in EXPECTED:
        if email not in users:
            results.append((email, expected, False))
            continue
        report = check_for_user(db, users[email], today=today)
        questions = questions_for_user(db, users[email], today=today)
        results.append((email, expected, bool(test(report, questions))))
    return results


def print_check(results: list) -> None:
    print("\nWhat the app finds for each demo patient:")
    for email, expected, fired in results:
        print(f"  [{'OK' if fired else 'NOT FOUND'}] {email.split('@')[0]}: {expected}")
    missing = [r for r in results if not r[2]]
    if missing:
        print(f"\n{len(missing)} expected result(s) NOT FOUND. A missing interaction usually means the pair is not in "
              "the interaction data (python load_interactions.py), or the names differ. Check the names in demo_data.py.")


if __name__ == "__main__":
    from database import SessionLocal

    command = sys.argv[1] if len(sys.argv) > 1 else "create"
    with SessionLocal() as session:
        if command == "reset":
            print(f"Deleted {reset_demo(session)} demo patient(s).")
        elif command == "verify":
            print_check(verify_demo(session))
        else:
            build_demo(session)
            print("Demo patients created. Password for all of them:", DEMO_PASSWORD)
            for email in demo_emails():
                print("  ", email)
            print_check(verify_demo(session))
