"""Small audited Indian manufacturer registry, strict identity matching and optional PI refresh.
No broad scrape, retailer composition, prescription dosing or AI-generated source URLs.
"""
import copy
import io
import re
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
import httpx

class SourceEvidenceError(ValueError):
    pass

class MissingPDFReader(RuntimeError):
    pass

SOURCE = 'https://www.torrentpharma.com/assets/2935_7c15ed7377.pdf'
INDEX = 'https://www.torrentpharma.com/pi/IN/products/'
# Public composition facts checked against manufacturer PI page 1 on this date.
# This is a reviewed snapshot, not a claim of a new network retrieval on every lookup.
CHECKED = '2026-11-22T14:13:00.359631Z'
PRODUCT = {
 'status':'exact', 'product_name':'Nexpro IT',
 'ingredients':[{'name':'Esomeprazole','strength':'40 mg/capsule','basis':'equivalent esomeprazole; magnesium trihydrate formulation'},
                {'name':'Itopride Hydrochloride','strength':'150 mg/capsule','basis':'hydrochloride mass'}],
 'formulation':'Hard gelatin capsule; esomeprazole enteric-coated pellets and itopride hydrochloride sustained-release pellets',
 'source':'Torrent Pharmaceuticals official India prescribing information, composition section, page 1',
 'source_url':SOURCE, 'index_url':INDEX, 'record_id':'Torrent India PI 2935',
 'verification':'manufacturer_official', 'salt_source':'manufacturer_official',
 'retrieved_at':CHECKED, 'evidence_kind':'reviewed_official_snapshot', 'source_page':1,
}

TABLET_SOURCE = 'https://www.torrentpharma.com/pi/storage/Upload/PI_ROW/48.pdf'
PRODUCTS = {'nexpro it': PRODUCT}
for amount in (20, 40):
    entry = copy.deepcopy(PRODUCT)
    entry.update(product_name=f'Nexpro {amount}', ingredients=[{'name':'Esomeprazole','strength':f'{amount} mg/tablet','basis':'equivalent esomeprazole; magnesium formulation'}],
                 formulation='Film-coated tablet; enteric-coated pellets', source_url=TABLET_SOURCE,
                 record_id=f'Torrent Nexpro tablet PI 48, {amount} mg variant',
                 source='Torrent Pharmaceuticals official Nexpro composition, page 1')
    PRODUCTS[f'nexpro {amount}'] = entry

def key(text):
    return ' '.join(re.sub(r'[^a-z0-9]+',' ',text.casefold()).split())

def identify(name):
    """Strip only established form prefixes; never turn Lap into Cap or drop IT/SR/strength variants."""
    import official_sources
    try: additional = official_sources.identify(name)
    except official_sources.EvidenceUnavailable:
        return {'status':'unknown','verification':'source_unavailable','ingredients':[], 'lookup_note':'Reviewed product registry is unavailable. No composition selected.'}
    if additional is not None:
        return additional
    from medicine_identity import split_form
    text, form = split_form(name)
    # A strength can confirm this single product, never choose another product's composition.
    normalized=key(text)
    tablet=re.fullmatch(r'nexpro (20|40)(?: mg)?(?: tablets?)?',normalized)
    if tablet:
        evidence=copy.deepcopy(PRODUCTS[f'nexpro {tablet[1]}'])
        if form and form!='tablet':
            return {'status':'candidate','verification':'conflicting_form','ingredients':[], 'candidate':evidence,
                    'lookup_note':'This exact manufacturer record is a tablet, while the written form is a capsule. Check the pack.'}
        return evidence
    exact=normalized in {'nexpro it','nexpro it capsule','nexpro it capsules','nexpro it 40 150','nexpro it 40 mg 150 mg'}
    if exact:
        evidence=copy.deepcopy(PRODUCT)
        if form and form!='capsule':
            return {'status':'candidate','verification':'conflicting_form','ingredients':[], 'candidate':evidence,
                    'lookup_note':'The official Nexpro IT record is a capsule. The written tablet form conflicts; check the pack and prescription.'}
        return evidence
    if normalized.startswith('lap nexpro it'):
        return {'status':'candidate','verification':'uncertain_prefix','ingredients':[], 'candidate':copy.deepcopy(PRODUCT),
                'lookup_note':'Nexpro IT has official product evidence, but “Lap” is not a verified product prefix. Review the original and pack; no ingredient or strength was applied.'}
    if normalized.startswith('nexpro'):
        return {'status':'ambiguous','verification':'unresolved_variant','ingredients':[],
                'lookup_note':'Nexpro variants cannot be interchanged. Enter the exact pack product and form; no composition was selected.'}
    return None

def fresh(evidence, now=None):
    try:
        stamp=datetime.fromisoformat(evidence['retrieved_at'].replace('Z','+00:00'))
        age=(now or datetime.now(timezone.utc))-stamp
        return timedelta(0)<=age<timedelta(days=30)
    except (ValueError,KeyError,TypeError):return False

def parse_nexpro_page(text):
    """Narrow reviewed parser for this PI's composition section only. Any changed/ambiguous evidence fails closed."""
    value=' '.join(text.split())
    match=re.search(r'2\.?\s*Qualitative and quantitative composition(.*?)(?:3\.?\s*Dosage form)',value,re.I)
    if not match or not re.search(r'\bNEXPRO\s+IT\b',value,re.I):
        raise SourceEvidenceError('Composition section or exact product heading is missing')
    section=match[1]
    if not re.search(r'Each hard gelatin capsule contains',section,re.I):
        raise SourceEvidenceError('Per-capsule basis missing')
    # Strengths must be tied to their ingredient, not assigned by list order.
    es=re.findall(r'equivalent to Esomeprazole\s*[.\u2026\s]*([\d.]+)\s*mg',section,re.I)
    it=re.findall(r'Itopride Hydrochloride\s*(?:I\.?P\.?)?\s*[.\u2026\s]*([\d.]+)\s*mg',section,re.I)
    if es!=['40'] or it!=['150'] or not re.search('enteric coated',section,re.I) or not re.search('sustained release',section,re.I):
        raise SourceEvidenceError('Composition differs from the reviewed product; manual source review needed')
    evidence=copy.deepcopy(PRODUCT)
    evidence['retrieved_at']=datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
    evidence['evidence_kind']='live_official_composition'
    return evidence

def refresh(record):
    """Fetch one fixed public PI, no patient query parameters, redirects or arbitrary URLs."""
    import product_lookup, official_sources
    product_lookup.check_permission()
    if record.get('record_id', '').startswith('IN:'):
        return official_sources.refresh(record)
    if record.get('source_url') not in {SOURCE,TABLET_SOURCE}:
        raise ValueError('Only reviewed fixed manufacturer documents are permitted')
    with httpx.Client(timeout=8,follow_redirects=False,trust_env=False) as client:
        with client.stream('GET',record['source_url']) as response:
            response.raise_for_status()
            data=bytearray()
            for chunk in response.iter_bytes():
                data.extend(chunk)
                if len(data)>2_000_000:raise ValueError('PI exceeds size limit')
    product_lookup.check_permission()
    if not data.startswith(b'%PDF-'):raise SourceEvidenceError('Expected PDF')
    try:
        from pypdf import PdfReader
    except ImportError:
        raise MissingPDFReader('Optional pypdf reader is not installed') from None
    try:
        pdf=PdfReader(io.BytesIO(data),strict=True)
        if pdf.is_encrypted or not pdf.pages or len(pdf.pages)>50:raise ValueError('Unsupported PI document')
        page=pdf.pages[0].extract_text()
    except Exception:
        raise SourceEvidenceError('Official PI could not be decoded safely') from None
    if record['source_url'] == SOURCE:
        return parse_nexpro_page(page)
    value=' '.join(page.split())
    composition=re.split(r'DESCRIPTION',value,flags=re.I)[0]
    amount='20' if record['product_name']=='Nexpro 20' else '40'
    match=re.search(r'Nexpro\s*[- ]\s*'+amount+r'\s*:?\s*Each film coated tablet contains:?(.*?)(?:Nexpro|$)',composition,re.I)
    if not match or not re.search(r'Esomeprazole Magnesium equivalent to\s+Esomeprazole.*?'+amount+r'\s*mg',match[1],re.I):
        raise SourceEvidenceError('Exact tablet variant and composition not supported')
    result=copy.deepcopy(record)
    result['retrieved_at']=datetime.now(timezone.utc).isoformat().replace('+00:00','Z')
    result['evidence_kind']='live_official_composition'
    return result

def lookup(name,external=False):
    import official_sources
    evidence=identify(name)
    if not evidence or evidence['status']!='exact':return evidence
    if external:
        try:return refresh(evidence)
        except official_sources.EvidenceUnavailable:
            if fresh(evidence):
                evidence['lookup_note']='Official source refresh unavailable; using the dated reviewed snapshot. Verify the exact pack.'
                return evidence
            return {'status':'unknown','verification':'stale_official_evidence','ingredients':[], 'lookup_note':'Official evidence is stale and could not be refreshed.'}
        except ValueError:
            return {'status':'conflict','verification':'source_review_required','ingredients':[], 'candidate':evidence,
                    'lookup_note':'The retrieved official document does not verify the reviewed composition. No product fields were applied; source review is required.'}
        except (httpx.HTTPError,MissingPDFReader,ImportError,RuntimeError,TypeError,KeyError):
            # A failed refresh cannot re-date an old snapshot or fabricate live verification.
            if fresh(evidence):
                evidence['lookup_note']='Live manufacturer refresh unavailable; using the dated reviewed official snapshot. Check your pack.'
                return evidence
            return {'status':'unknown','verification':'stale_official_evidence','ingredients':[],
                    'lookup_note':'Official snapshot is stale and could not be refreshed. Review the manufacturer PI; no data applied.'}
    return evidence if fresh(evidence) else {'status':'unknown','verification':'stale_official_evidence','ingredients':[], 'candidate':evidence,
        'lookup_note':'Official snapshot needs source review or consented refresh before automatic reuse.'}
