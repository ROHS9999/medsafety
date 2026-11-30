"""Short, renewable patient acknowledgements; never a prescribed treatment duration."""
import hashlib
import json
import re
from datetime import date, timedelta
from smart_models import ScheduleAcknowledgement
from smart_autofill import metadata

REVIEW_DAYS = 7  # product review interval; NOT a clinical course length
END_NOTE = 'End date not recorded — please confirm treatment duration with your prescriber.'

def fingerprint(m, times):
    fields = ('id', 'name', 'salt_name', 'strength', 'dose', 'frequency', 'start_date', 'duration_days', 'duration_text', 'instructions')
    return hashlib.sha256(json.dumps({**{k: str(getattr(m, k, None)) for k in fields}, 'times': times or []}, sort_keys=True).encode()).hexdigest()

def rows_for(db, user_id):
    return db.query(ScheduleAcknowledgement).filter_by(user_id=user_id).all()

def valid(m, times, day, rows):
    key = fingerprint(m, times)
    return next((r for r in reversed(rows) if r.medicine_id == m.id and r.fingerprint == key and r.valid_from <= day < r.review_on), None)

def clear_dose(m):
    # Unknown units or variable/contradictory quantities cannot enter this opt-in path.
    valid_quantity = bool(re.fullmatch(r'(?:\d+(?:\.\d+)?|half)\s*(?:tablets?|capsules?|ml|drops?|puffs?|units?)', (m.dose or '').strip(), re.I)) and not metadata(m).get('review_fields')
    if not valid_quantity:
        return False
    from decimal import Decimal
    quantity = Decimal('0.5') if m.dose.lower().strip().startswith('half') else Decimal(re.match(r'\d+(?:\.\d+)?', m.dose.strip())[0])
    if quantity <= 0:
        return False
    pattern = re.fullmatch(r'(\d)\s*-\s*(\d)\s*-\s*(\d)(?:\s*-\s*(\d))?', (m.frequency or '').strip())
    return not pattern or all(Decimal(n) == quantity for n in pattern.groups() if n and int(n) > 0)
