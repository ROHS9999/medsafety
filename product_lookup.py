"""Fixed-host NLM RxNorm retrieval. No language-model claims, retailer promotion or patient instructions."""
import hashlib
import json
import re
import logging
import unicodedata
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import httpx
import brands
from smart_models import ProductCache

class _HideProductQuery(logging.Filter):
    def filter(self, record):
        if any(host in record.getMessage() for host in ('rxnav.nlm.nih.gov', 'torrentpharma.com', 'cipla.com')):
            record.msg, record.args = 'Official product request completed', ()
        return True

logging.getLogger('httpx').addFilter(_HideProductQuery())
BASE = 'https://rxnav.nlm.nih.gov/REST/'
permission_guard = ContextVar('medicine_lookup_permission', default=None)

class LookupConsentWithdrawn(PermissionError):
    pass

def check_permission():
    guard = permission_guard.get()
    if guard is not None and not guard():
        raise LookupConsentWithdrawn('Product lookup consent was withdrawn.')

TTL_DAYS = 30  # cache freshness policy, not medical guidance

def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

def query_key(name):
    return hashlib.sha256(' '.join(name.casefold().split()).encode()).hexdigest()

def validate_query(name):
    name = unicodedata.normalize('NFKC', name).translate(str.maketrans({'–':'-','—':'-'})).strip()
    if not name or len(name) > 120 or not re.search(r'[A-Za-z]', name) or re.search(r'(?<![0-9])[0-9]{7,}(?![0-9])', name) or not re.fullmatch(r'[A-Za-z0-9 .,+%()/\[\]\-µμ]+', name) or re.search(r'\b(?:patient|email|phone|address|born|history|take|daily|prescribed|allergy|my name)\b', name, re.I):
        raise ValueError('Enter only the product name, strength and form from the pack, without personal details or dosing instructions.')
    return name

def get_json(path, params=None):
    # All paths are constructed here from numeric RxCUIs. No caller-supplied URLs or redirects.
    if not re.fullmatch(r'rxcui\.json|rxcui/[0-9]{1,12}/historystatus\.json',path):raise ValueError('Unreviewed terminology path')
    check_permission()
    with httpx.Client(timeout=8,follow_redirects=False,trust_env=False)as client:
        with client.stream('GET',BASE+path,params=params,headers={'Accept':'application/json'})as response:
            response.raise_for_status();data=bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>512_000:raise ValueError('Response too large')
    check_permission()
    return json.loads(data)

def local(name, db):
    table = brands.matcher_for(db).table
    key = brands.normalize(name)
    if key in table.salts:
        official = table.official.get(key, False)
        return {'status': 'exact' if official else 'candidate', 'product_name': table.brands[key],
                'ingredients': [{'name': part.strip(), 'strength': None} for part in table.salts[key].split('+')],
                'formulation': None, 'source': table.sources.get(key), 'source_url': _url(table.sources.get(key, '')),
                'record_id': None, 'verification': 'existing_official_source_mapping' if official else 'unverified_local_candidate',
                'salt_source': 'brand_verified' if official else 'brand_draft', 'retrieved_at': None}
    match = brands.matcher_for(db).find(name)
    if match:
        return {'status':'exact' if match.how=='generic' or (match.how=='brand' and match.verified) else 'candidate','product_name':match.matched_as,
                'ingredients':[{'name':part.strip(),'strength':None}for part in match.salt.split('+')],
                'verification':'named_ingredient' if match.how=='generic' else 'unverified_local_candidate',
                'salt_source':match.salt_source,'source':match.source,'source_url':_url(match.source),
                'legacy_match':match.model_dump(),'identity_scope':'ingredient_mapping','retrieved_at':None}
    return None

def _url(text):
    match = re.search(r'https?://[^\s;,]+', text or '')
    return match[0] if match else None

def _number(value):
    try:
        n = Decimal(str(value))
        return format(n.normalize(), 'f') if n.is_finite() and n > 0 else None
    except (InvalidOperation, ValueError):
        return None

def parse_product(data, record_id):
    if not isinstance(data, dict):
        return None
    history = data.get('rxcuiStatusHistory') or {}
    if not isinstance(history, dict):
        return None
    attributes, meta = history.get('attributes', {}), history.get('metaData', {})
    if not isinstance(attributes, dict) or not isinstance(meta, dict):
        return None
    if meta.get('status') != 'Active' or meta.get('isCurrent') != 'YES' or attributes.get('tty') not in {'SCD', 'SBD'} or str(attributes.get('rxcui')) != record_id:
        return None
    definitions = history.get('definitionalFeatures', {})
    if not isinstance(definitions, dict):
        return None
    forms = definitions.get('doseFormConcept') or []
    if not isinstance(forms, list) or any(not isinstance(f, dict) for f in forms):
        return None
    form = forms[0].get('doseFormName') if len(forms) == 1 else None
    per = 'tablet' if form and 'tablet' in form.lower() else 'capsule' if form and 'capsule' in form.lower() else None
    ingredients = []
    components = definitions.get('ingredientAndStrength') or []
    if not isinstance(components, list):
        return None
    for component in components:
        if not isinstance(component, dict):
            return None
        # RxNorm strength is expressed against bossName, not always the active moiety/base.
        name = component.get('bossName')
        n, d = _number(component.get('numeratorValue')), _number(component.get('denominatorValue'))
        unit = {'MG': 'mg', 'G': 'g', 'MCG': 'mcg'}.get(component.get('numeratorUnit'))
        denominator = component.get('denominatorUnit')
        strength = None
        if name and n and d and unit:
            if denominator == 'EACH' and d == '1' and per:
                strength = f'{n} {unit}/{per}'
            elif denominator == 'ML':
                strength = f'{n} {unit}/{d} mL'
        if not name:
            return None
        ingredients.append({'name': name, 'active_ingredient': component.get('activeIngredientName'), 'strength': strength})
    if not ingredients or not attributes.get('name'):
        return None
    return {'status': 'exact', 'product_name': attributes['name'], 'ingredients': ingredients, 'formulation': form,
            'source': 'NLM RxNorm', 'source_url': BASE + f'rxcui/{record_id}/historystatus.json', 'record_id': record_id,
            'verification': 'authoritative_terminology', 'salt_source': 'rxnorm_authoritative', 'retrieved_at': now().isoformat() + 'Z'}

def _lookup_impl(db, name, external=False):
    name = validate_query(name)
    first = local(name, db)
    import india_products
    indian = india_products.lookup(name, external=external)
    if indian:
        canonical = (indian.get('candidate') or indian).get('product_name')
        review_key = query_key('india-source-review:' + canonical) if canonical else None
        quarantine = db.get(ProductCache, review_key) if review_key else None
        if indian['status'] == 'conflict' and review_key:
            if quarantine:
                quarantine.evidence_json, quarantine.retrieved_at = json.dumps(indian), now()
            else:
                from sqlalchemy.exc import IntegrityError
                try:
                    with db.begin_nested():
                        db.add(ProductCache(query_key=review_key, evidence_json=json.dumps(indian), retrieved_at=now()))
                        db.flush()
                except IntegrityError:
                    pass
        elif quarantine:
            if external and indian.get('evidence_kind') == 'live_official_composition':
                db.delete(quarantine)
            else:
                return _read_quarantine(quarantine.evidence_json)
        # Original verified CSV mappings are retained verbatim as evidence; chemistry conflicts are flagged at application.
        if first and first['status'] == 'exact':
            indian['existing_local_mapping'] = first
        if indian['status'] == 'unknown' and not external:
            row = db.get(ProductCache, query_key(name))
            if row and timedelta(0) <= now()-row.retrieved_at < timedelta(days=TTL_DAYS):
                try:
                    prior=json.loads(row.evidence_json)
                    if isinstance(prior,dict) and prior.get('status')=='exact' and prior.get('verification')=='manufacturer_official' and prior.get('evidence_kind')=='live_official_composition':
                        return {**prior,'cached':True}
                except (ValueError,TypeError):pass
        if indian['status'] == 'unknown' and first and first['status'] == 'exact':
            return {**first, 'lookup_note': indian['lookup_note']}
        if indian['status'] == 'exact':
            row = db.get(ProductCache, query_key(name))
            stamp = datetime.fromisoformat(indian['retrieved_at'].replace('Z','+00:00')).replace(tzinfo=None)
            if row:
                try: prior = json.loads(row.evidence_json)
                except (ValueError, TypeError): prior = {}
                if not isinstance(prior, dict): prior = {}
                if (prior.get('verification') == 'manufacturer_official' and prior.get('status') == 'exact' and
                        prior.get('evidence_kind') == 'live_official_composition' and
                        stamp < row.retrieved_at <= now() and now()-row.retrieved_at < timedelta(days=TTL_DAYS)):
                    return {**prior, 'cached': True}
                row.evidence_json, row.retrieved_at = json.dumps(indian), stamp
            elif db.get(ProductCache, query_key(name)) is None:
                from sqlalchemy.exc import IntegrityError
                try:
                    with db.begin_nested():
                        db.add(ProductCache(query_key=query_key(name), evidence_json=json.dumps(indian), retrieved_at=stamp))
                        db.flush()
                except IntegrityError:
                    pass
        return indian
    if first and first['status'] == 'exact':
        return first
    cached = db.get(ProductCache, query_key(name))
    if cached and timedelta(0) <= now() - cached.retrieved_at < timedelta(days=TTL_DAYS):
        try:
            result = json.loads(cached.evidence_json)
            if isinstance(result, dict) and result.get('verification') == 'authoritative_terminology' and result.get('status') == 'exact':
                result['cached'] = True
                return result
        except ValueError:
            pass
    fallback = first or {'status': 'unknown', 'ingredients': [], 'verification': 'unknown'}
    if not external:
        return {**fallback, 'lookup_note': 'Local-only lookup. You can allow a product-name search with NLM.'}
    try:
        data = get_json('rxcui.json', {'name': name, 'search': 0, 'allsrc': 0})
        ids = list(dict.fromkeys(str(i) for i in data.get('idGroup', {}).get('rxnormId', []) if re.fullmatch(r'\d{1,12}', str(i))))
        if len(ids) != 1:
            return {**fallback, 'status': 'ambiguous' if ids else fallback['status'],
                    'candidate_record_ids': ids[:5], 'lookup_note': 'No unique exact product match. Check the pack; no formulation was selected.'}
        result = parse_product(get_json(f'rxcui/{ids[0]}/historystatus.json'), ids[0])
        if not result:
            return {**fallback, 'lookup_note': 'The record is not an active, fully specified product. Check the pack.'}
        # Exact search is case-insensitive only. Reject any provider-side unexpected name substitution.
        if ' '.join(result['product_name'].casefold().split()) != ' '.join(name.casefold().split()):
            return {**fallback, 'status': 'candidate', 'candidate': result, 'lookup_note': 'Product wording differs. Review this candidate against the pack; it has not been applied.'}
        if cached:
            cached.evidence_json, cached.retrieved_at = json.dumps(result), now()
        else:
            from sqlalchemy.exc import IntegrityError
            try:
                with db.begin_nested():
                    db.add(ProductCache(query_key=query_key(name), evidence_json=json.dumps(result), retrieved_at=now()))
                    db.flush()
            except IntegrityError:
                pass  # Another identical public lookup populated the cache first.
        db.flush()
        return result
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
        return {**fallback, 'lookup_note': 'Online product lookup is unavailable. Your prescription details are unchanged; use the pack or pharmacist.'}

def saved_conflicts(medicine,evidence):
    """Compare saved facts without editing them or interpreting salt/base equivalences."""
    from smart_autofill import metadata
    import official_sources
    if evidence.get('status')!='exact':return []
    ingredients=evidence.get('ingredients')or []
    salt=' + '.join(i['name']for i in ingredients)
    strength=(ingredients[0]['strength'] if len(ingredients)==1 else ' + '.join(f"{i['name']} {i['strength']}"for i in ingredients)) if ingredients and all(i.get('strength')for i in ingredients)else None
    conflicts=[]
    for field,expected in [('salt_name',salt),('strength',strength)]:
        current=getattr(medicine,field,None)
        if current and expected and ' '.join(current.casefold().split())!=' '.join(expected.casefold().split()):conflicts.append(field)
    form=metadata(medicine).get('dosage_form')
    written_kind=official_sources.form_kind(form)or ('other' if form else None)
    product_kind=official_sources.form_kind(evidence.get('formulation'))
    if written_kind and product_kind and written_kind!=product_kind:conflicts.append('dosage_form')
    return conflicts

def apply_product(medicine, evidence):
    """Draft-only fill. Any saved-fact conflict blocks all composition mutation until explicit review."""
    from smart_autofill import metadata
    if getattr(medicine,'confirmed',False):raise ValueError('Confirmed medicine records require explicit edit; product lookup cannot rewrite them.')
    meta=metadata(medicine)or {'version':'smart-v1','original':getattr(medicine,'written_text',None),'field_sources':{},'review_fields':[]}
    evidence['application_status']='not_applied'
    evidence['applied_fields']=[]
    meta['product_evidence']=evidence
    review=set(meta.get('review_fields',[]))
    conflicts=saved_conflicts(medicine,evidence)
    evidence['saved_conflicts']=conflicts
    blocked=bool(review & {'name','active_ingredients','salt_name','strength','dosage_form'})
    if evidence['status']!='exact' or conflicts or blocked:
        if evidence['status']=='conflict':review.update(('salt_name','strength'))
        if evidence.get('verification')=='uncertain_prefix':review.add('name')
        if evidence.get('verification')=='conflicting_form':review.add('dosage_form')
        review.update(conflicts)
        if review:
            evidence['application_status']='requires_review'
            medicine.unclear=True
            medicine.problems_text='Product identity or saved composition needs review. Check the exact pack and original prescription.'
        meta['review_fields']=sorted(review);medicine.autofill_json=json.dumps(meta);return
    ingredients=evidence.get('ingredients')or []
    salt=' + '.join(i['name']for i in ingredients)
    strength=(ingredients[0]['strength'] if len(ingredients)==1 else ' + '.join(f"{i['name']} {i['strength']}"for i in ingredients)) if ingredients and all(i.get('strength')for i in ingredients)else None
    for field,value in [('salt_name',salt),('strength',strength)]:
        if value and not getattr(medicine,field,None):
            setattr(medicine,field,value);meta['field_sources'][field]=evidence['verification'];evidence['applied_fields'].append(field)
            if field=='salt_name':medicine.salt_source=evidence['salt_source']
    if not meta.get('dosage_form'):meta['dosage_form']=evidence.get('formulation')
    evidence['application_status']='applied' if evidence['applied_fields'] else 'already_recorded'
    medicine.autofill_json=json.dumps(meta)


def _read_quarantine(text):
    try:
        result=json.loads(text)
        if isinstance(result,dict) and result.get('status')=='conflict':return result
    except (ValueError,TypeError):pass
    return {'status':'conflict','verification':'source_review_required','ingredients':[], 'lookup_note':'Stored source quarantine needs review.'}

def describe(evidence):
    """Additive provenance fields; the original response keys remain intact."""
    import copy
    result=copy.deepcopy(evidence);status=result.get('status','unknown');verification=result.get('verification','unknown')
    category=('conflicting_evidence' if status=='conflict' else 'stale_evidence' if verification=='stale_official_evidence' else
              'ambiguous' if status=='ambiguous' else 'unverified_candidate' if status=='candidate' else
              'verified_official_product_evidence' if verification=='manufacturer_official' else
              'verified_terminology_evidence' if verification=='authoritative_terminology' else
              'verified_local_ingredient_mapping' if status=='exact' else 'unknown')
    result['verification_category']=category
    result.setdefault('identity_scope','exact_product' if verification in {'manufacturer_official','authoritative_terminology'} and status=='exact' else 'ingredient_mapping' if status=='exact' else 'unresolved')
    result.setdefault('source_freshness','fresh' if result.get('retrieved_at') and status=='exact' else 'stale' if category=='stale_evidence' else 'undated' if status=='exact' else 'unresolved')
    result.setdefault('manufacturer','Torrent Pharmaceuticals Ltd.' if verification=='manufacturer_official' else None)
    result.setdefault('manufacturer_role','Official evidence publisher/brand company; physical manufacturing site not established' if verification=='manufacturer_official' else None)
    from official_sources import form_kind
    result.setdefault('dosage_form',form_kind(result.get('formulation')))
    result.setdefault('release_formulation',result.get('formulation') if re.search(r'release|enteric',result.get('formulation') or '',re.I) else None)
    result.setdefault('canonical_id',result.get('record_id'))
    result.setdefault('aliases',[])
    result.setdefault('last_verified_at',result.get('retrieved_at'))
    result.setdefault('source_section',result.get('source'))
    for component in result.get('ingredients',[]):
        match=re.fullmatch(r'([0-9.]+) (mg|mcg|g|IU)/(.+)',component.get('strength') or '')
        if match:
            component.setdefault('quantity',match[1]);component.setdefault('unit',match[2]);component.setdefault('per_unit',match[3])
        component.setdefault('basis','RxNorm basis of strength substance' if verification=='authoritative_terminology' else 'not established')
        component.setdefault('salt_form',component['name']);component.setdefault('source_url',result.get('source_url'))
        component.setdefault('verification',verification)
    result['component_strengths_complete']=bool(result.get('ingredients')) and all(c.get('strength')for c in result['ingredients'])
    return result

def lookup(db,name,external=False):
    return describe(_lookup_impl(db,name,external))

def brand_lookup(db,name):
    """Legacy response projection of the same offline authoritative lookup used by autofill."""
    e=lookup(db,name,external=False);match=None
    if e.get('ingredients') and e['status'] in {'exact','candidate'}:
        if e.get('legacy_match'):
            match=brands.BrandMatch(**e['legacy_match'])
        else:
            match=brands.BrandMatch(salt=' + '.join(c['name']for c in e['ingredients']),matched_as=e.get('product_name')or name,
                    how='brand' if e['status']=='exact' else 'close',score=1.0 if e['status']=='exact' else 0.0,
                    verified=e['status']=='exact',source=e.get('source'),salt_source=e.get('salt_source'))
    # Retain old local-draft exact-name presentation, always explicitly unverified.
    if match and e['verification']=='unverified_local_candidate' and not e.get('legacy_match'):
        match.how='brand'
    return brands.BrandLookup(name=name,match=match,ambiguous_salts=brands.matcher_for(db).ambiguous_salts(name),product_evidence=e,
                              status=e['status'],verification_category=e['verification_category'])


def identify(db,name):
    """Legacy ingredient-only projection. Unverified exact local rows retain their draft label, never a fuzzy guess."""
    if not name:return None,None
    try:e=lookup(db,name,external=False)
    except ValueError:return None,None
    return ingredient_identity(e)

def ingredient_identity(e):
    legacy=e.get('legacy_match')or {}
    if e['status']=='exact' or (e['status']=='candidate' and e.get('salt_source')=='brand_draft' and legacy.get('how','brand')=='brand'):
        return ' + '.join(c['name']for c in e.get('ingredients',[]))or None,e.get('salt_source')
    return None,None


def exposure_strength(medicine):
    """Adapt only an exact source-supported legacy combination to the existing labelled parser.
    No patient instruction, ingredient, mass basis or stored text is modified.
    """
    from smart_autofill import metadata
    meta=metadata(medicine);e=meta.get('product_evidence')or {};items=e.get('ingredients')or []
    if (len(items)<2 or e.get('status')!='exact' or e.get('verification')not in {'manufacturer_official','authoritative_terminology'}
        or not all(i.get('strength')for i in items) or set(meta.get('review_fields',[])) & {'name','salt_name','strength','active_ingredients','dosage_form'}
        or meta.get('field_sources',{}).get('strength')not in {'manufacturer_official','authoritative_terminology'}):return medicine.strength
    salt=' + '.join(i['name']for i in items)
    legacy=' + '.join(f"{i['name']} {i['strength']}"for i in items)
    if medicine.salt_name!=salt or medicine.strength!=legacy:return medicine.strength
    return ' + '.join(f"{i['name']}: {i['strength']}"for i in items)
