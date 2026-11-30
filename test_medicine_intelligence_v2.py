"""Synthetic service, parser, provenance, consent and compatibility tests. No live provider calls."""
import copy,json
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import httpx,pytest
import models,brands,product_lookup as products,official_sources as sources,india_products,smart_routes,smart_autofill,checker,reading_job
from smart_models import ProductCache
from reader import ReadMedicine,PrescriptionRead
from test_daily_exposure import env,add,TODAY,report
from test_smart_update import parsed,provider,allow,lookup,product_data

@pytest.fixture(autouse=True)
def local_only_defaults(monkeypatch):
    monkeypatch.setattr(products,'get_json',lambda *a,**k:pytest.fail('Unexpected NLM network request'))
    smart_routes._recent.clear()

@pytest.mark.parametrize('name,expected',[
 ('Nexpro IT','Nexpro IT'),('T. Nexpro 20','Nexpro 20'),('Cap. Nexpro IT','Nexpro IT'),
 ('Shelcal 500','Shelcal 500'),('Tab. Shelcal500','Shelcal 500'),('Akair-LC','Akair LC'),
 ('Allerfex 120 mg','Allerfex 120'),('Allerfex180','Allerfex 180'),('Acarcip-25','Acarcip 25'),
 ('ACARCIP 50 TABLETS','Acarcip 50'),('Cipvildin-M 50/500','Cipvildin-M 50/500'),
 ('Cipvildin-M 50/1000','Cipvildin-M 50/1000'),('Syr. Cipmol','Cipmol Syrup'),('Cipmol Drops','Cipmol Drops'),
 ('Cipmol Drops 15ml','Cipmol Drops')])
def test_exact_identity_variants_forms_and_prefixes(env,name,expected):
    with env.Session()as db:e=products.lookup(db,name)
    assert e['status']=='exact'and e['product_name']==expected
    assert e['verification_category']=='verified_official_product_evidence'
    assert e['source_freshness']=='fresh'and all(c.get('basis')for c in e['ingredients'])

@pytest.mark.parametrize('name',['Allerfex','Allerfex 240','Acarcip 25 mcg','Cipvildin-M','Cipvildin-M 50/750','Nexpro','Nexpro IT SR','Cipmol'])
def test_ambiguous_or_unsupported_variants_are_not_substituted(env,name):
    with env.Session()as db:e=products.lookup(db,name)
    assert e['status']=='ambiguous'and not e['ingredients']

@pytest.mark.parametrize('name',['Tab. Nexpro IT','Syr. Nexpro IT','Inj. Nexpro 20','Cap. Acarcip 25','Cap. Akair LC','Tab. Cipmol Syrup','Lap Nexpro IT','Lap Akair LC'])
def test_conflicting_form_or_handwriting_is_candidate_only(env,name):
    with env.Session()as db:e=products.lookup(db,name)
    assert e['status']=='candidate'and not e['ingredients']
    m=SimpleNamespace(autofill_json=None,salt_name=None,strength=None,confirmed=False)
    products.apply_product(m,e);assert m.salt_name is m.strength is None and m.unclear

@pytest.mark.parametrize('name',['https://evil.test/a','Patient Rohan','Test@patient.example','Unknown take daily','a'*121,''])
def test_private_invalid_and_url_queries_rejected(env,name):
    r=env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':name});assert r.status_code==422


def test_registry_expansion_has_ten_new_exact_variants():
    rs=sources.records();assert len(rs)==10 and len({r['canonical_id']for r in rs})==10
    assert {r['manufacturer']for r in rs}=={'Torrent Pharmaceuticals Ltd.','Cipla Ltd.'}


def test_component_strengths_basis_and_units_remain_separate(env):
    with env.Session()as db:
        e=products.lookup(db,'Cipvildin-M 50/500');calcium=products.lookup(db,'Shelcal 500')
    assert [(c['quantity'],c['unit'],c['per_unit'])for c in e['ingredients']]==[('50','mg','tablet'),('500','mg','tablet')]
    assert 'Hydrochloride'in e['ingredients'][1]['name']
    assert [(c['quantity'],c['unit'])for c in calcium['ingredients']]==[('500','mg'),('250','IU')]
    assert '1250'in calcium['ingredients'][0]['basis']


def test_same_evidence_for_legacy_preview_draft_and_prescription(env):
    legacy=env.client.get('/brands/lookup',headers=env.headers,params={'name':'Nexpro IT'}).json()
    preview=env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':'Nexpro IT'}).json()
    manual=env.client.post('/medicines/manual',headers=env.headers,json={'name':'Nexpro IT'}).json()
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name=None,strength=None)
    apply=lookup(env,ident,'Nexpro IT').json()
    assert legacy['match']['verified']and legacy['match']['how']=='brand'
    assert legacy['product_evidence']['ingredients']==preview['ingredients']==apply['ingredients']==manual['autofill']['product_evidence']['ingredients']
    assert not manual['confirmed']and manual['dose']is manual['frequency']is manual['start_date']is manual['end_date']is None


def test_readonly_preview_does_not_edit_confirmed_or_other_user_records(env):
    ident,_=add(env,name='Nexpro IT',salt_name='Patient text',strength='Recorded 150')
    with env.Session()as db:before=db.get(models.Medicine,ident).autofill_json
    assert env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':'Nexpro IT'}).status_code==200
    assert lookup(env,ident,'Nexpro IT').status_code==409
    other,_=add(env,name='Nexpro IT',confirmed=False,user_id=2)
    assert lookup(env,other,'Nexpro IT').status_code==404
    with env.Session()as db:
        m=db.get(models.Medicine,ident);assert m.autofill_json==before and m.salt_name=='Patient text'and m.strength=='Recorded 150'
    assert env.client.post('/medicine-lookup',json={'product_name':'Nexpro IT'}).status_code==401


def test_incomplete_scalar_combo_conflict_blocks_all_auto_changes(env):
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name=None,strength='150')
    e=lookup(env,ident,'Nexpro IT').json();assert e['saved_conflicts']==['strength']
    with env.Session()as db:
        m=db.get(models.Medicine,ident);assert m.salt_name is None and m.strength=='150'and m.unclear
    assert env.client.post(f'/medicines/{ident}/confirm',headers=env.headers).status_code==409


def test_written_form_conflict_blocks_composition_application(env):
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name=None,strength=None,autofill_json=json.dumps({'dosage_form':'syrup','review_fields':[],'field_sources':{}}))
    e=lookup(env,ident,'Nexpro IT').json();assert e['saved_conflicts']==['dosage_form']
    with env.Session()as db:assert db.get(models.Medicine,ident).salt_name is None


def test_confirmed_record_cannot_be_mutated_by_apply_helper():
    m=SimpleNamespace(confirmed=True,autofill_json=None,salt_name=None,strength=None)
    with pytest.raises(ValueError):products.apply_product(m,india_products.PRODUCT)
    assert m.autofill_json is None


def record(name):return next(r for r in sources.records()if r['product_name']==name)
def html_row(r):return '<html><table><tr>'+''.join('<td>'+c+'</td>'for c in r['source_row'])+'</tr></table></html>'

@pytest.mark.parametrize('name',['Acarcip 25','Acarcip 50','Cipvildin-M 50/500','Cipvildin-M 50/1000','Cipmol Syrup','Cipmol Drops'])
def test_catalog_adapter_validates_exact_row_not_other_rows(name):
    r=record(name);assert sources.parse_catalog(html_row(r),r)['product_name']==name
    with pytest.raises(sources.EvidenceConflict):sources.parse_catalog(html_row(r).replace('<td>TABLETS','<td>CAPSULES').replace('125 MG','250 MG').replace('150 MG','300 MG'),r)


def test_missing_contradictory_duplicate_catalog_rows_rejected():
    r=record('Acarcip 25');html=html_row(r)
    for changed in [html.replace('25 MG','50 MG'),'<html>captcha</html>',html+html.replace('25 MG','50 MG')]:
        with pytest.raises(sources.EvidenceConflict):sources.parse_catalog(changed,r)

PI={'Akair LC':'AKAIR LC 2. Qualitative and quantitative composition Each uncoated bilayered tablet contains Levocetirizine Hydrochloride IP 5 mg Montelukast Sodium IP equivalent to Montelukast 10 mg Excipients q.s. 3. Dosage form and strength',
    'Shelcal 500':'SHELCAL 500 2. Qualitative and quantitative composition Each film-coated tablet contains 1250 mg Calcium Carbonate equivalent to Elemental Calcium 500 mg Vitamin D3 I.P. 250 IU Colors: blue 3. Dosage form and strength',
    'Allerfex 120':'ALLERFEX COMPOSITION ALLERFEX 120mg Each film coated tablet contains Fexofenadine Hydrochloride I.P. 120mg Excipients q.s. ALLERFEX 180mg Each film coated tablet contains Fexofenadine Hydrochloride I.P. 180mg Excipients q.s. DOSAGE FORM Film Coated Tablet'}
@pytest.mark.parametrize('name',list(PI))
def test_pdf_composition_parser_requires_exact_quantities_and_basis(name):
    r=record(name);assert sources.parse_composition(PI[name],r)['status']=='exact'
    for change in [lambda s:s.replace('5 mg','7 mg'),lambda s:s.replace('500 mg','800 mg'),lambda s:s.replace('120mg','121mg')]:
        changed=change(PI[name])
        if changed!=PI[name]:
            with pytest.raises(sources.EvidenceConflict):sources.parse_composition(changed,r)
    with pytest.raises(sources.EvidenceConflict):sources.parse_composition(PI[name].replace('COMPOSITION','BROKEN').replace('composition','broken'),r)


def test_pdf_additional_unknown_component_rejected():
    with pytest.raises(sources.EvidenceConflict):sources.parse_composition(PI['Akair LC'].replace('Excipients','Unknown ingredient 25 mg Excipients'),record('Akair LC'))

@pytest.mark.parametrize('url',['http://127.0.0.1/admin','https://www.torrentpharma.com.evil.test/x','https://www.torrentpharma.com/unreviewed.pdf','file:///etc/passwd'])
def test_source_url_never_trusted_from_caller(url):
    e=sources.evidence(record('Akair LC'));e['source_url']=url
    with pytest.raises(sources.EvidenceConflict):sources.refresh(e)


def test_refresh_failures_do_not_redate_or_promote_snapshot(env,monkeypatch):
    def fail(e):raise sources.EvidenceUnavailable('private raw error')
    monkeypatch.setattr(india_products,'refresh',fail)
    e=india_products.lookup('Acarcip 25',True)
    assert e['retrieved_at']==record('Acarcip 25')['last_verified_at']and 'private'not in str(e)
    monkeypatch.setattr(india_products,'fresh',lambda e:False)
    assert india_products.lookup('Acarcip 25',True)['status']=='unknown'


def test_stale_future_and_undated_registry_never_autofill(env,monkeypatch):
    for stamp in ['2000-01-01T00:00:00Z','2099-01-01T00:00:00Z','invalid']:
        rs=copy.deepcopy(sources.records());rs[0]['last_verified_at']=stamp
        monkeypatch.setattr(sources,'records',lambda:rs)
        with env.Session()as db:e=products.lookup(db,'Shelcal 500')
        assert e['status']=='unknown'and e['verification_category']=='stale_evidence'
        monkeypatch.undo()


def test_official_conflict_quarantines_all_aliases_until_validated_refresh(env,monkeypatch):
    def changed(e):raise sources.EvidenceConflict('changed source composition')
    monkeypatch.setattr(india_products,'refresh',changed)
    assert allow(env).status_code==200
    ident,_=add(env,name='Allerfex 120',confirmed=False,salt_name=None,strength=None)
    assert lookup(env,ident,'Allerfex 120',True).json()['status']=='conflict'
    with env.Session()as db:assert products.lookup(db,'Tab. Allerfex 120 mg')['status']=='conflict'


def test_cipla_expansion_requires_current_consent_and_withdrawal(env,monkeypatch):
    with env.Session()as db:db.add(models.Consent(user_id=1,version='2026-11-india-product-lookup-v2',accepted_at=datetime.now()));db.commit()
    calls=[];monkeypatch.setattr(india_products,'refresh',lambda e:calls.append(e['source_url'])or e)
    body={'product_name':'Acarcip 25','external':True}
    assert env.client.post('/medicine-lookup',headers=env.headers,json=body).status_code==403 and not calls
    assert allow(env).status_code==200
    assert env.client.post('/medicine-lookup',headers=env.headers,json=body).status_code==200 and len(calls)==1
    env.client.delete('/medicine-lookup/consent',headers=env.headers)
    assert env.client.post('/medicine-lookup',headers=env.headers,json=body).status_code==403 and len(calls)==1
    assert env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':'Acarcip 25'}).status_code==200


def test_consent_guard_stops_subsequent_source_request():
    token=products.permission_guard.set(lambda:False)
    try:
        with pytest.raises(products.LookupConsentWithdrawn):sources.refresh(sources.evidence(record('Acarcip 25')))
    finally:products.permission_guard.reset(token)


def test_rxnorm_fallback_uses_same_service(env,monkeypatch):
    calls=provider(monkeypatch);assert allow(env).status_code==200
    e=env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':'Synthetic 250 MG Oral Tablet','external':True}).json()
    assert e['verification_category']=='verified_terminology_evidence'and len(calls)==2


def test_unknown_offline_and_failed_rxnorm_stay_unknown(env,monkeypatch):
    with env.Session()as db:assert products.lookup(db,'Qqzzsyntheticunknown')['status']=='unknown'
    monkeypatch.setattr(products,'get_json',lambda *a,**k:(_ for _ in ()).throw(httpx.ReadTimeout('private')))
    assert allow(env).status_code==200
    r=env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':'Qqzzsyntheticunknown','external':True})
    assert r.json()['status']=='unknown'and 'private'not in r.text

@pytest.mark.parametrize('text,freq,form,route,duration',[
 ('Syr. Synthetic 5 mL PO BD for 5 days','BD','syrup','oral',5),
 ('Cap. Synthetic 1 capsule PO HS','HS','capsule','oral',None),
 ('Inj. Synthetic SOS','SOS','injection',None,None),
 ('T. Synthetic 1 tab QID','QID','tablet',None,None),
 ('T. Synthetic 1 tab TDS','TDS','tablet',None,None),
 ('T. Synthetic PRN','PRN','tablet',None,None)])
def test_literal_fallback_only_copies_written_instructions(text,freq,form,route,duration):
    d=parsed(text,strength=None,dose=None,frequency=None,duration=None)
    assert d['frequency']==freq and d['duration_days']==duration
    meta=json.loads(d['autofill_json']);assert meta['dosage_form']==form and meta['route']==route and meta['original']==text
    assert d['start_date']is d['end_date']is None and not d['confirmed']


def test_conflicting_frequency_and_product_od_suffix_not_inferred():
    d=parsed('T. Synthetic OD BD',strength=None,frequency='OD');assert d['frequency']is None and d['unclear']
    d=parsed('T. Synthetic OD',name='Synthetic OD',strength=None,frequency=None,dose=None);assert d['frequency']is None


def test_verified_evidence_does_not_create_dose_reminder_or_clinical_threshold(env):
    r=env.client.post('/medicines/manual',headers=env.headers,json={'name':'Acarcip 25'}).json()
    assert r['strength']=='25 mg/tablet'and not r['confirmed']and r['dose']is r['frequency']is r['duration_days']is None
    assert not env.client.get('/doses',headers=env.headers).json()['days'][0]['doses']
    with env.Session()as db:assert db.query(models.DoseLog).count()==0


def test_verified_combo_remains_compatible_with_existing_exposure_and_chat(env):
    r=env.client.post('/medicines/manual',headers=env.headers,json={'name':'Cipvildin-M 50/500','dose':'1 tablet','frequency':'BD','start_date':str(TODAY),'duration_days':3}).json()
    assert env.client.post(f"/medicines/{r['id']}/confirm",headers=env.headers).status_code==200
    exposure=report(env);amounts={x.ingredient:x.total_mg_per_day for x in exposure.ingredients}
    assert sorted(amounts.values())==[100,1000]and all(x.threshold.status=='unavailable'for x in exposure.ingredients)
    chat=env.client.post('/chat',headers=env.headers,json={'question':'Which active ingredients and strengths are verified or missing?'}).json()
    assert chat['provider']=='local'and '1 medicine strengths'in chat['answer']and any('source-supported'in f['text']for f in chat['details'])


def transport(monkeypatch,handler):
    original=httpx.Client;requests=[]
    def handle(request):requests.append(request);return handler(request)
    monkeypatch.setattr(sources.httpx,'Client',lambda *a,**kw:original(*a,transport=httpx.MockTransport(handle),**kw))
    return requests


def test_live_catalog_adapter_transport_has_fixed_url_no_patient_query(monkeypatch):
    r=record('Acarcip 25');calls=transport(monkeypatch,lambda req:httpx.Response(200,text=html_row(r)))
    result=sources.refresh(sources.evidence(r))
    assert result['evidence_kind']=='live_official_composition'and len(result['document_sha256'])==64
    assert len(calls)==1 and str(calls[0].url)==r['source_url']and calls[0].content==b''and not calls[0].url.query

@pytest.mark.parametrize('mode',['redirect','timeout','oversize','bad_pdf','bad_html','server_error'])
def test_adapter_transport_failures_are_bounded_and_safe(monkeypatch,mode):
    r=record('Akair LC'if mode=='bad_pdf'else 'Acarcip 25')
    def handler(req):
        if mode=='timeout':raise httpx.ReadTimeout('private provider content')
        if mode=='redirect':return httpx.Response(302,headers={'location':'http://127.0.0.1/private'})
        if mode=='server_error':return httpx.Response(503,text='private provider content')
        return httpx.Response(200,content=b'x'*2_000_001 if mode=='oversize'else b'not a PDF'if mode=='bad_pdf'else b'<html>captcha</html>')
    calls=transport(monkeypatch,handler)
    with pytest.raises((sources.EvidenceUnavailable,sources.EvidenceConflict))as problem:sources.refresh(sources.evidence(r))
    assert len(calls)==1 and 'private'not in str(problem.value)


def synthetic_pdf(text):
    import io
    pytest.importorskip('pypdf',reason='Optional PDF refresh dependency is not installed')
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    writer=PdfWriter();page=writer.add_blank_page(600,800)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    fonts=DictionaryObject({NameObject('/F1'):font})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):fonts})
    stream=DecodedStreamObject();stream.set_data(('BT /F1 10 Tf 10 700 Td ('+text.replace('\\','\\\\').replace('(','\\(').replace(')','\\)')+') Tj ET').encode('latin1'))
    page[NameObject('/Contents')]=stream;out=io.BytesIO();writer.write(out);return out.getvalue()


def test_actual_pdf_adapter_decodes_composition_without_dosing(monkeypatch):
    r=record('Akair LC');data=synthetic_pdf(PI['Akair LC']+' Never copy the usual dose 10 tablets.')
    transport(monkeypatch,lambda req:httpx.Response(200,content=data))
    result=sources.refresh(sources.evidence(r));assert result['evidence_kind']=='live_official_composition'
    assert [c['quantity']for c in result['ingredients']]==['5','10']and not any(k in result for k in ['dose','frequency','duration'])


def test_consent_rechecked_after_source_bytes_before_parsing(monkeypatch):
    r=record('Acarcip 25');transport(monkeypatch,lambda req:httpx.Response(200,text=html_row(r)))
    checks=iter([True,False]);token=products.permission_guard.set(lambda:next(checks))
    try:
        with pytest.raises(products.LookupConsentWithdrawn):sources.refresh(sources.evidence(r))
    finally:products.permission_guard.reset(token)


def test_missing_registry_is_unknown_instead_of_other_composition(env,monkeypatch,tmp_path):
    monkeypatch.setattr(sources,'REGISTRY',tmp_path/'missing.json')
    with env.Session()as db:e=products.lookup(db,'Acarcip 25')
    assert e['status']=='unknown'and not e['ingredients']


def test_physical_manufacturer_not_falsely_inferred_from_catalogue():
    e=sources.evidence(record('Acarcip 25'));assert 'physical manufacturing site not established'in e['manufacturer_role']


def test_labelled_exposure_adapter_never_trusts_candidate_or_patient_edited_strength():
    r=sources.evidence(record('Cipvildin-M 50/500'))
    m=SimpleNamespace(confirmed=False,salt_name=None,strength=None,autofill_json=None)
    products.apply_product(m,r);assert ': 50'in products.exposure_strength(m)
    meta=smart_autofill.metadata(m);meta['product_evidence']['status']='candidate';m.autofill_json=json.dumps(meta)
    assert products.exposure_strength(m)==m.strength
    meta['product_evidence']['status']='exact';meta['field_sources']['strength']='patient review';m.autofill_json=json.dumps(meta)
    assert products.exposure_strength(m)==m.strength

@pytest.mark.parametrize('name',['9999999999','Brand 9876543210'])
def test_phone_like_or_productless_queries_rejected(env,name):
    assert env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':name}).status_code==422


def test_stale_saved_product_evidence_does_not_claim_fresh_strength_proof(env):
    r=env.client.post('/medicines/manual',headers=env.headers,json={'name':'Acarcip 25','dose':'1 tablet','frequency':'OD'}).json()
    with env.Session()as db:
        m=db.get(models.Medicine,r['id']);meta=smart_autofill.metadata(m);meta['product_evidence']['retrieved_at']='2000-01-01T00:00:00Z';m.autofill_json=json.dumps(meta);db.commit()
    assert env.client.post(f"/medicines/{r['id']}/confirm",headers=env.headers).status_code==200
    reply=env.client.post('/chat',headers=env.headers,json={'question':'Which ingredients and strengths are verified or missing?'}).json()
    assert '0 medicine strengths'in reply['answer']and any('stale'in f['text']for f in reply['details'])


def test_new_draft_background_extraction_keeps_original_and_full_composition(env):
    _,rxid=add(env,confirmed=False)
    extraction=PrescriptionRead(extraction_version='smart-v1',prescription_date=None,doctor_name=None,medicine_lines_on_page=1,medicines=[ReadMedicine(written_text='Cap. Nexpro IT 1 PO BD',name='Nexpro IT',strength=None,dose='1',frequency='BD',duration=None,unclear=False,route='PO')])
    with env.Session()as db:
        reading_job.save_reading(db,db.get(models.Prescription,rxid),checker.check_prescription(extraction))
        m=db.query(models.Medicine).filter_by(prescription_id=rxid).one()
        assert m.written_text=='Cap. Nexpro IT 1 PO BD'and 'Itopride Hydrochloride'in m.salt_name and '150 mg/capsule'in m.strength
        assert m.start_date is m.end_date is None and not m.confirmed


def test_uncertain_name_blocks_background_product_matching(env):
    _,rxid=add(env,confirmed=False)
    extraction=PrescriptionRead(extraction_version='smart-v1',prescription_date=None,doctor_name=None,medicine_lines_on_page=1,medicines=[ReadMedicine(written_text='[unclear] Nexpro IT',name='Nexpro IT',strength=None,dose=None,frequency=None,duration=None,unclear=True,uncertain_fields=['name'])])
    with env.Session()as db:
        reading_job.save_reading(db,db.get(models.Prescription,rxid),checker.check_prescription(extraction))
        m=db.query(models.Medicine).filter_by(prescription_id=rxid).one();assert m.salt_name is m.strength is None and m.unclear


def test_named_morning_evening_instructions_never_become_clock_defaults():
    d=parsed('T. Synthetic 1 tab morning and evening',dose=None,strength=None,frequency=None)
    assert d['frequency']=='morning and evening'and d['dose']=='1 tab'
    from reminders import parse_frequency
    f=parse_frequency(d['frequency']);assert f.times_per_day==2 and f.slots==['morning','evening']
    assert d['start_date']is d['end_date']is None


def test_global_withdrawal_during_lookup_prevents_application(env,monkeypatch):
    assert allow(env).status_code==200
    ident,_=add(env,name='Acarcip 25',salt_name=None,strength=None,confirmed=False)
    def withdraw(e):
        assert env.client.delete('/consent',headers=env.headers).status_code==204
        return e
    monkeypatch.setattr(india_products,'refresh',withdraw)
    assert lookup(env,ident,'Acarcip 25',True).status_code==403
    with env.Session()as db:
        m=db.get(models.Medicine,ident);assert m.salt_name is m.strength is None


def test_explicit_empty_salt_maintenance_uses_same_service(env):
    import fill_salts
    ident,_=add(env,name='Acarcip 25',salt_name=None,salt_source=None)
    with env.Session()as db:
        result=fill_salts.fill(db);m=db.get(models.Medicine,ident)
        assert result['filled']==0 and m.salt_name is None and result['no_match']==['Acarcip 25']
        # The explicit maintenance command fills empty ingredient only; no strength/dose overwrite.
        assert m.strength=='250 mg/tablet'and m.dose=='1 tablet'


def test_shared_external_budget_bounds_preview_and_autofill_requests(env,monkeypatch):
    calls=[];monkeypatch.setattr(india_products,'refresh',lambda e:calls.append(1)or e);assert allow(env).status_code==200
    ident,_=add(env,name='Acarcip 25',confirmed=False,salt_name=None,strength=None)
    for index in range(12):
        r=lookup(env,ident,'Acarcip 25',True)if index%2 else env.client.post('/medicine-lookup',headers=env.headers,json={'product_name':'Acarcip 25','external':True})
        assert r.status_code==200
    assert lookup(env,ident,'Acarcip 25',True).status_code==429 and len(calls)==12


def test_new_literal_date_handling_never_borrows_prescription_date_or_ambiguous_date():
    for value in ['03/04/2026','2026','soon']:
        d=parsed('Synthetic '+value,strength=None,dose=None,frequency=None,start_date=value)
        assert d['start_date']is d['end_date']is None and d['unclear']

@pytest.mark.parametrize('change',[lambda r:r['products'][0]['ingredients'][0].update(strength='999 mg/tablet'),lambda r:r['products'][0]['ingredients'][0].pop('quantity')])
def test_internally_incomplete_or_contradictory_registry_is_not_verified(monkeypatch,tmp_path,change):
    value=json.loads(sources.REGISTRY.read_text());change(value);path=tmp_path/'bad.json';path.write_text(json.dumps(value));monkeypatch.setattr(sources,'REGISTRY',path)
    with pytest.raises((sources.EvidenceUnavailable,sources.EvidenceConflict)):sources.records()
