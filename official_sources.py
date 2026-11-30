"""Reviewed official evidence adapters. Fixed documents only; never discover or trust a caller URL.
The registry stores composition facts, not manufacturer dosing advice or copied monographs.
"""
import copy
import hashlib
import io
import json
import re
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
import httpx
from medicine_identity import normalize, split_form

REGISTRY=Path(__file__).parent/'knowledge/indian_product_evidence.json'
ALLOWED_SOURCES=frozenset({
 'https://www.torrentpharma.com/pi/storage/Upload/PI_Sheet/2624.pdf',
 'https://www.torrentpharma.com/docs/AKAIR_LC_Tab_PI_Final_86b7eb9a1a.pdf',
 'https://www.torrentpharma.com/assets/2821_9e26b2b065.pdf',
 'https://www.cipla.com/generic-product-list'})
class EvidenceConflict(ValueError):pass
class EvidenceUnavailable(RuntimeError):pass

def records():
    try:
        entries=json.loads(REGISTRY.read_text(encoding='utf-8'))['products']
        if not isinstance(entries,list):raise TypeError()
        seen=set()
        for record in entries:
            required={'product_name','canonical_id','aliases','manufacturer','dosage_form','ingredients','source_url','source_section','adapter','last_verified_at'}
            if not isinstance(record,dict) or not required<=record.keys():raise TypeError()
            if record['source_url']not in ALLOWED_SOURCES or record['canonical_id']in seen:raise EvidenceConflict('Unreviewed source or duplicate identity')
            seen.add(record['canonical_id'])
            if not record['ingredients']or not record['source_section']or record['adapter']not in {'torrent_pdf','cipla_catalog'}:raise EvidenceConflict('Incomplete product evidence')
            if record['adapter']=='cipla_catalog'and (not isinstance(record.get('source_row'),list)or len(record['source_row'])!=3):raise TypeError()
            for c in record['ingredients']:
                n=Decimal(c['quantity'])
                if not n.is_finite()or n<=0 or c['unit']not in {'mg','mcg','g','IU'}or not c.get('name')or not c.get('per_unit')or not c.get('basis'):raise EvidenceConflict('Incomplete component evidence')
                if c.get('strength')!=f"{c['quantity']} {c['unit']}/{c['per_unit']}":raise EvidenceConflict('Contradictory component strength')
        return entries
    except (OSError,KeyError,TypeError,InvalidOperation,json.JSONDecodeError):raise EvidenceUnavailable('Reviewed product registry is unavailable')from None

def fresh(record,at=None):
    try:
        stamp=datetime.fromisoformat(record['retrieved_at'].replace('Z','+00:00'))
        return timedelta(0)<=(at or datetime.now(timezone.utc))-stamp<timedelta(days=30)
    except (KeyError,ValueError,TypeError):return False

def evidence(record):
    e=copy.deepcopy(record)
    e.update(manufacturer_role='Official evidence publisher/brand company; physical manufacturing site not established',status='exact',verification='manufacturer_official',salt_source='manufacturer_official',
             formulation=record['dosage_form'],source=record['manufacturer']+' official composition; '+record['source_section'],
             record_id=record['canonical_id'],retrieved_at=record['last_verified_at'],evidence_kind='reviewed_official_snapshot',
             source_retrieval_method='reviewed public manufacturer document',source_freshness='fresh' if fresh({'retrieved_at':record['last_verified_at']}) else 'stale',
             source_publication_date=record.get('source_publication_date'))
    for component in e['ingredients']:
        component.update(source_url=e['source_url'],source_section=e['source_section'],verification='manufacturer_official')
    return e

def form_kind(text):
    return next((x for x in ('tablet','capsule','syrup','drops','suspension','injection') if x in (text or '').casefold()),None)

def identify(name):
    body,form=split_form(name);matched=[];all_records=records()
    for r in all_records:
        for spelling in [r['product_name'],*r['aliases']]:
            if split_form(spelling)[0]==body:
                matched.append(r);break
    compatible=[r for r in matched if form in (None,form_kind(r['dosage_form']))]
    if len(compatible)==1:return evidence(compatible[0])
    if matched and not compatible:
        return {'status':'candidate','verification':'conflicting_form','ingredients':[],
                'candidate':evidence(matched[0]),'lookup_note':'The written form conflicts with the exact product record. Verify the pack before applying composition.'}
    if len(compatible)>1:
        return {'status':'ambiguous','verification':'unresolved_variant','ingredients':[],'candidate_products':[r['product_name']for r in compatible],
                'lookup_note':'Specify the exact variant and form. No composition was selected.'}
    if any(body.split()[:1]==split_form(r['product_name'])[0].split()[:1] for r in all_records):
        return {'status':'ambiguous','verification':'unresolved_variant','ingredients':[],
                'lookup_note':'The exact strength, release or form variant is unsupported. No similar product was substituted.'}
    # A single unrecognized prefix is only a candidate, never a corrected product name.
    tail=' '.join(body.split()[1:])
    candidates=[r for r in all_records if tail and tail==split_form(r['product_name'])[0]]
    if len(candidates)==1:
        return {'status':'candidate','verification':'uncertain_prefix','ingredients':[],'candidate':evidence(candidates[0]),
                'lookup_note':'An unrecognized written prefix needs patient review. No spelling correction or composition was applied.'}
    return None

class _Rows(HTMLParser):
    def __init__(self):super().__init__();self.rows=[];self.row=None;self.cell=None;self.ignore=0
    def handle_starttag(self,tag,attrs):
        if tag in {'script','style'}:self.ignore+=1
        if tag=='tr':self.row=[]
        if tag in {'td','th'} and self.row is not None:self.cell=[]
    def handle_data(self,text):
        if self.cell is not None and not self.ignore:self.cell.append(text)
    def handle_endtag(self,tag):
        if tag in {'script','style'}:self.ignore=max(0,self.ignore-1)
        if tag in {'td','th'} and self.cell is not None:
            self.row.append(' '.join(' '.join(self.cell).split()));self.cell=None
        if tag=='tr' and self.row is not None:self.rows.append(self.row);self.row=None

def token(text):return re.sub(r'\s+','',text).casefold()
def parse_catalog(text,record):
    parser=_Rows();parser.feed(text)
    expected=record['source_row'];found=[row for row in parser.rows if row and token(row[0])==token(expected[0])]
    if not found or any(len(row)!=3 or [token(s)for s in row]!=[token(s)for s in expected] for row in found):
        raise EvidenceConflict('Exact official catalogue row is missing or differs from reviewed evidence')
    return evidence(record)

def parse_composition(text,record):
    """Narrow composition-only validators. Unknown/new quantities or changed basis fail closed."""
    value=' '.join(text.split())
    if record['product_name'].startswith('Allerfex'):
        match=re.search(r'\bCOMPOSITION\b(.*?)\bDOSAGE FORM\b',value,re.I)
        if not match:raise EvidenceConflict('Composition section missing')
        amount=record['ingredients'][0]['quantity']
        variant=re.search(r'ALLERFEX\s*'+amount+r'\s*mg(.*?)(?=ALLERFEX|$)',match[1],re.I)
        if not variant:raise EvidenceConflict('Exact variant missing')
        section=variant[1]
        if not re.search(r'Each film coated tablet contains',section,re.I) or not re.search(r'Fexofenadine Hydrochloride\s*I\.?P\.?\s*[.\u2026\s]*'+amount+r'\s*mg',section,re.I):raise EvidenceConflict('Ingredient-specific composition missing')
        expected=[(amount,'mg')]
    else:
        match=re.search(r'2\.?\s*Qualitative and quantitative composition(.*?)3\.?\s*Dosage form',value,re.I)
        if not match:raise EvidenceConflict('Composition section missing')
        section=match[1]
        if record['product_name']=='Shelcal 500':
            if not re.search(r'SHELCAL\s+500',value,re.I) or not re.search(r'Each film.coated tablet',section,re.I) or not re.search(r'1250\s*mg\s*Calcium Carbonate.*?equivalent to\s*Elemental Calcium\s*500\s*mg',section,re.I) or not re.search(r'Vitamin D\s*3\s*I\.?P\.?\s*250\s*IU',section,re.I):raise EvidenceConflict('Calcium basis or vitamin activity missing')
            # Excipient activity (100 IU/mg) is not active composition; restrict to before Colours/Colors.
            section=re.split(r'Colou?rs?\s*:',section,flags=re.I)[0];expected=[('1250','mg'),('500','mg'),('250','iu')]
        elif record['product_name']=='Akair LC':
            if not re.search(r'AKAIR\s+LC',value,re.I) or not re.search(r'Each uncoated bilayered tablet',section,re.I) or not re.search(r'Levocetirizine Hydrochloride\s*IP[.\u2026\s]*5\s*mg',section,re.I) or not re.search(r'Montelukast Sodium\s*IP\s*equivalent to Montelukast[.\u2026\s]*10\s*mg',section,re.I):raise EvidenceConflict('Exact composition or equivalence missing')
            expected=[('5','mg'),('10','mg')]
        else:raise EvidenceConflict('No reviewed parser for product')
    quantities=[(n,u.casefold())for n,u in re.findall(r'(?<![\d.])(\d+(?:\.\d+)?)\s*(mg|mcg|IU)\b',section,re.I)]
    if quantities!=expected:raise EvidenceConflict('Additional, missing or contradictory composition quantities')
    return evidence(record)

def refresh(record):
    # Resolve a trusted stored identity, ignoring the caller's composition, parser name and URL.
    original=next((r for r in records()if r['canonical_id']==record.get('record_id')),None)
    if not original or record.get('source_url')!=original['source_url']:raise EvidenceConflict('Unreviewed source')
    import product_lookup
    product_lookup.check_permission()
    try:
        with httpx.Client(timeout=httpx.Timeout(8,connect=4),follow_redirects=False,trust_env=False)as client:
            with client.stream('GET',original['source_url'],headers={'Accept':'application/pdf' if original['adapter']=='torrent_pdf' else 'text/html'})as response:
                response.raise_for_status();data=bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk)
                    if len(data)>2_000_000:raise EvidenceUnavailable('Source exceeds size limit')
        product_lookup.check_permission()
        if original['adapter']=='cipla_catalog':
            if b'<html'not in bytes(data).lower() and b'<table'not in bytes(data).lower():raise EvidenceUnavailable('Expected HTML')
            result=parse_catalog(data.decode('utf-8'),original)
        else:
            if not data.startswith(b'%PDF-'):raise EvidenceUnavailable('Expected PDF')
            try:from pypdf import PdfReader
            except ImportError:raise EvidenceUnavailable('Optional PDF reader unavailable')from None
            try:
                pdf=PdfReader(io.BytesIO(data),strict=True)
                if pdf.is_encrypted or not 1<=len(pdf.pages)<=50:raise EvidenceUnavailable('Unsupported PDF')
                page=pdf.pages[0].extract_text()
            except EvidenceUnavailable:raise
            except Exception:raise EvidenceUnavailable('PDF decoding unavailable')from None
            if not isinstance(page,str)or not page.strip():raise EvidenceUnavailable('Composition page text unavailable')
            result=parse_composition(page,original)
    except (httpx.HTTPError,UnicodeError)as error:raise EvidenceUnavailable('Official source request unavailable')from None
    result.update(retrieved_at=datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),evidence_kind='live_official_composition',source_freshness='fresh',document_sha256=hashlib.sha256(data).hexdigest(),source_retrieval_method='direct HTTPS source validation')
    return result
