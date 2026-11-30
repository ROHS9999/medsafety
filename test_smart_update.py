"""Synthetic smart extraction, API contract mocks, consent and dose tracking regression."""
import json
from datetime import timedelta
from types import SimpleNamespace
import httpx
import pytest
from sqlalchemy import create_engine, inspect
import models, brands, checker, reading_job
import product_lookup as products
import smart_routes, schedule_ack
import smart_autofill as smart
from smart_models import ProductCache, ScheduleAcknowledgement, upgrade
from reader import PrescriptionRead, ReadMedicine
from test_daily_exposure import env, add, TODAY

class Matcher:
    def identify(self, name): return None,None

def parsed(text='T. Synthetic 250 mg 1 OD', **fields):
    data=dict(written_text=text,name='Synthetic',strength='250 mg',dose='1',frequency='OD',duration=None,unclear=False)
    data.update(fields)
    return smart.prepare(checker.check_medicine(ReadMedicine(**data)),Matcher())

def lookup(env, ident, name, external=False):
    return env.client.post(f'/medicines/{ident}/autofill',json={'product_name':name,'external':external},headers=env.headers)

def allow(env):
    return env.client.post('/medicine-lookup/consent',json={'version':smart_routes.LOOKUP_CONSENT,'accept':True},headers=env.headers)

def product_data(name='Synthetic 250 MG Oral Tablet',components=None,**attrs):
    return {'rxcuiStatusHistory':{'metaData':{'status':'Active','isCurrent':'YES'},'attributes':{'rxcui':'123','name':name,'tty':'SCD',**attrs},'definitionalFeatures':{'doseFormConcept':[{'doseFormName':'Oral Tablet'}],'ingredientAndStrength':components or [dict(bossName='Synthetic hydrochloride',activeIngredientName='Synthetic',numeratorValue='250',numeratorUnit='MG',denominatorValue='1',denominatorUnit='EACH')]}}}

def provider(monkeypatch,data=None,ids=None):
    calls=[]
    def get(path,params=None):
        calls.append((path,params))
        return {'idGroup':{'rxnormId':['123'] if ids is None else ids}} if path=='rxcui.json' else data or product_data()
    monkeypatch.setattr(products,'get_json',get)
    return calls

@pytest.mark.parametrize('freq,count',[('OD',1),('BD',2),('TDS',3),('QID',4),('Once daily',1),('Twice daily',2),('Twice daily (BD)',2),('1-0-1',2),('1-1-1',3)])
def test_frequency_does_not_invent_times(freq,count):
    from reminders import parse_frequency
    r=parse_frequency(freq);assert r.understood and r.times_per_day==count and not r.slots

def test_conflicting_frequency():
    from reminders import parse_frequency
    assert not parse_frequency('Once daily (BD)').understood

def test_literal_autofill_no_dates_or_duration():
    d=parsed();assert d['dose']=='1 tablet' and d['frequency']=='OD'
    assert d['start_date'] is d['end_date'] is d['duration_days'] is None
    assert not d['confirmed'] and not d['unclear']
    assert json.loads(d['autofill_json'])['original']=='T. Synthetic 250 mg 1 OD'

def test_po_is_route_not_tablet():
    d=parsed('Synthetic 1 PO OD',strength=None,route='PO')
    assert d['dose']=='1 unit' and json.loads(d['autofill_json'])['route']=='oral'
    assert json.loads(d['autofill_json'])['dosage_form'] is None

def test_field_uncertainty_removes_affected_value():
    d=parsed(unclear=True,uncertain_fields=['strength'])
    assert d['strength'] is None and d['dose']=='1 tablet' and d['unclear']

def test_unwritten_extras_removed():
    d=parsed(route='oral',start_date='2026-11-19',active_ingredients='Invented',instructions='after food')
    assert d['start_date'] is None and d['salt_name'] is None and d['instructions'] is None and d['unclear']

@pytest.mark.parametrize('freq,dose',[('1-0-1','1 tablet'),('2-0-2','2 tablet'),('1-1-1','1 tablet')])
def test_absolute_pattern_quantities(freq,dose):
    d=parsed(f'T. Synthetic {freq}',strength=None,dose=None,frequency=freq)
    assert d['dose']==dose and not d['unclear']

@pytest.mark.parametrize('freq,dose',[('2-0-2','1'),('1-0-2',None)])
def test_conflicting_or_variable_pattern(freq,dose):
    d=parsed(f'T. Synthetic {dose or ""} {freq}',strength=None,dose=dose,frequency=freq)
    assert d['dose'] is None and d['unclear']

def test_dates_and_duration_only_same_line():
    d=parsed('Synthetic 1 OD 2026-11-19 5 days',strength=None,duration='5 days',start_date='2026-11-19')
    assert d['start_date'].isoformat()=='2026-11-19' and d['end_date'].isoformat()=='2026-11-23'
    d=parsed('Synthetic 1 OD 03/04/2026 1 month',strength=None,duration='1 month',start_date='03/04/2026')
    assert d['start_date'] is d['end_date'] is d['duration_days'] is None and d['unclear']

def test_written_clock_only():
    assert parsed('Synthetic 1 OD 9 AM',strength=None,frequency='OD 9 AM')['frequency']=='09:00'
    assert parsed('Synthetic 1 BD 9 AM',strength=None,frequency='BD 9 AM')['unclear']

def test_background_draft_then_confirm_has_no_invented_dates(env):
    _,rxid=add(env,confirmed=False)
    result=checker.check_prescription(PrescriptionRead(extraction_version='smart-v1',prescription_date='2026-11-19',doctor_name=None,medicine_lines_on_page=1,medicines=[ReadMedicine(written_text='Synthetic 1 PO OD',name='Synthetic',strength=None,dose='1',frequency='OD',duration=None,unclear=False,route='PO')]))
    with env.Session() as db:
        reading_job.save_reading(db,db.get(models.Prescription,rxid),result)
        m=db.query(models.Medicine).filter_by(prescription_id=rxid).one();ident=m.id
        assert not m.confirmed and not m.start_date and m.dose=='1 unit'
    r=env.client.post(f'/medicines/{ident}/confirm',headers=env.headers)
    assert r.status_code==200 and r.json()['start_date'] is None and r.json()['end_date'] is None

def test_verified_local_source_without_strength_guess(env,monkeypatch):
    table=brands.load_brands();key=next(k for k,v in table.official.items() if v);name=table.brands[key]
    ident,_=add(env,name=name,confirmed=False,strength=None,salt_name=None)
    monkeypatch.setattr(products,'get_json',lambda *a,**kw:pytest.fail('no external call'))
    r=lookup(env,ident,name);assert r.status_code==200 and r.json()['status']=='exact'
    assert all(i['strength'] is None for i in r.json()['ingredients']) and r.json()['source_url'].startswith('http')
    with env.Session() as db:
        m=db.get(models.Medicine,ident);assert m.salt_source=='brand_verified' and m.strength is None and not m.confirmed

def test_unknown_local_fallback(env,monkeypatch):
    ident,_=add(env,name='Qqsyntheticunknown',salt_name=None,confirmed=False)
    monkeypatch.setattr(products,'get_json',lambda *a,**kw:pytest.fail('no external call'))
    r=lookup(env,ident,'Qqsyntheticunknown').json();assert r['status']=='unknown' and not r['ingredients']

def test_retailer_draft_not_promoted(env):
    table=brands.load_brands();key=next(k for k,v in table.official.items() if not v)
    with env.Session() as db:e=products.lookup(db,table.brands[key]);assert e['status']=='candidate'
    m=SimpleNamespace(autofill_json=None,strength=None,salt_name=None);products.apply_product(m,e)
    assert m.salt_name is None and m.strength is None

def test_authoritative_exact_product_cache_provenance_no_dose_change(env,monkeypatch):
    name='Synthetic 250 MG Oral Tablet';ident,_=add(env,name=name,salt_name=None,strength=None,confirmed=False)
    calls=provider(monkeypatch);assert allow(env).status_code==200
    r=lookup(env,ident,name,True);assert r.status_code==200 and r.json()['record_id']=='123'
    assert r.json()['ingredients'][0]['name']=='Synthetic hydrochloride' and r.json()['ingredients'][0]['strength']=='250 mg/tablet'
    assert calls[0][1]=={'name':name,'search':0,'allsrc':0}
    with env.Session() as db:
        m=db.get(models.Medicine,ident);assert m.strength=='250 mg/tablet' and m.salt_source=='rxnorm_authoritative' and not m.confirmed
        assert m.dose=='1 tablet' and m.frequency=='BD' and db.query(ProductCache).count()==1
    assert lookup(env,ident,name).json()['cached'] and len(calls)==2

def test_combination_strengths_need_all_components():
    components=[dict(bossName='A',numeratorValue='500',numeratorUnit='MG',denominatorValue='1',denominatorUnit='EACH'),dict(bossName='B',numeratorValue='125',numeratorUnit='MG',denominatorValue='1',denominatorUnit='EACH')]
    e=products.parse_product(product_data(components=components),'123');m=SimpleNamespace(autofill_json=None,salt_name=None,strength=None,unclear=False);products.apply_product(m,e)
    assert m.salt_name=='A + B' and m.strength=='A 500 mg/tablet + B 125 mg/tablet'
    components[1].pop('numeratorValue');e=products.parse_product(product_data(components=components),'123')
    m=SimpleNamespace(autofill_json=None,salt_name=None,strength=None,unclear=False);products.apply_product(m,e);assert m.strength is None

@pytest.mark.parametrize('ids',[[],['123','124']])
def test_no_match_and_ambiguous_variant(env,monkeypatch,ids):
    ident,_=add(env,name='Qqsyntheticunknown',salt_name=None,confirmed=False);calls=provider(monkeypatch,ids=ids);allow(env)
    r=lookup(env,ident,'Qqsyntheticunknown',True).json();assert r['status'] in {'unknown','ambiguous'} and len(calls)==1
    with env.Session() as db:assert db.get(models.Medicine,ident).salt_name is None

@pytest.mark.parametrize('tty',['BN','IN','SCDG','SBDG'])
def test_non_specific_product_rejected(tty):
    assert products.parse_product(product_data(tty=tty),'123') is None

def test_similar_wording_candidate_only(env,monkeypatch):
    ident,_=add(env,name='Qqsyntheticunknown',salt_name=None,confirmed=False);provider(monkeypatch);allow(env)
    r=lookup(env,ident,'Qqsyntheticunknown',True).json();assert r['status']=='candidate' and r['candidate']['record_id']=='123'
    with env.Session() as db:assert db.get(models.Medicine,ident).salt_name is None

def test_conflicting_verified_fields_not_overwritten(env,monkeypatch):
    name='Synthetic 250 MG Oral Tablet';ident,_=add(env,name=name,salt_name='Other',salt_source='brand_verified',strength='500 mg/tablet',confirmed=False)
    provider(monkeypatch);allow(env);lookup(env,ident,name,True)
    with env.Session() as db:
        m=db.get(models.Medicine,ident);assert m.salt_name=='Other' and m.strength=='500 mg/tablet' and m.unclear
        assert set(smart.metadata(m)['review_fields'])=={'salt_name','strength'}
    assert env.client.post(f'/medicines/{ident}/confirm',headers=env.headers).status_code==409

def test_offline_is_safe_local_fallback(env,monkeypatch):
    ident,_=add(env,name='Qqsyntheticunknown',salt_name=None,confirmed=False)
    def fail(*a,**kw):raise httpx.ConnectError('private error')
    monkeypatch.setattr(products,'get_json',fail);allow(env);r=lookup(env,ident,'Qqsyntheticunknown',True)
    assert r.status_code==200 and 'unavailable' in r.json()['lookup_note'] and 'private error' not in r.text

def test_withdrawal_and_local_mode(env,monkeypatch):
    ident,_=add(env,name='Qqsyntheticunknown',confirmed=False)
    monkeypatch.setattr(products,'get_json',lambda *a,**kw:pytest.fail('no call after withdrawal'))
    assert lookup(env,ident,'Qqsyntheticunknown',True).status_code==403
    allow(env);env.client.delete('/consent',headers=env.headers)
    assert not env.client.get('/medicine-lookup/consent',headers=env.headers).json()['accepted']
    assert lookup(env,ident,'Qqsyntheticunknown',True).status_code==403 and lookup(env,ident,'Qqsyntheticunknown').status_code==200

def test_lookup_auth_and_owner(env):
    ident,_=add(env,name='Qqsyntheticunknown',confirmed=False,user_id=2)
    assert env.client.post(f'/medicines/{ident}/autofill',json={'product_name':'Qqsyntheticunknown'}).status_code==401
    assert lookup(env,ident,'Qqsyntheticunknown').status_code==404
    own,_=add(env,name='Qqsyntheticunknown');assert lookup(env,own,'Qqsyntheticunknown').status_code==409

@pytest.mark.parametrize('name',['Name patient Rohan','Name\nDOB 1999','name@example.com','https://other.example/x','Take Drug daily'])
def test_product_only_query(name):
    with pytest.raises(ValueError):products.validate_query(name)

def test_patient_edit_and_separate_confirm(env):
    ident,_=add(env,**parsed(unclear=True,uncertain_fields=['strength']))
    r=env.client.put(f'/medicines/{ident}',json={'name':'Synthetic','strength':'250 mg','dose':'1 tablet','frequency':'OD'},headers=env.headers)
    assert r.status_code==200 and not r.json()['confirmed'] and not r.json()['unclear'] and r.json()['start_date'] is None
    r=env.client.post(f'/medicines/{ident}/confirm',headers=env.headers)
    assert r.status_code==200 and r.json()['confirmed'] and r.json()['start_date'] is None

def ongoing(env,**kwargs):return add(env,frequency='Twice daily (BD)',duration_days=None,end_date=None,**kwargs)[0]
def choose(env,ident):assert env.client.put(f'/medicines/{ident}/times',json={'times':['08:00','20:00']},headers=env.headers).status_code==200
def ack(env,ident,**kwargs):return env.client.post(f'/medicines/{ident}/schedule-acknowledgement',json={'ongoing':True,'clinician_schedule_confirmed':True,**kwargs},headers=env.headers)
def doses(env,day=TODAY,back=0):
    r=env.client.get('/doses',params={'on_date':str(day),'days_back':back},headers=env.headers);assert r.status_code==200;return r.json()

def test_ongoing_ack_expiry_no_end_and_idempotence(env):
    ident=ongoing(env);choose(env,ident);assert not doses(env)['days'][0]['doses'] and doses(env)['plan_items'][0]['can_acknowledge_ongoing']
    r=ack(env,ident);assert r.status_code==200 and r.json()['prescribed_end_date'] is None
    assert len(doses(env)['days'][0]['doses'])==2 and not doses(env,TODAY+timedelta(days=7))['days'][0]['doses']
    ack(env,ident)
    with env.Session() as db:
        m=db.get(models.Medicine,ident);assert m.end_date is None and m.duration_days is None and db.query(ScheduleAcknowledgement).count()==1

@pytest.mark.parametrize('kwargs',[{'confirmed':False},{'dose':None},{'dose':'unclear'},{'start_date':None},{'start_date':TODAY+timedelta(days=2)},{'unclear':True}])
def test_incomplete_schedule_blocked(env,kwargs):
    ident=ongoing(env,**kwargs)
    if kwargs.get('confirmed',True):choose(env,ident)
    assert ack(env,ident).status_code==409

def test_ack_and_times_both_needed(env):
    ident=ongoing(env);assert ack(env,ident).status_code==409;choose(env,ident)
    assert ack(env,ident,ongoing=False).status_code==422 and ack(env,ident,clinician_schedule_confirmed=False).status_code==422

def test_changed_schedule_blocks_new_doses_keeps_taken_and_undo(env):
    ident=ongoing(env);choose(env,ident);ack(env,ident);body={'medicine_id':ident,'scheduled_date':str(TODAY),'slot':'08:00'}
    assert env.client.post('/doses/take',json=body,headers=env.headers).status_code==204
    with env.Session() as db:m=db.get(models.Medicine,ident);m.dose='2 tablets';db.commit()
    current=doses(env)['days'][0]['doses'];assert len(current)==1 and current[0]['status']=='taken'
    assert env.client.post('/doses/undo',json=body,headers=env.headers).status_code==204 and not doses(env)['days'][0]['doses']

def test_stop_completed_exposure_history(env):
    ident=ongoing(env);choose(env,ident);ack(env,ident);body={'medicine_id':ident,'scheduled_date':str(TODAY),'slot':'08:00'}
    env.client.post('/doses/take',json=body,headers=env.headers)
    assert env.client.get('/safety/daily-exposure',headers=env.headers).json()['ingredients'][0]['total_mg_per_day']=='500'
    assert env.client.post(f'/medicines/{ident}/stop',json={},headers=env.headers).status_code==200 and ack(env,ident).status_code==409
    assert not doses(env)['plan_items'] and doses(env)['days'][0]['doses'][0]['status']=='taken'
    assert not env.client.get('/safety/daily-exposure',headers=env.headers).json()['ingredients']
    complete=add(env,start_date=TODAY-timedelta(days=5),end_date=TODAY-timedelta(days=1),duration_days=5)[0];assert ack(env,complete).status_code==409

def test_ack_owner_and_delete_cleanup(env):
    foreign=ongoing(env,user_id=2);assert ack(env,foreign).status_code==404
    ident=ongoing(env);choose(env,ident);ack(env,ident)
    assert env.client.delete(f'/medicines/{ident}',headers=env.headers).status_code==204
    with env.Session() as db:assert not db.query(ScheduleAcknowledgement).count()

def test_additive_idempotent_migration():
    engine=create_engine('sqlite://')
    with engine.begin() as con:
        con.exec_driver_sql('CREATE TABLE medicines (id INTEGER PRIMARY KEY, name VARCHAR)');con.exec_driver_sql("INSERT INTO medicines (name) VALUES ('Synthetic')")
    upgrade(engine);upgrade(engine);assert 'autofill_json' in {c['name'] for c in inspect(engine).get_columns('medicines')}
    with engine.connect() as con:assert con.exec_driver_sql('SELECT name FROM medicines').scalar()=='Synthetic'

def test_form_route_patient_edit_remains_draft(env):
    ident,_=add(env,**parsed())
    r=env.client.put(f'/medicines/{ident}/smart-review',json={'name':'Synthetic','dose':'1 tablet','frequency':'OD','dosage_form':'tablet','route':'oral'},headers=env.headers)
    assert r.status_code==200 and not r.json()['confirmed']
    assert r.json()['autofill']['route']=='oral' and r.json()['autofill']['field_sources']['route']=='patient review'
    assert env.client.put(f'/medicines/{ident}/smart-review',json={'name':'Synthetic'},headers={'Authorization':'Bearer invalid'}).status_code==401

def test_renewal_appends_window_preserving_earlier_history(env):
    ident=ongoing(env,start_date=TODAY-timedelta(days=8));choose(env,ident);ack(env,ident);doses(env)
    with env.Session() as db:
        row=db.query(ScheduleAcknowledgement).one()
        row.valid_from=TODAY-timedelta(days=8);row.review_on=TODAY-timedelta(days=1)
        db.get(models.DoseTracking,1).tracked_from=TODAY-timedelta(days=8)
        db.commit()
    assert not doses(env)['days'][0]['doses']
    assert ack(env,ident).status_code==200
    r=doses(env,TODAY,back=8)
    assert len(r['days'][0]['doses'])==2 and not r['days'][1]['doses'] and len(r['days'][2]['doses'])==2
    with env.Session() as db:assert db.query(ScheduleAcknowledgement).count()==2

@pytest.mark.parametrize('dose',['0 tablets','1 tablet','2 tablets'])
def test_unknown_duration_pattern_must_match_fixed_dose(env,dose):
    ident=add(env,frequency='2-0-2',dose=dose,end_date=None,duration_days=None)[0];choose(env,ident)
    assert ack(env,ident).status_code==(200 if dose=='2 tablets' else 409)

def test_lookup_does_not_log_product_query(caplog,monkeypatch):
    import logging
    from product_lookup import _HideProductQuery
    r=logging.LogRecord('httpx',logging.INFO,'',0,'HTTP Request: %s %s',('GET','https://rxnav.nlm.nih.gov/REST/rxcui.json?name=PrivateProduct'),None)
    assert _HideProductQuery().filter(r) and 'PrivateProduct' not in r.getMessage()

def test_malformed_provider_is_offline_fallback(env,monkeypatch):
    ident,_=add(env,name='Qqsyntheticunknown',confirmed=False)
    monkeypatch.setattr(products,'get_json',lambda *a,**k:None);allow(env)
    r=lookup(env,ident,'Qqsyntheticunknown',True)
    assert r.status_code==200 and 'unavailable' in r.json()['lookup_note']

def test_stale_product_cache_is_not_silently_reused(env,monkeypatch):
    name='Synthetic 250 MG Oral Tablet';ident,_=add(env,name=name,salt_name=None,strength=None,confirmed=False)
    with env.Session() as db:
        db.add(ProductCache(query_key=products.query_key(name),evidence_json=json.dumps(products.parse_product(product_data(),'123')),retrieved_at=products.now()-timedelta(days=31)));db.commit()
    monkeypatch.setattr(products,'get_json',lambda *a,**k:pytest.fail('local mode must not refresh externally'))
    assert lookup(env,ident,name).json()['status']=='unknown'


def test_actual_reader_boundary_marks_smart_without_live_gemini(tmp_path,monkeypatch):
    import reader
    path=tmp_path/'synthetic.png';path.write_bytes(b'synthetic-bytes-not-a-real-patient')
    payload=dict(prescription_date=None,doctor_name=None,medicine_lines_on_page=0,medicines=[])
    monkeypatch.setattr(reader,'ask_gemini',lambda *a:SimpleNamespace(text=json.dumps(payload)))
    assert reader.read_prescription(path,client=object()).extraction_version=='smart-v1'

def test_account_deletion_removes_acknowledgements_only_for_owner(env,tmp_path):
    import privacy
    ident=ongoing(env);choose(env,ident);ack(env,ident)
    other=ScheduleAcknowledgement(user_id=2,medicine_id=ongoing(env,user_id=2),fingerprint='synthetic',valid_from=TODAY,review_on=TODAY+timedelta(days=7),accepted_at=products.now())
    with env.Session() as db:
        db.add(other);db.commit()
        removed=privacy.delete_everything(db,db.get(models.User,1),str(tmp_path))
        assert removed['schedule_acknowledgements']==1
        assert db.query(ScheduleAcknowledgement).count()==1 and db.query(ScheduleAcknowledgement).one().user_id==2

def test_smart_edit_rejects_conflicting_course_dates(env):
    ident,_=add(env,**parsed())
    r=env.client.put(f'/medicines/{ident}/smart-review',json={'name':'Synthetic','dose':'1 tablet','frequency':'OD','start_date':str(TODAY),'end_date':str(TODAY+timedelta(days=3)),'duration_days':7},headers=env.headers)
    assert r.status_code==422
    with env.Session() as db:assert not db.get(models.Medicine,ident).confirmed

def test_new_smart_read_does_not_feed_retailer_draft_ingredient_into_safety():
    class DraftMatcher:
        def identify(self,name):return 'Unverified ingredient','brand_draft'
    medicine=checker.check_medicine(ReadMedicine(written_text='Synthetic 1 OD',name='Synthetic',strength=None,dose='1',frequency='OD',duration=None,unclear=False))
    result=smart.prepare(medicine,DraftMatcher())
    assert result['salt_name'] is None and result['salt_source'] is None and not result['confirmed']
