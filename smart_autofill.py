"""Literal prescription data -> conservative structured draft. No clinical defaults."""
import json
import re
from datetime import date, datetime, timedelta

VERSION = 'smart-v1'
EXTRA_FIELDS = ('dosage_form', 'active_ingredients', 'route', 'start_date', 'end_date', 'instructions')
FORM = {'t.': 'tablet', 'tab': 'tablet', 'tab.': 'tablet', 'tablet': 'tablet', 'tablets': 'tablet',
        'c.': 'capsule', 'cap': 'capsule', 'cap.': 'capsule', 'capsule': 'capsule', 'capsules': 'capsule',
        'syr': 'syrup', 'syr.': 'syrup', 'syp.': 'syrup', 'inj': 'injection', 'inj.': 'injection', 'syp': 'syrup', 'syrup': 'syrup', 'suspension': 'suspension', 'injection': 'injection', 'drops': 'drops'}

def metadata(m):
    try:
        value = json.loads(getattr(m, 'autofill_json', None) or '{}')
        return value if isinstance(value, dict) else {}
    except (ValueError, TypeError):
        return {}

def duration_days(text):
    match = re.fullmatch(r'(?:(?:x|for)\s*)?(\d+)\s*(days?|d|weeks?|wks?|wk|w)', (text or '').lower().strip())
    if not match:
        return None
    days = int(match[1]) * (7 if match[2].startswith('w') else 1)
    return days if 1 <= days <= 3650 else None

def explicit_date(text):
    if not text:
        return None
    value = text.strip()
    try:
        return date.fromisoformat(value)
    except ValueError:
        pass
    for fmt in ('%d %B %Y', '%d %b %Y', '%B %d, %Y', '%b %d, %Y'):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            pass
    match = re.fullmatch(r'(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})', value)
    if match and int(match[1]) > 12:
        try:
            return date(int(match[3]), int(match[2]), int(match[1]))
        except ValueError:
            pass
    return None

def prepare(med, matcher):
    """Only validated literal fields enter here. Uncertain fields are removed, originals retained."""
    from checker import is_written, fix_dashes
    raw = {k: getattr(med, k, None) for k in ('name', 'strength', 'dose', 'frequency', 'duration') + EXTRA_FIELDS}
    uncertain = set(getattr(med, 'uncertain_fields', []) or [])
    issues = list(med.problems)
    review = set(uncertain)
    for key in EXTRA_FIELDS:
        if raw[key] and not is_written(raw[key], med.written_text):
            review.add(key)
            issues.append(f'{key.replace("_", " ").capitalize()} was not supported by the written line.')
            raw[key] = None
    if med.unclear and not uncertain:
        review.update(k for k, v in raw.items() if v)
    values = {k: raw[k] if k not in review else None for k in raw}
    # Recover only literal instructions AFTER the complete extracted medicine name.
    # A brand suffix such as OD must not become a prescribing instruction.
    name_at=med.written_text.casefold().find(med.name.casefold())
    tail=med.written_text[name_at+len(med.name):] if name_at>=0 and 'name' not in review else ''
    frequency_hits=list(re.finditer(r'(?<![A-Za-z0-9])(?:OD|QD|BD|BID|TDS|TID|QID|HS|SOS|PRN)(?![A-Za-z0-9])(?:\s+\d{1,2}(?::\d{2})?\s*(?:AM|PM))?',tail,re.I))
    if len(frequency_hits)>1:
        review.add('frequency');values['frequency']=None;issues.append('Multiple written frequency instructions need review.')
    elif not values['frequency'] and 'frequency'not in review and len(frequency_hits)==1:
        values['frequency']=frequency_hits[0][0]
    named_times=re.findall(r'(?<![A-Za-z])(?:morning|afternoon|evening|night|bedtime)(?:(?:\s+and\s+|,\s*)(?:morning|afternoon|evening|night|bedtime))*(?![A-Za-z])',tail,re.I)
    if len(named_times)==1 and not values['frequency'] and 'frequency'not in review:
        values['frequency']=named_times[0]
    for key,pattern in [('route',r'(?<![A-Za-z])PO(?![A-Za-z])'),('duration',r'(?<![A-Za-z0-9])(?:x|for)\s*\d+\s*(?:days?|d|weeks?|wks?|wk|w)(?![A-Za-z])'),('dose',r'(?<![A-Za-z0-9.])\d+(?:\.\d+)?\s*(?:tablets?|tabs?|capsules?|caps?|mL|puffs?|drops?)(?![A-Za-z])')]:
        hits=list(re.finditer(pattern,tail,re.I))
        if not values[key] and key not in review and len(hits)==1:values[key]=hits[0][0]
    form = FORM.get((values['dosage_form'] or '').lower().strip())
    # Dotted shorthand is evidence of form only when actually on this medicine's line.
    if not form and 'dosage_form' not in review:
        prefix = re.match(r'^\s*(T\.|C\.|Tab\.?|Cap\.?|Syr\.?|Syp\.?|Inj\.?)\s+', med.written_text, re.I)
        if prefix:
            form = FORM.get(prefix[1].lower().rstrip('.'), FORM.get(prefix[1].lower()))
    dose = values['dose']
    if dose and re.fullmatch(r'\d+(?:\.\d+)?', dose):
        dose = dose + (' ' + form if form in {'tablet', 'capsule'} else ' unit')
    frequency = fix_dashes(values['frequency']) if values['frequency'] else None
    clock = re.fullmatch(r'(OD|QD|BD|BID|TDS|TID|QID)\s+(\d{1,2})(?::(\d{2}))?\s*(AM|PM)', frequency or '', re.I)
    if clock:
        if clock[1].upper() in {'OD', 'QD'} and 1 <= int(clock[2]) <= 12 and int(clock[3] or 0) < 60:
            hour = int(clock[2]) % 12 + (12 if clock[4].upper() == 'PM' else 0)
            frequency = f'{hour:02d}:{int(clock[3] or 0):02d}'
        else:
            review.add('frequency'); frequency = None
            issues.append('Frequency count and written times need review.')
    # Quantities in patterns are not administration counts; variable quantities need explicit review.
    pattern = re.fullmatch(r'(\d)\s*-\s*(\d)\s*-\s*(\d)(?:\s*-\s*(\d))?', frequency or '')
    if pattern:
        quantities = {int(n) for n in pattern.groups() if n is not None and int(n) > 0}
        if len(quantities) == 1:
            quantity = next(iter(quantities))
            expected = f'{quantity} {form}' if form in {'tablet', 'capsule'} else f'{quantity} unit'
            if dose is None and 'dose' not in review:
                dose = expected
            elif dose and not re.fullmatch(rf'{quantity}(?:\.0+)?\s+(?:{form or "unit"})s?', dose, re.I):
                review.add('dose'); dose = None
                issues.append('Dose quantity conflicts with the written pattern. Check the prescription.')
        else:
            review.add('dose'); dose = None
            issues.append('Different dose quantities in the pattern need review; a single fixed dose cannot represent them.')
    start, end = explicit_date(values['start_date']), explicit_date(values['end_date'])
    for key, parsed in (('start_date', start), ('end_date', end)):
        if values[key] and parsed is None:
            review.add(key); issues.append(f'{key.replace("_", " ").capitalize()} needs an unambiguous date.')
    days = duration_days(values['duration'])
    if values['duration'] and days is None and values['duration'].lower() not in {'continue', 'ongoing', 'long term', 'long-term'}:
        review.add('duration'); issues.append('Duration needs review; it was not converted to a guessed number of days.')
    if start and end and (end < start or (days and (end-start).days+1 != days)):
        review.update(('start_date','end_date','duration')); start = end = None; days = None
        issues.append('The written treatment dates and duration conflict.')
    if start and days and end is None and 'end_date' not in review:
        end = start + timedelta(days=days-1)
    # Product identification belongs to the unified DB-backed lookup after literal parsing.
    salt = source = None
    if values['active_ingredients']:
        salt, source = values['active_ingredients'], 'prescription_written'
    if 'name' in review or 'active_ingredients' in review:
        salt = source = None
    route = values['route']
    if (route or '').upper() == 'PO':
        route = 'oral'
    sources = {k: 'prescription' for k, v in values.items() if v}
    if start and days and not values['end_date']:
        sources['end_date'] = 'calculated from explicit start and duration'
    meta = {'version': VERSION, 'original': med.written_text, 'raw_fields': raw,
            'field_sources': sources, 'dosage_form': form or values['dosage_form'], 'route': route,
            'review_fields': sorted(review), 'product_evidence': None}
    return dict(name=med.name, salt_name=salt, salt_source=source, strength=values['strength'], dose=dose,
                frequency=frequency, duration_text=values['duration'], duration_days=days,
                start_date=start, end_date=end, instructions=values['instructions'],
                written_text=med.written_text, unclear=bool(review or issues), problems_text='\n'.join(issues) or None,
                autofill_json=json.dumps(meta), confirmed=False)

def edited(medicine, data, supplied):
    """Patient edits are explicit review. Preserve evidence separately from patient instructions."""
    meta = metadata(medicine)
    if not meta:
        return
    if data['name'] != medicine.name:
        meta['product_evidence'] = None
        if 'salt_name' not in supplied:
            medicine.salt_name = medicine.salt_source = None
        # The full edit form explicitly submits the currently reviewed strength.
    for key in supplied:
        meta.setdefault('field_sources', {})[key] = 'patient review'
    meta['review_fields'] = []
    medicine.autofill_json = json.dumps(meta)
