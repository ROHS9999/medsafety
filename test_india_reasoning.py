"""Synthetic patients, audited product facts and mocked providers; no external services or medical thresholds."""
import copy,json,logging
from datetime import timedelta,datetime,timezone
import httpx,pytest
import models,privacy,chat_routes,chat_service,chat_review,india_products,product_lookup,smart_routes
from smart_autofill import metadata
from smart_models import ProductCache
from chat_context import Fact
from test_daily_exposure import env,add,TODAY
from test_chat import groq_transport,allow,ask

QUESTION=('Based on my recorded medical conditions, allergies, and all currently active medicines, identify which medicines have verified active ingredients and which remain unverified. Explain how these missing details affect the reliability of my drug interaction and allergy safety checks, whether any duplicate active ingredients can be established, and what information is still needed before my overall medication safety can be assessed confidently.')

@pytest.fixture(autouse=True)
def reset(monkeypatch):
    chat_routes.limiter.events.clear();smart_routes._recent.clear()
    monkeypatch.setenv('GROQ_API_KEY','');monkeypatch.setenv('GROQ_TRANSIENT_RETRIES','0')

def lookup(env,ident,name,external=False):
    return env.client.post(f'/medicines/{ident}/autofill',headers=env.headers,json={'product_name':name,'external':external})

@pytest.mark.parametrize('name,amount,form',[('Nexpro IT','40 mg/capsule','capsule'),('Cap. Nexpro IT','40 mg/capsule','capsule'),('Nexpro 20','20 mg/tablet','tablet'),('Nexpro-40','40 mg/tablet','tablet'),('Tab. Nexpro 40 mg','40 mg/tablet','tablet')])
def test_exact_official_indian_variants(name,amount,form):
    e=india_products.lookup(name)
    assert e['status']=='exact' and e['ingredients'][0]['strength']==amount and e['verification']=='manufacturer_official'
    assert e['source_url'].startswith('https://www.torrentpharma.com/') and e['source_page']==1
    assert e['evidence_kind']=='reviewed_official_snapshot' and e['retrieved_at']==india_products.CHECKED

@pytest.mark.parametrize('name',['Nexpro','Nexpro RD 40','Nexpro IT 80','Nexpro IT SR','Nexpro 80','Nexpro IT 20 150'])
def test_ambiguous_or_unknown_variant_not_substituted(name):
    e=india_products.lookup(name)
    assert e['status']=='ambiguous' and not e['ingredients']

@pytest.mark.parametrize('name',['Lap Nexpro IT','Tablet Nexpro IT','Cap Nexpro 20'])
def test_uncertain_prefix_or_conflicting_form_candidate_only(name):
    e=india_products.lookup(name)
    assert e['status']=='candidate' and not e['ingredients'] and e['candidate']['source_url']

def test_combination_strength_and_salt_basis_explicit():
    e=india_products.lookup('Nexpro IT')
    assert [i['name'] for i in e['ingredients']]==['Esomeprazole','Itopride Hydrochloride']
    assert [i['strength'] for i in e['ingredients']]==['40 mg/capsule','150 mg/capsule']
    assert 'equivalent' in e['ingredients'][0]['basis']

def test_official_prefill_cached_without_clinical_instruction_defaults(env,monkeypatch):
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name=None,salt_source=None,strength=None,dose=None,frequency=None,start_date=None,duration_days=None,end_date=None)
    monkeypatch.setattr(india_products,'refresh',lambda *a:pytest.fail('local snapshot must not query externally'))
    r=lookup(env,ident,'Nexpro IT');assert r.status_code==200 and r.json()['status']=='exact'
    with env.Session() as db:
        m=db.get(models.Medicine,ident)
        assert m.salt_name=='Esomeprazole + Itopride Hydrochloride' and '150 mg/capsule' in m.strength
        assert m.dose is m.frequency is m.start_date is m.end_date is None and not m.confirmed
        assert db.query(ProductCache).count()==1 and metadata(m)['product_evidence']['retrieved_at']==india_products.CHECKED

def test_existing_verified_mapping_and_strength_conflict_not_overwritten(env):
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name='Esomeprazole + Itopride',salt_source='brand_verified',strength='Different recorded strength')
    assert lookup(env,ident,'Nexpro IT').status_code==200
    with env.Session() as db:
        m=db.get(models.Medicine,ident)
        assert m.salt_name=='Esomeprazole + Itopride' and m.strength=='Different recorded strength' and m.unclear
        assert metadata(m)['product_evidence']['existing_local_mapping']['salt_source']=='brand_verified'
    assert env.client.post(f'/medicines/{ident}/confirm',headers=env.headers).status_code==409

def test_candidate_not_applied_to_draft(env):
    ident,_=add(env,name='Lap Nexpro IT',confirmed=False,salt_name=None,strength=None)
    assert lookup(env,ident,'Lap Nexpro IT').json()['status']=='candidate'
    with env.Session() as db:assert db.get(models.Medicine,ident).salt_name is None and db.get(models.Medicine,ident).strength is None

PI='NEXPRO IT 2. Qualitative and quantitative composition Each hard gelatin capsule contains: Esomeprazole Magnesium Trihydrate I.P equivalent to Esomeprazole 40 mg (As enteric coated pellets) Itopride Hydrochloride I.P 150 mg (As sustained release pellets) 3. Dosage form and strength'
@pytest.mark.parametrize('change',[lambda s:s.replace('40 mg','80 mg'),lambda s:s.replace('150 mg','75 mg'),lambda s:s.replace('Each hard gelatin capsule','Each tablet'),lambda s:s.replace('NEXPRO IT','NEXPRO RD'),lambda s:s.replace('equivalent to Esomeprazole 40 mg','unclear')])
def test_missing_or_contradictory_source_composition_rejected(change):
    with pytest.raises(ValueError):india_products.parse_nexpro_page(change(PI))

def test_narrow_live_parser_composition_only():
    e=india_products.parse_nexpro_page(PI+' Typical dosing is irrelevant.')
    assert e['evidence_kind']=='live_official_composition' and not any(k in e for k in ['dose','duration','frequency','instructions'])

def test_external_offline_does_not_falsify_retrieval_date(monkeypatch):
    def fail(*a):raise httpx.ConnectError('private URL or key must never appear')
    monkeypatch.setattr(india_products,'refresh',fail)
    e=india_products.lookup('Nexpro IT',True)
    assert e['retrieved_at']==india_products.CHECKED and 'unavailable' in e['lookup_note'] and 'private' not in str(e)

def test_stale_snapshot_fails_closed(monkeypatch):
    monkeypatch.setattr(india_products,'fresh',lambda *a:False)
    assert india_products.lookup('Nexpro IT')['status']=='unknown'
    monkeypatch.setattr(india_products,'refresh',lambda *a:(_ for _ in ()).throw(httpx.ConnectError('offline')))
    assert india_products.lookup('Nexpro IT',True)['status']=='unknown'

def test_no_arbitrary_document_urls():
    with pytest.raises(ValueError):india_products.refresh({'source_url':'http://127.0.0.1/private'})

def test_expanded_sources_require_new_consent_and_withdrawal(env,monkeypatch):
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name=None,strength=None)
    with env.Session() as db:db.add(models.Consent(user_id=1,version='2026-11-product-lookup-v1',accepted_at=datetime.now()));db.commit()
    called=[];monkeypatch.setattr(india_products,'refresh',lambda e:called.append(e['source_url']) or copy.deepcopy(e))
    assert lookup(env,ident,'Nexpro IT',True).status_code==403
    assert env.client.post('/medicine-lookup/consent',headers=env.headers,json={'version':smart_routes.LOOKUP_CONSENT,'accept':True}).status_code==200
    assert lookup(env,ident,'Nexpro IT',True).status_code==200 and called==[india_products.SOURCE]
    env.client.delete('/consent',headers=env.headers)
    assert lookup(env,ident,'Nexpro IT',True).status_code==403 and len(called)==1

def test_indian_lookup_owner_isolation(env):
    ident,_=add(env,name='Nexpro IT',confirmed=False,user_id=2)
    assert lookup(env,ident,'Nexpro IT').status_code==404


def records(env):
    for n in range(7):add(env,name=f'Synthetic Unknown {n}',salt_name=None,strength=None)
    add(env,name='Synthetic Verified A',salt_name='Paracetamol',salt_source='generic')
    add(env,name='Synthetic Verified B',salt_name='Acetaminophen',salt_source='generic')
    add(env,name='OTHER_ACCOUNT_PRIVATE',user_id=2)
    with env.Session() as db:
        db.add(models.Allergy(user_id=1,substance='Fictional allergen',reaction='Fictional rash',severity='mild'))
        db.add(models.Condition(user_id=1,name='Fictional condition',acuity_type='chronic',status='ongoing'));db.commit()

def test_complex_question_balanced_nonrepeating_and_grounded(env):
    records(env);r=ask(env,QUESTION);assert r.status_code==200
    body=r.json();assert body['structured'] and body['provider']=='local'
    topics={f['topic'] for f in body['facts']}
    assert {'medicines','allergies','conditions','safety','missing','duplicates','exposure','limits'}<=topics
    assert '7 medicines still need ingredient verification' in body['answer'] and '1 repeated ingredients' in body['answer']
    assert 'OTHER_ACCOUNT_PRIVATE' not in r.text and 'No salt name is saved' not in body['answer']
    assert len([f for f in body['facts'] if f['source_label']=='Coverage details'])==0
    assert any('Synthetic Unknown' in f['text'] for f in body['details'])
    assert all(f['source_path'] in {'/medicines','/allergies','/conditions','/safety','/today'} for f in body['facts']+body['details'])
    assert 'cannot be established confidently' in body['answer']

def test_patient_reported_duplicate_not_independently_proven(env):
    add(env,salt_name='DrugX',salt_source='patient');add(env,salt_name='DrugX',salt_source='patient')
    body=ask(env,'Which ingredients are verified and what duplicate medicines can be established?').json()
    assert 'No duplicate ingredient can be established across the verified' in body['answer'] and '2 have patient-entered' in body['answer']
    assert any(f['source_label']=='Existing duplicate finding' for f in body['details'])

def test_same_name_distinct_records_count_as_duplicate(env):
    add(env,name='Same synthetic',salt_name='Paracetamol',salt_source='generic')
    add(env,name='Same synthetic',salt_name='Paracetamol',salt_source='generic')
    assert '1 repeated ingredients' in ask(env,'Which verified ingredients are duplicates?').json()['answer']

def test_current_verification_excludes_stopped_future_and_drafts(env):
    add(env,name='Active synthetic',salt_source='generic')
    add(env,name='Stopped private',stopped_on=TODAY,end_date=TODAY-timedelta(days=1))
    add(env,name='Future private',start_date=TODAY+timedelta(days=3))
    add(env,name='Draft private',confirmed=False)
    r=ask(env,'Which active ingredients are verified or missing?').json()
    assert '1 active confirmed medicines' in r['answer']
    assert not any(any(word in f['text'] for word in ['Stopped private','Future private','Draft private']) for f in r['details'] if f['topic']=='medicines')

def test_severe_engine_warning_survives_groq_selection(env,monkeypatch):
    add(env,salt_name='DrugX');add(env,salt_name='DrugY')
    with env.Session() as db:db.add(models.DrugInteraction(drug_a='drugx',drug_b='drugy',level='Major'));db.commit()
    allow(env);monkeypatch.setattr(chat_routes,'select_facts',lambda q,f:([f[-1].id],'groq'))
    body=ask(env,QUESTION,True).json()
    assert any('MAJOR' in f['text'] and f['important'] for f in body['facts'])
    assert body['provider']=='groq'

def test_dose_history_retrieval_does_not_create_tracking_or_claim_consumption(env):
    add(env)
    with env.Session() as db:assert db.query(models.DoseTracking).count()==0
    body=ask(env,'Review my dose and reminder history with active medicines and allergies').json()
    assert 'Taken marks' in body['answer'] and 'do not prove ingestion' in body['answer']
    with env.Session() as db:assert db.query(models.DoseTracking).count()==0


def fact():return Fact(id='F1',topic='safety',text='Synthetic engine limitation.',source_label='Safety',source_path='/safety')

def test_truncated_http200_has_explicit_category(groq_transport,monkeypatch):
    state,sent=groq_transport
    original=chat_service.httpx.Client.post
    def truncated(self,*a,**k):
        original(self,*a,**k)
        return httpx.Response(200,json={'choices':[{'finish_reason':'length','message':{'content':'{"selected_fact_ids":['}}]})
    monkeypatch.setattr(chat_service.httpx.Client,'post',truncated)
    assert chat_service.select_facts('Synthetic multi-record question',[fact()])==([], 'output_truncated')
    assert chat_service.diagnostics.get()['category']=='completion_limit'

def test_safe_diagnostics_never_log_question_or_raw_provider_body(groq_transport,caplog):
    state,_=groq_transport;state['content']='private raw provider text'
    with caplog.at_level(logging.INFO,logger='medsafety.groq'):
        assert chat_service.select_facts('Private patient question',[fact()])==([], 'invalid_response')
    assert 'json_or_schema_invalid' in caplog.text and 'Private patient' not in caplog.text and 'private raw' not in caplog.text and 'synthetic-secret' not in caplog.text

def test_token_budget_model_compatibility_and_context_bound(groq_transport,monkeypatch):
    _,sent=groq_transport
    monkeypatch.setenv('GROQ_MAX_COMPLETION_TOKENS','99999')
    many=[Fact(id=f'F{i}',topic=f'topic{i%6}',text='x'*1000,source_label='Source',source_path='/safety') for i in range(1,101)]
    chat_service.select_facts('Synthetic question',many)
    payload=sent[-1]['json'];data=json.loads(payload['messages'][1]['content'])
    assert payload['max_completion_tokens']==4096 and len(data['facts'])<=40 and len(json.dumps(data).encode())<13000
    monkeypatch.setenv('GROQ_MODEL','custom/model');chat_service.select_facts('Synthetic question',[fact()])
    assert sent[-1]['json']['response_format']=={'type':'json_object'} and 'reasoning_effort' not in sent[-1]['json']

def test_retry_default_disabled_and_opt_in_bounded(groq_transport,monkeypatch):
    state,sent=groq_transport;state['status']=503
    assert chat_service.select_facts('Synthetic question',[fact()])[1]=='unavailable'
    assert len([s for s in sent if 'url' in s])==1
    monkeypatch.setenv('GROQ_TRANSIENT_RETRIES','1');sent.clear()
    chat_service.select_facts('Synthetic question',[fact()]);assert len([s for s in sent if 'url' in s])==2


def test_withdrawal_stops_retry(groq_transport,monkeypatch):
    state,sent=groq_transport;state['status']=503;monkeypatch.setenv('GROQ_TRANSIENT_RETRIES','1')
    checks=iter([True,False]);token=chat_service.permission_guard.set(lambda:next(checks))
    try:assert chat_service.select_facts('Synthetic question',[fact()])[1]=='consent_withdrawn'
    finally:chat_service.permission_guard.reset(token)
    assert len([s for s in sent if 'url' in s])==1


def test_timeout_and_bad_json_never_retried(groq_transport,monkeypatch):
    state,sent=groq_transport;monkeypatch.setenv('GROQ_TRANSIENT_RETRIES','1')
    state['error']=httpx.ReadTimeout('private timeout')
    assert chat_service.select_facts('Synthetic question',[fact()])[1]=='timeout' and len([s for s in sent if 'url' in s])==1
    state['error']=None;state['content']='invalid';sent.clear()
    assert chat_service.select_facts('Synthetic question',[fact()])[1]=='invalid_response' and len([s for s in sent if 'url' in s])==1


def test_provider_cannot_create_new_medical_sentences(groq_transport):
    state,_=groq_transport;state['content']=json.dumps({'selected_fact_ids':['F1'],'answer':'All medicines are safe. Double your dose.'})
    assert chat_service.select_facts('Synthetic question',[fact()])==([], 'invalid_response')

def test_live_groq_failure_falls_back_to_balanced_summary(env,monkeypatch):
    records(env);allow(env)
    monkeypatch.setattr(chat_routes,'select_facts',lambda *a:([],'output_truncated'))
    body=ask(env,QUESTION,True).json()
    assert body['provider']=='local' and 'cut short' in body['notice'] and '7 medicines still need' in body['answer']
    assert {'allergies','conditions'}<={f['topic'] for f in body['facts']}

def test_history_only_question_does_not_retrieve_unrelated_allergies_or_conditions(env):
    records(env)
    body=ask(env,'Show my dose history and Taken marks').json()
    assert body['structured'] and {f['topic'] for f in body['facts']+body['details']}=={'history'}
    assert 'Fictional allergen' not in str(body) and 'Fictional condition' not in str(body)

def test_ingredient_only_review_does_not_disclose_unrequested_conditions(env):
    records(env)
    body=ask(env,'Which active ingredients are verified or missing?').json()
    assert 'Fictional allergen' not in str(body) and 'Fictional condition' not in str(body)

def test_contradictory_live_evidence_is_not_offline_snapshot_fallback(monkeypatch):
    monkeypatch.setattr(india_products,'refresh',lambda *a:india_products.parse_nexpro_page(PI.replace('150 mg','75 mg')))
    e=india_products.lookup('Nexpro IT',True)
    assert e['status']=='conflict' and not e['ingredients'] and e['verification']=='source_review_required'


def test_known_source_conflict_persists_across_local_lookup_and_pack_alias(env,monkeypatch):
    ident,_=add(env,name='Nexpro IT',confirmed=False,salt_name=None,strength=None)
    env.client.post('/medicine-lookup/consent',headers=env.headers,json={'version':smart_routes.LOOKUP_CONSENT,'accept':True})
    monkeypatch.setattr(india_products,'refresh',lambda *a:india_products.parse_nexpro_page(PI.replace('150 mg','75 mg')))
    assert lookup(env,ident,'Nexpro IT',True).json()['status']=='conflict'
    alias,_=add(env,name='Cap. Nexpro IT',confirmed=False,salt_name=None,strength=None)
    assert lookup(env,alias,'Cap. Nexpro IT').json()['status']=='conflict'
    with env.Session() as db:
        m=db.get(models.Medicine,ident);assert m.unclear and m.salt_name is None and m.strength is None
    monkeypatch.setattr(india_products,'refresh',lambda *a:india_products.parse_nexpro_page(PI))
    assert lookup(env,ident,'Nexpro IT',True).json()['status']=='exact'


def test_newer_live_verified_cache_is_not_replaced_with_older_snapshot(env,monkeypatch):
    name='Nexpro IT';live=india_products.parse_nexpro_page(PI)
    with env.Session() as db:
        stamp=datetime.fromisoformat(live['retrieved_at'].replace('Z','+00:00')).replace(tzinfo=None)
        db.add(ProductCache(query_key=product_lookup.query_key(name),evidence_json=json.dumps(live),retrieved_at=stamp));db.commit()
    ident,_=add(env,name=name,confirmed=False,salt_name=None,strength=None)
    evidence=lookup(env,ident,name).json()
    assert evidence['evidence_kind']=='live_official_composition' and evidence['retrieved_at']==live['retrieved_at']

@pytest.mark.parametrize("written_form", ["capsule", "syrup", "injection"])
def test_separately_extracted_form_conflict_requires_review_even_with_bare_brand_name(env,written_form):
    ident,_=add(env,name='Nexpro 20',confirmed=False,salt_name=None,strength=None,autofill_json=json.dumps({'version':'smart-v1','dosage_form':written_form,'field_sources':{},'review_fields':[]}))
    assert lookup(env,ident,'Nexpro 20').json()['status']=='exact'
    with env.Session() as db:
        m=db.get(models.Medicine,ident)
        assert m.unclear and metadata(m)['dosage_form']==written_form and 'dosage_form' in metadata(m)['review_fields']
    assert env.client.post(f'/medicines/{ident}/confirm',headers=env.headers).status_code==409
