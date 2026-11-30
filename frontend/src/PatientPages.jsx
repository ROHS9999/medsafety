import { LookupPrivacy } from './SmartMedicineReview';
import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { api, request } from './api';
import { useAuth } from './auth';
import { ConsentAccepted, ConsentText } from './UICleanup';
import { emergencyEmpty, emergencyValue } from './uiPresentation.mjs';
import { localDay } from './notifications.mjs';
import { VaccineCard } from './TodayParts';
import ChatPrivacy from './ChatPrivacy';
import { dayText, Disclosure, Intro, LoadState, useRecords } from './PatientShared';

const text = value => value === 'None.' ? 'None recorded.' : String(value ?? 'Not recorded');

export function TimelineView({ items }) {
  return items.length ? <ol className="patient-list timeline-list">{items.map((item, index) => <li key={index}>
    <div className="patient-record-header"><strong>{item.title}</strong><time dateTime={item.date}>{dayText(item.date)}</time></div>
    {item.detail && <Disclosure title="Record details"><p>{item.detail}</p></Disclosure>}
  </li>)}</ol> : <p>No history is recorded yet.</p>;
}

export function TimelinePage() {
  const [filters, setFilters] = useState({ kind: '', from_date: '', to_date: '' });
  const params = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));
  const state = useRecords('/timeline?' + params);
  return <div className="patient-page"><Intro title="Your timeline" description="Prescriptions, results and health changes in date order." />
    <section className="card patient-card"><Disclosure title="Filter history">
      <div className="field-grid"><label>Record type<select value={filters.kind} onChange={event => setFilters({ ...filters, kind: event.target.value })}>
        <option value="">All records</option>{[['prescription', 'Prescriptions'], ['lab', 'Test results'], ['condition_started', 'Illness started'], ['condition_resolved', 'Illness resolved']].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>{[['from_date', 'From'], ['to_date', 'To']].map(([key, label]) => <label key={key}>{label}<input type="date" value={filters[key]} onChange={event => setFilters({ ...filters, [key]: event.target.value })} /></label>)}</div>
    </Disclosure><LoadState state={state}>{Array.isArray(state.data) && <TimelineView items={state.data} />}</LoadState></section>
  </div>;
}

export function SummaryView({ report }) {
  const primary = ['Person', 'Allergies', 'Ongoing illnesses', 'Medicines now'];
  const render = section => <ul className="plain-list">{section.lines.map((line, index) => <li key={index}>{text(line)}</li>)}</ul>;
  return <><p className="patient-date">Updated {dayText(report.generated_on)}</p>{report.sections.map((section, index) => primary.includes(section.title) ?
    <section key={index}><h3>{section.title === 'Person' ? 'Profile' : section.title}</h3>{render(section)}</section> :
    <Disclosure key={index} title={section.title}>{render(section)}</Disclosure>)}</>;
}

export function SummaryPage() {
  const state = useRecords('/summary');
  return <div className="patient-page"><Intro title="Health summary" description="Your recorded health information in one place."
    action={<button className="button primary no-print" onClick={() => window.print()}>Print summary</button>} />
    <section className="card patient-card summary-paper"><LoadState state={state}>{state.data && <SummaryView report={state.data} />}</LoadState>
      <p className="micro-copy">This is support, not a replacement for your doctor or pharmacist.</p></section>
  </div>;
}

export function EmergencyView({ card }) {
  return <><h2>{card.name || 'Name not recorded'}</h2><p className="patient-date">Updated {dayText(card.made_on)}</p>
    <div className="emergency-grid">{[['Age', card.age], ['Sex', card.sex], ['Blood group', card.blood_group], ['Pregnancy', card.pregnant], ['Kidney notes', card.kidney_note]].map(([label, value]) =>
      <div key={label}><small>{label}</small><strong>{emergencyValue(label, value)}</strong></div>)}</div>
    {['allergies', 'conditions', 'medicines', 'contacts'].map(key => <section key={key}><h3>{({ allergies: 'Recorded allergies', conditions: 'Ongoing conditions', medicines: 'Current medicines', contacts: 'Emergency contacts' })[key]}</h3>
      {card[key]?.length ? <ul className="plain-list">{card[key].map((record, index) => <li key={index}>{typeof record === 'string' ? record : <><strong>{record.name}</strong>{record.relation ? ` · ${record.relation}` : ''} · {record.phone}</>}</li>)}</ul> : <p>{emergencyEmpty(key)}</p>}</section>)}
    <Disclosure title="Doctors">{card.doctors.length ? card.doctors.map((doctor, index) => <p key={index}>{doctor}</p>) : <p>No doctors recorded.</p>}</Disclosure>
    {card.missing.length > 0 && <div className="patient-attention"><strong>Missing information</strong><ul>{card.missing.map(item => <li key={item}>{item}</li>)}</ul></div>}
    <p className="micro-copy">{card.disclaimer}</p>
  </>;
}

export function EmergencyPage({ notify = () => {} }) {
  const card = useRecords('/emergency-card'), contacts = useRecords('/emergency-contacts');
  const [adding, setAdding] = useState(false), [form, setForm] = useState({}), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const save = async event => {
    event.preventDefault(); setBusy(true); setError('');
    try { await request('/emergency-contacts', { method: 'POST', body: form }); setAdding(false); setForm({}); card.reload(); contacts.reload(); notify('Contact saved.') }
    catch (err) { setError(err.message) } finally { setBusy(false) }
  };
  const remove = async contact => {
    if (!window.confirm('Remove this emergency contact?')) return;
    try { await api.remove('emergency-contacts', contact.id); card.reload(); contacts.reload(); notify('Contact removed.') } catch (err) { notify(err.message, 'error') }
  };
  return <div className="patient-page"><Intro title="Emergency card" description="Keep key details available for your care team."
    action={<button className="button primary no-print" onClick={() => window.print()}>Print or save</button>} />
    <section className="card patient-card emergency-paper"><LoadState state={card}>{card.data && <EmergencyView card={card.data} />}</LoadState></section>
    <section className="card patient-card no-print"><div className="patient-record-header"><h3>Manage emergency contacts</h3>
      <button className="button secondary" onClick={() => setAdding(value => !value)}>{adding ? 'Cancel' : 'Add contact'}</button></div>
      <LoadState state={contacts}>{Array.isArray(contacts.data) && contacts.data.map(contact => <div className="patient-record-header" key={contact.id}><p>{contact.name} · {contact.phone}</p><button className="text-link danger-link" onClick={() => remove(contact)}>Remove {contact.name}</button></div>)}</LoadState>
      {adding && <form onSubmit={save}>{[['name', 'Name', true], ['relation', 'Relationship', false], ['phone', 'Phone', true]].map(([key, label, required]) =>
        <label key={key}>{label}<input required={required} type={key === 'phone' ? 'tel' : 'text'} value={form[key] || ''} onChange={event => setForm({ ...form, [key]: event.target.value })} /></label>)}
        {error && <p role="alert">{error}</p>}<button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save contact'}</button></form>}
    </section>
  </div>;
}

export function PrivacyPage({ notify = () => {} }) {
  const consent = useRecords('/consent'), auth = useAuth();
  const [deleting, setDeleting] = useState(false), [password, setPassword] = useState(''), [word, setWord] = useState('');
  const [busy, setBusy] = useState(false), [error, setError] = useState(''), [chatVersion, refreshChat] = useState(0);
  const withdraw = async () => {
    if (!window.confirm('Withdraw all AI permission, including Groq chat? Saved-record features will still work.')) return;
    try { await api.withdrawConsent(); consent.reload(); refreshChat(value => value + 1); notify('All AI permission withdrawn.') } catch (err) { notify(err.message, 'error') }
  };
  const remove = async () => {
    if (word !== 'DELETE' || !password || busy) return;
    setBusy(true); setError('');
    try { await api.deleteAccount({ password }); auth.logout(); window.location.assign('/goodbye') } catch (err) { setError(err.message); setBusy(false) }
  };
  return <div className="patient-page"><Intro title="Privacy & data" description="Choose what leaves your device and manage your account." />
    <section className="card patient-card"><h3>Google AI permission</h3><p>Prescription photos and selected warning facts can be sent to Google Gemini. Photos may include personal details; Google's free-plan terms may allow their use to improve its products.</p>
      <LoadState state={consent}>{consent.data && <>
        <p><ConsentAccepted accepted={consent.data.accepted} timestamp={consent.data.accepted_at} /></p>
        <Disclosure title="Full permission explanation"><ConsentText text={consent.data.text} /></Disclosure>
        {consent.data.accepted ? <button className="button secondary" onClick={withdraw}>Withdraw all AI permission</button> : <Link className="button secondary" to="/consent">Review and allow Google AI</Link>}
      </>}</LoadState></section>
    <ChatPrivacy refreshKey={chatVersion} /><LookupPrivacy refreshKey={chatVersion} />
    <section className="card patient-card"><h3>Your account</h3><p>Deleting your account permanently removes its health records and uploaded files.</p>
      {!deleting ? <button className="button secondary" onClick={() => setDeleting(true)}>Delete my account</button> : <div className="patient-attention">
        <p><strong>This cannot be undone.</strong> Enter your password and type DELETE.</p>
        <label>Password<input type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} /></label>
        <label>Type DELETE<input value={word} onChange={event => setWord(event.target.value)} /></label>
        {error && <p role="alert">{error}</p>}<div className="patient-actions"><button className="button primary" disabled={busy || word !== 'DELETE' || !password} onClick={remove}>{busy ? 'Deleting…' : 'Permanently delete account'}</button>
          <button className="button secondary" disabled={busy} onClick={() => { setDeleting(false); setPassword(''); setWord(''); setError('') }}>Cancel</button></div>
      </div>}
    </section>
  </div>;
}

export function VaccinesPage({ notify = () => {} }) {
  const records = useRecords('/vaccinations'), reminders = useRecords('/vaccines/reminders'), schedule = useRecords('/vaccines/schedule');
  const [adding, setAdding] = useState(false), [form, setForm] = useState({}), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const custom = form.vaccine_code === 'custom';
  const save = async event => {
    event.preventDefault(); setBusy(true); setError('');
    const body = { vaccine_code: form.vaccine_code, given_on: form.given_on, note: form.note || null };
    if (custom) { body.custom_name = form.custom_name?.trim(); body.custom_dose = form.custom_dose?.trim() || null }
    try { await request('/vaccinations', { method: 'POST', body }); setAdding(false); setForm({}); records.reload(); reminders.reload(); notify('Vaccine dose recorded.') }
    catch (err) { setError(err.message) } finally { setBusy(false) }
  };
  const remove = async record => {
    if (!window.confirm(`Remove ${record.vaccine} from your records?`)) return;
    try { await api.remove('vaccinations', record.id); records.reload(); reminders.reload(); notify('Vaccine record removed.') } catch (err) { notify(err.message, 'error') }
  };
  return <div className="patient-page"><Intro title="Vaccines" description="Your recorded doses and available reminders."
    action={<button className="button primary" onClick={() => { setAdding(value => !value); setError('') }}>{adding ? 'Cancel' : 'Record a dose'}</button>} />
    <p className="patient-attention">The schedule source needs clinical verification. Adult and infant schedules are limited; missing records do not prove a dose is due.</p>
    {adding && <section className="card patient-card"><h3>Record a vaccine dose</h3><form onSubmit={save}>
      <label>Vaccine<select required value={form.vaccine_code || ''} onChange={event => setForm({ given_on: form.given_on, note: form.note, vaccine_code: event.target.value })}>
        <option value="">Choose a recorded vaccine</option>{(schedule.data || []).map(item => <option key={item.code} value={item.code}>{item.vaccine} · {item.dose}</option>)}<option value="custom">Other / custom vaccine</option>
      </select></label>{schedule.error && <p role="alert">{schedule.error} You can still record a custom vaccine.</p>}
      {custom && <><label>Vaccine name<input required maxLength={80} value={form.custom_name || ''} onChange={event => setForm({ ...form, custom_name: event.target.value })} /></label>
        <label>Dose label (optional)<input maxLength={80} placeholder="Copy the dose label from your record" value={form.custom_dose || ''} onChange={event => setForm({ ...form, custom_dose: event.target.value })} /></label></>}
      <label>Date given<input required type="date" max={localDay()} value={form.given_on || ''} onChange={event => setForm({ ...form, given_on: event.target.value })} /></label>
      <Disclosure title="Optional note"><label>Note<input maxLength={200} value={form.note || ''} onChange={event => setForm({ ...form, note: event.target.value })} /></label></Disclosure>
      {error && <p role="alert">{error}</p>}<button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save vaccine record'}</button>
    </form></section>}
    <section className="card patient-card"><h3>Recorded vaccines</h3><LoadState state={records}>{Array.isArray(records.data) && (records.data.length ?
      <ul className="patient-list">{records.data.map(record => <li key={record.id}><div className="patient-record-header"><strong>{record.vaccine}{record.dose ? ` · ${record.dose}` : ''}</strong><time dateTime={record.given_on}>{dayText(record.given_on)}</time></div>
        {record.is_custom && <p className="muted">Custom record · no due date inferred</p>}<Disclosure title="Record details">{record.note && <p>{record.note}</p>}<button className="text-link danger-link" onClick={() => remove(record)}>Remove record</button></Disclosure>
      </li>)}</ul> : <p>No vaccine doses recorded.</p>)}</LoadState></section>
    <VaccineCard state={reminders} embedded />
    <Disclosure title="Full source schedule (reference only)"><LoadState state={schedule}>{Array.isArray(schedule.data) && <ul>{schedule.data.map(item => <li key={item.code}>{item.vaccine} · {item.dose} · {item.when_text}</li>)}</ul>}</LoadState></Disclosure>
  </div>;
}
