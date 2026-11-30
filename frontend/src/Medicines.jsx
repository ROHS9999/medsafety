import React, { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api, request } from './api';
import './Medicines.css';
import { localDay } from './notifications.mjs';
import './PatientUX.css';

const blank = { name: '', strength: '', salt_name: '', dose: '', frequency: '', duration_days: '',
  start_date: '', end_date: '', instructions: '' };
const text = value => value || 'Not specified';
const STATUS = { active: 'Active', stopped: 'Stopped', completed: 'Completed', unconfirmed: 'Needs confirmation', not_started: 'Not started' };
const GROUPS = [['active', 'Currently taking'], ['not_started', 'Not started'], ['unconfirmed', 'Needs confirmation'], ['stopped', 'Stopped'], ['completed', 'Completed']];
const fields = [['name', 'Medicine name'], ['strength', 'Strength'], ['salt_name', 'Active ingredient (optional)'],
  ['dose', 'Dose'], ['frequency', 'Frequency'], ['duration_days', 'Duration (days)'],
  ['start_date', 'Start date'], ['end_date', 'End date']];

function Editor({ medicine, onSaved, onClose }) {
  const [form, setForm] = useState(() => Object.fromEntries(Object.keys(blank).map(key =>
    [key, medicine?.[key] ?? (key === 'duration_days' ? medicine?.suggested_duration_days ?? '' : '')])));
  const [confirmed, setConfirmed] = useState(Boolean(medicine?.confirmed));
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [match, setMatch] = useState(null), [lookupMessage, setLookupMessage] = useState('');
  const [looking, setLooking] = useState(false);
  const change = key => e => {
    setForm(previous => ({ ...previous, [key]: e.target.value }));
    // Changed details need another explicit review before confirmation.
    setConfirmed(false);
    if (key === 'name' || key === 'strength' || key === 'salt_name') { setMatch(null); setLookupMessage('') }
  };
  const lookup = async () => {
    const name = form.name.trim();
    if (!name) { setLookupMessage('Enter a medicine name first.'); return }
    setLooking(true); setMatch(null); setLookupMessage('');
    try {
      const result = await api.brand([name, form.strength].filter(Boolean).join(' '));
      setMatch(result.match || null);
      setLookupMessage(result.match ? '' : result.ambiguous_salts?.length ? 'Several products share this name (' + result.ambiguous_salts.join(' / ') + '). Check the medicine label.' : 'Ingredient not verified. No matching ingredient was found, so check the medicine label.');
    } catch (e) { setLookupMessage(e.message) } finally { setLooking(false) }
  };
  const save = async e => {
    e.preventDefault(); setBusy(true); setError('');
    const body = Object.fromEntries(Object.entries(form).map(([key, value]) =>
      [key, key === 'duration_days' ? (value === '' ? null : Number(value)) : String(value).trim() || null]));
    try {
      if (!body.name) throw new Error('Enter the medicine name.');
      if (body.duration_days !== null && (!Number.isInteger(body.duration_days) || body.duration_days < 1 || body.duration_days > 3650))
        throw new Error('Enter a whole number of days from 1 to 3650, or leave duration blank.');
      if (body.start_date && body.end_date && body.end_date < body.start_date) throw new Error('End date must be on or after start date.');
      if (medicine?.confirmed && !confirmed) throw new Error('Review the updated details and tick the confirmation box before saving changes to a confirmed medicine.');
      if (medicine) await request('/medicines/' + medicine.id + '?confirm=' + confirmed, { method: 'PUT', body });
      else await request('/medicines/manual', { method: 'POST', body: { ...body, confirmed } });
      onSaved();
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  };
  return <form className="manual-medicine-form" onSubmit={save}>
    <h3>{medicine ? 'Edit medicine details' : 'Add Medicine Manually'}</h3>
    <p>Copy details from the label or your clinician’s instructions. Leave unknown fields blank.</p>
    <fieldset disabled={busy || looking}><div className="manual-fields">{fields.map(([key, label]) => <label key={key}>{label}
      <input autoFocus={key === 'name'} required={key === 'name'} maxLength={key === 'name' ? 200 : key === 'salt_name' ? 500 : undefined}
        type={key.endsWith('_date') ? 'date' : key === 'duration_days' ? 'number' : 'text'}
        min={key === 'duration_days' ? 1 : undefined} max={key === 'duration_days' ? 3650 : undefined}
        step={key === 'duration_days' ? 1 : undefined} value={form[key]} onChange={change(key)} />
    </label>)}</div>
    <button type="button" className="button secondary" disabled={looking} onClick={lookup}>{looking ? 'Looking up…' : 'Look up ingredient'}</button>
    {lookupMessage && <p role="status">{lookupMessage}</p>}
    {match && <div className="manual-lookup"><p>{match.how === 'close' ? 'Approximate match — check the label' : match.verified ? 'Listed with an official-source reference' : 'Unverified brand list — check the label'} · {match.matched_as}</p>
      <strong>{match.salt}</strong> <button type="button" className="text-link" onClick={() => {
        setForm(previous => ({ ...previous, salt_name: match.salt })); setConfirmed(false);
      }}>Use ingredient after checking</button></div>}
    <label>Additional instructions<textarea maxLength={4000} rows={3} value={form.instructions} onChange={change('instructions')} /></label>
    {medicine?.written_text && <details><summary>Original extracted text</summary><p>{medicine.written_text}</p>
      {medicine.duration_text && <p>Original duration — {medicine.duration_text}</p>}</details>}
    <label className="manual-confirm"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />
      <span>I checked the medicine details against my label or clinician’s instructions.</span></label>
    <p className="manual-note">Confirmed medicines are eligible for the safety assessment. Missing or unresolved ingredients limit what can be checked.</p>
    {error && <p className="inline-error" role="alert">{error}</p>}
    <div className="manual-actions"><button className="button primary" disabled={busy}>{busy ? 'Saving…' : confirmed ? 'Save and confirm' : 'Save for review'}</button>
      <button type="button" className="button secondary" onClick={onClose}>Cancel</button></div>
    </fieldset>
  </form>;
}

export function medicineState(m) {
  const state = m.status || (m.confirmed ? 'active' : 'unconfirmed');
  return state === 'active' && m.start_date && m.start_date > localDay() ? 'not_started' : state;
}

export function MedicineCard({ medicine: m, reload, notify, safety }) {
  const [editing, setEditing] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const stop = async () => {
    if (!window.confirm('Stop ' + m.name + '? It stays in your history and reminders will stop. If you only stopped it by mistake, you can resume it.')) return;
    setBusy(true); setError('');
    try { await request('/medicines/' + m.id + '/stop', { method: 'POST', body: {} }); reload(); notify(m.name + ' stopped. It is kept in your history.') }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  };
  const resume = async () => {
    setBusy(true); setError('');
    try { await request('/medicines/' + m.id + '/resume', { method: 'POST', body: {} }); reload(); notify(m.name + ' is active again.') }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  };
  const remove = async () => {
    if (!window.confirm('Delete ' + m.name + ' from your medicine records?')) return;
    setBusy(true); setError('');
    try { await api.remove('medicines', m.id); reload(); notify('Medicine deleted.') }
    catch (e) { setError(e.message); setBusy(false) }
  };
  const now = new Date();
  const today = [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-');
  const status = medicineState(m);
  const statusText = status === 'stopped' && m.stopped_on ? 'Stopped on ' + m.stopped_on : STATUS[status] || status;
  const limits = safety?.not_checked?.filter(item => item.medicine_id === m.id) || [];
  const checked = safety?.checked?.some(item => item.medicine_id === m.id);
  return <article className="manual-card">
    <div className="patient-record-header"><h3>{m.name} <small className="manual-card-strength">{m.strength || ''}</small></h3>
      <span className="manual-card-status">{statusText}</span></div>
    <p><strong>{m.salt_name || 'Active ingredient not recorded'}</strong> · {m.dose || 'Dose not recorded'} · {m.frequency || 'Frequency not recorded'}</p>
    {!m.salt_name && <p className="patient-attention">Ingredient unknown · assessment is incomplete.</p>}
    {m.salt_name && <p className={!['verified', 'patient_confirmed'].includes(m.ingredient_status) ? 'patient-attention' : 'muted'}>{m.ingredient_label || 'Ingredient source not recorded'}</p>}
    {!m.confirmed && <p className="patient-attention">Needs confirmation before safety checks or reminders.</p>}
    {m.confirmed && limits.length > 0 && <p className="patient-attention">Not fully checked. <Link to="/safety">Review missing coverage</Link>.</p>}
    <div className="manual-actions"><button className="button secondary" onClick={() => setEditing(true)}>Edit medicine</button>
      {status === 'active' && <button className="button secondary" disabled={busy} onClick={stop}>{busy ? 'Working…' : 'Stop medicine'}</button>}
      {status === 'stopped' && <button className="button secondary" disabled={busy} onClick={resume}>Resume medicine</button>}
      <Link className="text-link" to="/safety">Safety check</Link>
    </div>
    <details className="patient-details"><summary>Dates, source and more actions</summary>
      <p>{m.manual_entry ? 'Manual entry' : 'Prescription linked'} · {statusText}</p>
      <dl className="manual-facts">{[['Start date', m.start_date], [status === 'stopped' ? 'Last day taken' : 'End date', m.end_date],
        ['Duration', m.duration_days ? m.duration_days + ' days' : m.duration_text], ['Additional instructions', m.instructions]].map(([key, value]) =>
        <React.Fragment key={key}><dt>{key}</dt><dd>{text(value)}</dd></React.Fragment>)}</dl>
      {(status === 'stopped' || status === 'completed') && <p>Kept in history. Reminders stop; safety checks may still consider washout.</p>}
      {limits.map((item, i) => <p key={i}>{item.reason}</p>)}
      {m.written_text && <details><summary>Original extracted text</summary><p>{m.written_text}</p></details>}
      {m.problems?.length > 0 && <details><summary>Extraction notes</summary>{m.problems.map((note, i) => <p key={i}>{note}</p>)}</details>}
      {!m.manual_entry && <p><Link className="text-link" to={'/prescriptions/' + m.prescription_id + '/check'}>Open prescription</Link></p>}
      <button className="text-link danger-link" disabled={busy} onClick={remove}>Delete medicine</button>
    </details>
    {error && <p role="alert">{error}</p>}
    {editing && <Editor medicine={m} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); reload(); notify('Medicine saved.') }} />}
  </article>;
}

export default function MedicinesPage({ notify = () => {} }) {
  const [records, setRecords] = useState([]), [loading, setLoading] = useState(true), [error, setError] = useState('');
  const [version, setVersion] = useState(0), [adding, setAdding] = useState(false);
  const [safety, setSafety] = useState(null);
  const [routeParams, setRouteParams] = useSearchParams();
  useEffect(() => { if (routeParams.get('action') === 'add') { setAdding(true); const next = new URLSearchParams(routeParams); next.delete('action'); setRouteParams(next, { replace: true }) } }, [routeParams, setRouteParams]);
  const reload = () => setVersion(value => value + 1);
  useEffect(() => {
    let active = true; setLoading(true); setError('');
    request('/medicines').then(data => { if (!Array.isArray(data)) throw new Error('Medicine records could not be read.'); if (active) setRecords(data) })
      .catch(e => active && setError(e.message)).finally(() => active && setLoading(false));
    return () => { active = false };
  }, [version]);
  useEffect(() => {
    let active = true; setSafety(null);
    api.safetyCheck().then(report => { if (active) setSafety(report) }).catch(() => {});
    return () => { active = false };
  }, [version]);
  return <div className="manual-medicines">
    <div className="page-intro"><div><div className="eyebrow">YOUR MEDICINE RECORDS</div><h2>My medicines</h2>
      <p>Your medicines, doses and current status.</p></div>
      <button className="button primary" onClick={() => setAdding(true)}>Add Medicine Manually</button></div>
    {adding && <section className="card"><Editor onClose={() => setAdding(false)} onSaved={() => {
      setAdding(false); reload(); notify('Manual medicine saved.');
    }} /></section>}
    {loading && <p role="status">Loading medicines…</p>}
    {error && <div role="alert"><p>{error}</p><button className="button secondary" onClick={reload}>Try again</button></div>}
    {!loading && !error && !records.length && <section className="card"><p>No medicines recorded yet.</p><Link to="/prescriptions">Add a prescription</Link></section>}
    {!error && GROUPS.map(([key, title]) => {
      const group = records.filter(m => medicineState(m) === key);
      return group.length ? <section key={key}><h3>{title} ({group.length})</h3>
        {group.map(m => <MedicineCard key={m.id} medicine={m} reload={reload} notify={notify} safety={safety} />)}</section> : null;
    })}
  </div>;
}
