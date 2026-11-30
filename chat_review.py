"""Deterministic multi-record review. The model may order these facts; it cannot invent conclusions."""
import re
from collections import defaultdict
from datetime import date,timedelta
import ingredient_state,medstate,models
from chat_context import Fact,value,topics_for
from daily_exposure import build_daily_exposure
from safety import check_for_user,same_drug_key,split_salts
from smart_autofill import metadata

MAX_ACTIVE=500

def needs_review(question):
    if re.search(r"summari[sz]|overview|all my|health information|health record",question,re.I) and not re.search(r"ingredient|interaction|safety|duplicate",question,re.I):
        return False
    topics=topics_for(question)
    return (len(set(topics)&{'medicines','allergies','conditions','safety','missing','exposure'})>=3 or
            bool(re.search(r'ingredient|salt',question,re.I) and re.search(r'verif|duplicate|coverage|reliab|missing',question,re.I)) or
            bool(re.search(r'(?:dose|reminder).*(?:history|taken|missed)|(?:history|taken|missed).*(?:dose|reminder)',question,re.I)))

def history_review(db,uid):
    from reminders import todays_plan
    plan=todays_plan(db,uid)
    logs=db.query(models.DoseLog).filter(models.DoseLog.user_id==uid,models.DoseLog.scheduled_date>=date.today()-timedelta(days=6),models.DoseLog.scheduled_date<=date.today()).count()
    core=[Fact(id='R1',topic='history',text=f'{sum(i.schedule_status=="scheduled" for i in plan.items)} medicines have a complete schedule today; {logs} Taken marks are recorded in the last seven days. These marks do not prove ingestion or establish all missed doses.',source_label='Today and dose history',source_path='/today')]
    details=[Fact(id=f'D{n+1}',topic='history',text=f'{value(i.name)} — dose: {value(i.dose)}; frequency: {value(i.frequency)}; schedule: {i.schedule_status}; times: {", ".join(i.slots) or "not established"}'+(' (chosen by you, not clinician instructions)' if i.times_chosen_by_user else '')+'.',source_label='Recorded schedule',source_path='/today') for n,i in enumerate(plan.items[:20])]
    return core,details,len(plan.items)>20

def build_review(db,uid,question):
    if not (set(topics_for(question)) & {'allergies','conditions','safety','missing','exposure'}) and not re.search(r'ingredient|verif',question,re.I):
        return history_review(db,uid)
    requested=set(topics_for(question))
    clinical=bool(requested & {'safety','allergies','conditions'})
    core=[];details=[];truncated=False
    def add(topic,text,label,path,important=False,detail=False):
        nonlocal truncated
        target=details if detail else core
        if len(target)>=(60 if detail else 24):truncated=True;return
        target.append(Fact(id=f'{"D" if detail else "R"}{len(target)+1}',topic=topic,text=text,source_label=label,source_path=path,important=important))
    query=db.query(models.Medicine).filter_by(user_id=uid,confirmed=True).order_by(models.Medicine.id)
    rows=query.all()
    active=[m for m in rows if medstate.is_active(m) and (m.start_date is None or m.start_date<=date.today())]
    limited=len(active)>MAX_ACTIVE
    selected=active[:MAX_ACTIVE]
    verified=[];reported=[];unverified=[];strength_verified=0;groups=defaultdict(list)
    for m in selected:
        code,label=ingredient_state.status_of(m.salt_name,m.salt_source)
        review_fields=set(metadata(m).get('review_fields',[]))
        if review_fields & {'name','salt_name','active_ingredients'} or (m.unclear and not review_fields):
            code,label='not_verified','Identity still needs review'
        (verified if code=='verified' else reported if code=='patient_confirmed' else unverified).append(m)
        meta=metadata(m);e=meta.get('product_evidence') or {}
        # A source label alone cannot verify a patient-edited or differently recorded strength.
        ingredients=e.get('ingredients') or []
        from official_sources import fresh
        source_current = e.get('status')=='exact' and fresh(e)
        composition_note = ('dated official product evidence is stale; verify the current pack' if e.get('verification') in {'manufacturer_official','authoritative_terminology'} and not source_current else e.get('verification_category') or e.get('verification') or 'no independently verified product composition')
        expected=(ingredients[0].get('strength') if len(ingredients)==1 else ' + '.join(f"{i['name']} {i['strength']}" for i in ingredients if i.get('strength')))
        proof=bool(ingredients and all(i.get('strength') for i in ingredients) and source_current and m.salt_name==' + '.join(i['name'] for i in ingredients) and
            e.get('verification') in {'manufacturer_official','authoritative_terminology'} and m.strength==expected and
            not (review_fields & {'strength','name','salt_name','active_ingredients'}) and
            meta.get('field_sources',{}).get('strength') in {'manufacturer_official','authoritative_terminology'})
        strength_verified+=int(proof)
        if code=='verified':
            for salt in split_salts(m.salt_name or ''):groups[same_drug_key(salt)].append(m.name)
        add('medicines',f'{value(m.name)} — ingredient: {value(m.salt_name)}; {label}; strength: {value(m.strength)} ({"source-supported" if proof else "recorded only; independent product verification not established"}); product evidence: {value(composition_note)}; dose: {value(m.dose)}; frequency: {value(m.frequency)}.', 'Medicine record','/medicines',detail=True)
    add('medicines',f'{len(active)} active confirmed medicines recorded. {len(verified)} have verified ingredient mappings; {len(reported)} have patient-entered or prescription-read ingredients; {len(unverified)} medicines still need ingredient verification.'+(' Review is limited to the first 500 records.' if limited else ''),'Current medicines','/medicines',bool(unverified or reported))
    add('verification',f'{strength_verified} medicine strengths match supported product evidence. Other saved strengths are recorded instructions, not independently verified composition. Ingredient verification does not verify dose, duration or all safety risks.','Product verification','/medicines')
    for topic,cls,path,format_ in [('allergies',models.Allergy,'/allergies',lambda a:f'{value(a.substance)} — {value(a.reaction)}; severity {value(a.severity)}'),('conditions',models.Condition,'/conditions',lambda c:f'{value(c.name)} — {value(c.status)}')]:
        if topic not in requested and 'safety' not in requested:
            continue
        records=db.query(cls).filter_by(user_id=uid).order_by(cls.id).all()
        names=[value(a.substance if topic=='allergies' else a.name) for a in records]
        add(topic,f'Recorded {topic}: '+(', '.join(names[:3])+(f' and {len(names)-3} more' if len(names)>3 else '') if names else 'none recorded; absence of a record is not a negative medical finding')+'.','Saved '+topic,path)
        for r in records[:12]:add(topic,format_(r),'Saved '+topic,path,detail=True)
        truncated |= len(records)>12
    report=check_for_user(db,uid)
    warnings=[]
    for field in ('allergy_warnings','illness_warnings','interactions','unrated'):
        for w in (getattr(report,field) if clinical else []):
            urgent=field=='allergy_warnings' or getattr(w,'severity','')=='Major' or getattr(w,'level','')=='Avoid'
            warnings.append((urgent,w))
    warnings.sort(key=lambda pair:not pair[0])
    for urgent,w in warnings[:8]:add('safety',value(w.message),'Existing safety-engine finding','/safety',urgent)
    for urgent,w in warnings[8:40]:add('safety',value(w.message),'Additional engine finding','/safety',urgent,detail=True)
    if not warnings and clinical:add('safety','No warnings were reported in available engine checks. Missing coverage prevents an all-clear conclusion.','Safety engine','/safety')
    missing_ids={m.medicine_id for m in report.not_checked}
    add('missing',f'{len(missing_ids)} medicines could not be fully assessed by the existing safety engine. Missing or unverified ingredients limit interaction and allergy matching; absence of a matching warning cannot rule out risk.','Safety coverage','/safety',True)
    # Repeated coverage reasons are details, not repeated patient-facing paragraphs.
    for m in report.not_checked[:20]:add('missing',f'{value(m.name)}: {value(m.reason)}','Coverage details','/safety',detail=True)
    duplicates=[(salt,list(dict.fromkeys(names))) for salt,names in groups.items() if len(set(names))>1]
    # Count distinct medicine IDs too when equal product names occur twice.
    counts=defaultdict(set)
    for m in verified:
        for salt in split_salts(m.salt_name or ''):counts[same_drug_key(salt)].add(m.id)
    duplicates=[(salt,ids) for salt,ids in counts.items() if len(ids)>1]
    add('duplicates',(f'{len(duplicates)} repeated ingredients can be established across verified recorded mappings.' if duplicates else 'No duplicate ingredient can be established across the verified recorded mappings.')+
        (' Unknown and patient-reported ingredients prevent ruling out additional duplicates.' if unverified or reported else ' This does not establish dose safety.'),'Ingredient comparison','/safety',bool(duplicates))
    for salt,ids in duplicates[:8]:add('duplicates',f'{value(salt)} is recorded in {len(ids)} medicines with verified mappings; this is not an overdose diagnosis.','Recorded ingredient comparison','/safety',detail=True)
    for item in report.duplicates[:8]:add('duplicates',value(item.message)+' This engine finding uses recorded ingredient names; pack verification may be incomplete.','Existing duplicate finding','/safety',detail=True)
    exposure=None
    if requested & {'exposure','safety'}:
        exposure=build_daily_exposure(db,uid)
        add('exposure',f'Scheduled daily exposure is {exposure.status.replace("_"," ")}. It is calculated from saved instructions, not proof of consumption. Clinical dose-limit assessment remains unavailable.','Daily Medicine Exposure','/safety')
        for item in exposure.ingredients[:8]:
            amount=item.total_mg_per_day if item.status=='complete' else item.subtotal_mg_per_day
            add('exposure',f'{value(item.ingredient)}: {item.status}; scheduled {"total" if item.status=="complete" else "incomplete subtotal"} {str(amount)+" mg/day" if amount is not None else "unavailable"}.','Exposure calculation','/safety',detail=True)
    if re.search(r'dose|reminder|taken|missed|history',question,re.I):
        from reminders import todays_plan
        plan=todays_plan(db,uid)
        logs=db.query(models.DoseLog).filter(models.DoseLog.user_id==uid,models.DoseLog.scheduled_date>=date.today()-timedelta(days=6),models.DoseLog.scheduled_date<=date.today()).count()
        add('history',f'{sum(i.schedule_status=="scheduled" for i in plan.items)} medicines have a complete schedule today; {logs} Taken marks are recorded in the last seven days. These marks do not prove ingestion or establish all missed doses.','Today and dose history','/today')
    add('limits','Overall medication safety cannot be established confidently from these records alone. Verify exact packs, ingredient-specific strengths and prescribed schedules, and review recorded allergies, conditions and engine warnings with your clinician or pharmacist.','Assessment limitations','/safety',True)
    truncated |= limited or len(report.not_checked)>20 or len(warnings)>40 or (exposure is not None and len(exposure.ingredients)>8)
    return core,details, bool(truncated)
