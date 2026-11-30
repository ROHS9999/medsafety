import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { CalendarDays, Check, Clock3, AlertTriangle, ArrowRight, FileWarning, Plus, Upload, Send, Syringe, ShieldCheck, RefreshCw } from 'lucide-react';
import FloatingField from './FloatingField';
import useOverviewData from './useOverviewData';
import { profileCompletion, readingUsage } from './dashboardPresentation.mjs';
import { safetySummary } from './safetyPresentation.mjs';
import { localDay, localClock } from './notifications.mjs';
import { activeMedicines, medicinesNeedingReview, calculationCoverage, nextRecordedDose, reminderPreview } from './overviewModel.mjs';

function Resource({ state, children, retry, fallback='These records are unavailable.' }) {
  if (state.loading) return <p role="status">Loading your records…</p>;
  if (state.error) return <div className="ms-overview-error" role="alert"><p>{state.error}</p><button type="button" onClick={retry}>Try again</button></div>;
  if (!state.data) return <p>{fallback}</p>;
  return children;
}
export function DashboardView({ data, onQuestion, now=new Date() }) {
  const [question,setQuestion]=useState('');
  const day=localDay(now),at=localClock(now), {profile,safety,usage,medicines,exposure,doses,vaccines,reminders,refresh}=data;
  const basic=profileCompletion(profile.data),assessment=safetySummary(safety.data), readings=readingUsage(usage.data);
  const active=activeMedicines(medicines.data,day),review=medicinesNeedingReview(medicines.data,day);
  const doseDay=doses.data?.days?.[0], next=nextRecordedDose(doses.data,at),coverage=calculationCoverage(exposure.data);
  const upcoming=reminderPreview(doses.data,vaccines.data,reminders.data);
  const serious=assessment.warnings.filter(w=>w.urgent);
  const hour=now.getHours(),greeting=hour<12?'Good morning':hour<18?'Good afternoon':'Good evening';
  const safetyStatus=!assessment.valid?'Unavailable':!assessment.total?'Not assessed':assessment.warnings.length?'Review warnings':(assessment.incomplete||safety.data?.questions?.length)?'Incomplete assessment':'No warnings reported';
  const exposureStatus=!exposure.data?'Unavailable':!exposure.data.active_medicine_count?'No medicines included':
    exposure.data.status==='complete'&&!exposure.data.unassessed_medicines?.length?'Calculated':exposure.data.status==='partial'?'Partially calculated':'Unavailable';
  return <div className="ms-dashboard">
    <div className="ms-overview-header"><div className="ms-overview-copy"><span className="eyebrow">YOUR HEALTH OVERVIEW</span>
      <h1>{greeting}{basic.name?', '+basic.name:''}</h1><p>Track medicines, check safety and keep your health records in one place.</p>
      {profile.error&&<Link className="text-link" to="/profile">Profile unavailable — review your details</Link>}
    </div><time className="ms-date" dateTime={day}><CalendarDays size={20}/>{now.toLocaleDateString('en-GB',{weekday:'short',day:'numeric',month:'short',year:'numeric'})}</time>
      <svg className="ms-header-waves" viewBox="0 0 800 120" preserveAspectRatio="none" aria-hidden="true"><path d="M0 120C170 100 225-15 410 35S590 125 800 20V120Z"/><path d="M0 120C190-5 220 50 410 95S650 15 800 5V120Z"/></svg>
    </div>
    <div className="ms-review-banner" role={review?.length?'status':undefined}><FileWarning size={29}/><div>
      <strong>{medicines.loading?'Checking medicines for review…':medicines.error||review===null?'Medicine review unavailable':review.length?`${review.length} medicine${review.length===1?' needs':'s need'} review`:'Your medicine review'}</strong>
      <p>{medicines.error?'Your records could not be loaded. Try refreshing.':review?.length?'Confirm or update the recorded details before relying on the assessment.':'Keep medicine details and ingredients up to date.'}</p>
    </div><Link className="button" to="/medicines">{review?.length?'Review now':'View medicines'}<ArrowRight size={18}/></Link></div>
    <div className="ms-overview-grid">
      <section className="ms-overview-card ms-card-today" aria-labelledby="ms-today-title"><h2 id="ms-today-title">Today’s Medicines</h2>
        <Resource state={medicines} retry={refresh}>{active&&<div className="ms-today-body"><div className="ms-today-main"><p className="ms-card-value">{active.length} medicine{active.length===1?'':'s'}</p>
          <p>{doses.loading?'Checking next dose…':doses.error?'Dose schedule unavailable':next?`Next recorded dose: ${next.label}`:'No pending scheduled dose recorded'}</p>
          {next&&<p className="ms-card-note">{next.name}{next.times_chosen_by_user?' · time chosen by you':''}</p>}
          <div className="ms-card-actions"><Link className="button primary" to="/medicines?action=add"><Plus size={17}/>Add Medicine</Link></div>
        </div>{!doses.loading&&!doses.error&&doseDay&&<div className="ms-dose-badges" aria-label="Recorded dose status"><span className="taken"><Check size={18}/>Taken ({doseDay.taken})</span><span className="pending"><Clock3 size={18}/>Pending ({doseDay.pending})</span>{doseDay.missed>0&&<span className="missed"><AlertTriangle size={18}/>Missed ({doseDay.missed})</span>}</div>}</div>}</Resource>
        {(doses.data?.plan_items||[]).some(i=>i.schedule_status==='needs_confirmation')&&<p className="ms-card-note"><Link to="/today" className="text-link">Some schedules still need confirmation</Link></p>}
        {medicines.error&&<Link className="button secondary" to="/medicines?action=add">Add Medicine</Link>}
      </section>
      <section className="ms-overview-card ms-card-safety" aria-labelledby="ms-safety-title"><h2 id="ms-safety-title">Safety Check</h2>
        <Resource state={safety} retry={refresh}><p className="ms-card-value status">{safetyStatus}</p>
          {assessment.valid&&<p>{assessment.incomplete?`${assessment.incomplete} medicine${assessment.incomplete===1?' is':'s are'} incompletely checked.`:assessment.total?'Based on recorded ingredients and available checks.':'Confirm medicine records to run an assessment.'}</p>}
          {safety.data?.questions?.length>0&&<p className="ms-card-note">{safety.data.questions.length} follow-up detail{safety.data.questions.length===1?'':'s'} still need review.</p>}
          {!assessment.valid&&<p>The safety report could not be assessed.</p>}
          {serious.length>0&&<p className="ms-dashboard-warning"><strong>{serious.length} serious warning{serious.length===1?'':'s'} reported.</strong> Review the findings with your clinician or pharmacist.</p>}
          {assessment.warnings.length>0&&!serious.length&&<p>{assessment.warnings.length} reported finding{assessment.warnings.length===1?'':'s'} need review.</p>}
          <p className="ms-card-note">A result without warnings does not guarantee safety.</p>
        </Resource><div className="ms-card-actions"><Link className="button" to="/safety">Run Safety Check<ArrowRight size={17}/></Link></div>
      </section>
      <section className="ms-overview-card ms-card-exposure" aria-labelledby="ms-exposure-title"><h2 id="ms-exposure-title">Daily Exposure</h2>
        <Resource state={exposure} retry={refresh}><p className="ms-card-value status">{exposureStatus}</p><p>Scheduled amounts from saved instructions, not proof of consumption.</p>
          {coverage&&coverage.total>0&&<><div className="ms-exposure-track" role="progressbar" aria-label="Medicine calculation coverage, not dose safety" aria-valuemin={0} aria-valuemax={100} aria-valuenow={coverage.percent} aria-valuetext={`${coverage.calculated} of ${coverage.total} medicines calculable; this is not a safe-dose percentage`}><span style={{width:coverage.percent+'%'}}/></div><p className="ms-card-note">Calculation coverage: {coverage.calculated}/{coverage.total} medicines ({coverage.percent}%)</p></>}
          {exposure.data?.unassessed_medicines?.length>0&&<p className="ms-card-note">{exposure.data.unassessed_medicines.length} medicine{exposure.data.unassessed_medicines.length===1?' has':'s have'} unresolved ingredients.</p>}
          <p className="ms-card-note">Clinical dose-limit assessment unavailable.</p>
        </Resource><Link className="text-link" to="/safety">View scheduled totals<ArrowRight size={15}/></Link>
      </section>
      <section className="ms-overview-card ms-card-prescription" aria-labelledby="ms-prescription-title"><h2 id="ms-prescription-title">Prescription Review</h2><p className="ms-card-value">Upload a prescription</p><p>Read the written medicines, then review and confirm each one.</p>
        {!usage.loading&&!usage.error&&readings&&<p className="ms-card-note">{readings.remaining} photo readings available today</p>}
        {usage.error&&<p className="ms-card-note">Reading allowance unavailable. Check before upload.</p>}
        <div className="ms-card-actions"><Link className="button" to="/prescriptions?action=upload"><Upload size={18}/>Upload Prescription</Link></div>
      </section>
      <section className="ms-overview-card ms-card-reminders" aria-labelledby="ms-reminders-title"><div className="ms-reminders-heading"><h2 id="ms-reminders-title">Upcoming Reminders</h2><Link className="text-link" to="/today">View all<ArrowRight size={15}/></Link></div>
        {doses.loading||vaccines.loading||reminders.loading?<p role="status">Loading reminders…</p>:<>
          {(doses.error||vaccines.error||reminders.error)&&<p className="ms-overview-error">Some reminder information is unavailable. <button onClick={refresh}>Try again</button></p>}
          {upcoming.length?<ul className="ms-reminder-list">{upcoming.map(item=><li key={item.key}><Link to={item.to}>{item.kind==='vaccine'?<Syringe size={21}/>:<CalendarDays size={21}/>}<span><strong>{item.title}</strong><small>{item.detail}</small></span><ArrowRight size={17}/></Link></li>)}</ul>:!doses.error&&!vaccines.error&&!reminders.error?<p>No upcoming reminders in the saved records.</p>:null}
          {vaccines.data?.unavailable?.length>0&&<p className="ms-card-note"><Link className="text-link" to="/vaccines">Vaccine schedule needs review</Link></p>}
        </>}
      </section>
      <section className="ms-overview-card ms-card-chat" aria-labelledby="ms-chat-title"><h2 id="ms-chat-title">Ask Your Records<span className="ms-ai-pill">AI</span></h2><p>Ask about your saved medicines, prescriptions, vaccines or health records.</p>
        <form className="ms-chat-quick" onSubmit={event=>{event.preventDefault();const text=question.trim();if(text.length>=2&&text.length<=800)onQuestion(text)}}><FloatingField label="Ask a question…" multiline rows={1} value={question} onChange={event=>setQuestion(event.target.value)} required minLength={2} maxLength={800}/><button className="ms-chat-send" type="submit" disabled={question.trim().length<2} aria-label="Send question using saved records"><Send size={23}/></button></form>
        <p className="ms-card-note">Starts in saved-record mode. External AI is optional in Chat.</p>
      </section>
    </div>
    <div className="ms-overview-tools"><button className="text-link" onClick={refresh}><RefreshCw size={14}/>Refresh overview</button><Link className="text-link" to="/profile">{basic.complete?'View profile':'Complete your profile'}</Link><Link className="text-link" to="/summary">Health summary<ArrowRight size={15}/></Link></div>
  </div>;
}
export default function DashboardPage() {
  const data=useOverviewData(),navigate=useNavigate();
  return <DashboardView data={data} onQuestion={question=>navigate('/chat',{state:{initialQuestion:question,sendLocal:true}})}/>;
}
