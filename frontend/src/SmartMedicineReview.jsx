import React, { useEffect, useState } from 'react';
import { api, request } from './api';
import { Disclosure } from './PatientShared';
import './SmartMedicine.css';

export function ProductEvidence({ evidence }) {
  if (!evidence) return null;
  const url = evidence.source_url;
  const safe = typeof url === 'string' && /^https?:\/\//.test(url);
  return <Disclosure title="Product evidence and source">
    <p>{evidence.product_name || 'Product not identified'} · {evidence.verification?.replaceAll('_', ' ')}</p>
    {evidence.formulation && <p>Formulation: {evidence.formulation}</p>}
    <ul>{(evidence.ingredients || []).map((i, n) => <li key={n}>{i.name}{i.strength ? ` · ${i.strength}` : ' · strength not established'}</li>)}</ul>
    {safe && <a href={url} target="_blank" rel="noreferrer">Open product source</a>}
    {evidence.record_id && <p>Authoritative record: {evidence.record_id}</p>}
    {evidence.retrieved_at && <p>Retrieved: {evidence.retrieved_at}</p>}
    {evidence.lookup_note && <p>{evidence.lookup_note}</p>}
  </Disclosure>;
}

export function LookupConsentView({ state, busy, onAccept, onWithdraw }) {
  if (!state) return null;
  return <Disclosure title="Product-name lookup consent">
    <p>{state.text}</p>
    <button type="button" className="button secondary" disabled={busy} onClick={state.accepted ? onWithdraw : onAccept}>{state.accepted ? 'Withdraw product lookup consent' : 'Allow product-name lookup'}</button>
  </Disclosure>;
}

export function LookupPrivacy({ refreshKey = 0 }) {
  const [state, setState] = useState(null), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  useEffect(() => { let live = true; request('/medicine-lookup/consent').then(s => live && setState(s)).catch(e => live && setError(e.message)); return () => { live = false } }, [refreshKey]);
  const change = async accept => { setBusy(true); setError(''); try {
    await request('/medicine-lookup/consent', { method: accept ? 'POST' : 'DELETE', ...(accept ? { body: { version: state.version, accept: true } } : {}) });
    setState(await request('/medicine-lookup/consent'));
  } catch (e) { setError(e.message) } finally { setBusy(false) } };
  return <section className="card"><h3>Medicine product lookup</h3><p>Optional official manufacturer and NLM lookup. Local lookup works without sharing.</p>
    <LookupConsentView state={state} busy={busy} onAccept={() => change(true)} onWithdraw={() => change(false)} />{error && <p role="alert">{error}</p>}</section>;
}

export function SmartMedicineCard({ m, onEdit, onConfirm, onOriginal, onLookup, busy = false }) {
  const meta = m.autofill || {}, fields = meta.review_fields || [];
  return <article className="smart-medicine" aria-label={`Review ${m.name}`}>
    <header><h3>{m.name}</h3><span className="badge">{m.confirmed ? 'Confirmed' : m.unclear ? 'Needs review' : 'Awaiting confirmation'}</span></header>
    <dl className="smart-facts">
      <div><dt>Active ingredient</dt><dd>{m.salt_name || 'Needs verification'}</dd></div>
      <div><dt>Strength</dt><dd>{m.strength || 'Not established'}</dd></div>
      <div><dt>Dose</dt><dd>{m.dose || 'Needs review'}</dd></div>
      <div><dt>Frequency</dt><dd>{m.frequency || 'Needs review'}</dd></div>
      <div><dt>Duration</dt><dd>{m.duration_days ? `${m.duration_days} days` : m.duration_text || 'Not written'}</dd></div>
      {(meta.dosage_form || meta.route) && <div><dt>Form / route</dt><dd>{[meta.dosage_form, meta.route].filter(Boolean).join(' · ')}</dd></div>}
    </dl>
    <p className="small">{m.ingredient_label || 'Ingredient not verified'}. Dose, frequency and treatment dates come from your prescription or your review.</p>
    {m.unclear && <p role="status" className="patient-attention">Review {fields.length ? fields.map(f => f.replaceAll('_',' ')).join(', ') : 'the unclear prescription details'} before confirming.</p>}
    {m.instructions && <p>Instructions: {m.instructions}</p>}
    <div className="smart-actions">
      {!m.confirmed && <button className="button primary" type="button" disabled={busy || m.unclear} onClick={onConfirm}>Confirm medicine</button>}
      <button className="button secondary" type="button" disabled={busy} onClick={onEdit}>{m.unclear ? 'Review uncertain fields' : 'Edit details'}</button>
      <button className="button secondary" type="button" disabled={busy} onClick={onOriginal}>View original prescription</button>
      {!m.confirmed && <button className="text-link" type="button" disabled={busy} onClick={onLookup}>Find product details</button>}
    </div>
    <Disclosure title="Original text, dates and field sources">
      <p>{m.written_text || 'No extracted text'}</p>
      <p>Start: {m.start_date || 'Not recorded'} · End: {m.end_date || 'Not recorded'}</p>
      {(m.problems || []).map(p => <p key={p}>{p}</p>)}
      <dl>{Object.entries(meta.field_sources || {}).map(([key, source]) => <div key={key}><dt>{key.replaceAll('_',' ')}</dt><dd>{source}</dd></div>)}</dl>
    </Disclosure>
    <ProductEvidence evidence={meta.product_evidence} />
  </article>;
}

export default function SmartMedicineReview({ m, refresh, notify = () => {} }) {
  const [editing, setEditing] = useState(false), [form, setForm] = useState({}), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const [lookup, setLookup] = useState(false), [consent, setConsent] = useState(null), [evidence, setEvidence] = useState(null), [original, setOriginal] = useState('');
  useEffect(() => () => { if (original) URL.revokeObjectURL(original) }, [original]);
  const edit = () => { setError(''); setForm({ dosage_form: m.autofill?.dosage_form || '', route: m.autofill?.route || '', ...Object.fromEntries(['name','salt_name','strength','dose','frequency','duration_days','start_date','end_date','instructions'].map(k => [k, m[k] ?? ''])) }); setEditing(true) };
  const act = async fn => { setBusy(true); setError(''); try { await fn() } catch (e) { setError(e.message) } finally { setBusy(false) } };
  const save = e => { e.preventDefault(); act(async () => {
    const body = Object.fromEntries(Object.entries(form).map(([k,v]) => [k, v === '' ? null : k === 'duration_days' ? Number(v) : v]));
    if (body.salt_name === m.salt_name) delete body.salt_name;
    await request(`/medicines/${m.id}/smart-review`, { method: 'PUT', body }); setEditing(false); refresh(); notify('Details saved. Review before confirming.');
  }) };
  const find = external => act(async () => {
    setEvidence(await request(`/medicines/${m.id}/autofill`, { method: 'POST', body: { product_name: m.name, external } })); refresh();
  });
  const openLookup = () => act(async () => { setLookup(!lookup); setConsent(await request('/medicine-lookup/consent')); });
  const accept = () => act(async () => { setConsent(await request('/medicine-lookup/consent', { method: 'POST', body: { version: consent.version, accept: true } })); });
  return <div>
    <SmartMedicineCard m={m} busy={busy} onEdit={edit} onConfirm={() => act(async () => { await api.confirmMedicine(m.id); refresh(); notify('Medicine confirmed.'); })}
      onLookup={openLookup} onOriginal={() => act(async () => { if (!original) setOriginal(await api.prescriptionFile(m.prescription_id)); else setOriginal(''); })} />
    {original && <div className="card"><a href={original} target="_blank" rel="noreferrer">Open original file</a><button type="button" className="text-link" onClick={() => setOriginal('')}>Close original</button><iframe title="Original prescription" src={original} className="smart-original" /></div>}
    {lookup && <div className="card"><p>Only exact, supported product facts can fill missing fields. Product lookup cannot supply your dose, frequency or treatment dates.</p>
      <button type="button" className="button secondary" disabled={busy} onClick={() => find(false)}>Check local data</button>
      <LookupConsentView state={consent} busy={busy} onAccept={accept} onWithdraw={() => act(async () => { await request('/medicine-lookup/consent', { method: 'DELETE' }); setConsent(await request('/medicine-lookup/consent')); })} />
      {consent?.accepted && <button type="button" className="button secondary" disabled={busy} onClick={() => find(true)}>Search official product sources</button>}
      {evidence && <p role="status">{evidence.lookup_note || (evidence.status === 'exact' ? 'Product evidence added. Review before confirming.' : 'No unique verified product. Check your pack or ask a pharmacist.')}</p>}
      {evidence?.candidate && <ProductEvidence evidence={evidence.candidate} />}
    </div>}
    {editing && <form className="card form-stack" onSubmit={save}><h4>Review against the prescription or pack</h4><div className="field-grid">
      {Object.entries({ name: 'Medicine name', salt_name: 'Active ingredient(s)', strength: 'Strength', dose: 'Dose', frequency: 'Frequency', dosage_form: 'Dosage form', route: 'Route', duration_days: 'Duration (days)', start_date: 'Confirmed start date', end_date: 'Written end date', instructions: 'Administration instructions' }).map(([key,label]) => <label key={key}>{label}<input required={key === 'name'} type={key.includes('date') ? 'date' : key === 'duration_days' ? 'number' : 'text'} min={key === 'duration_days' ? 1 : undefined} max={key === 'duration_days' ? 3650 : undefined} value={form[key] || ''} onChange={e => setForm({ ...form, [key]: e.target.value })} /></label>)}
      </div><p className="small">Leave unwritten dates and duration blank. Saving means you have checked the uncertain fields; confirmation is a separate action.</p>
      <div className="smart-actions"><button className="button primary" disabled={busy}>Save reviewed details</button><button type="button" className="button secondary" onClick={() => setEditing(false)}>Cancel</button></div></form>}
    {error && <p role="alert">{error}</p>}
  </div>;
}
