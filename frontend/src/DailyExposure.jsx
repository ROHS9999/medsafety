import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { request } from './api';
import { localDay } from './notifications.mjs';
import './DailyExposure.css';

const labels = { complete: 'Complete calculation', partial: 'Partial calculation', cannot_calculate: 'Cannot calculate' };
const amount = value => value == null ? 'Not calculated' : `${value} mg/day`;

export function ExposureReport({ report }) {
  const unknown = report.unassessed_medicines || [];
  return <>
    <p>{report.label}</p>
    <p className="exposure-status"><strong>{labels[report.status] || 'Calculation unavailable'}</strong> · {report.assessment_date}</p>
    <p>These are scheduled amounts, not the amount you have taken. Duplicate ingredients alone do not mean overdose.</p>
    {unknown.length > 0 && <div className="exposure-incomplete" role="note">
      <h4>{unknown.length} medicine{unknown.length === 1 ? '' : 's'} outside the calculation</h4>
      <p>Coverage is incomplete. These medicines are outside the calculation and may add to any ingredient below.</p>
      <details><summary>Medicines with unknown ingredients — names and reasons</summary><ul>{unknown.map(m => <li key={m.medicine_id}><strong>{m.medicine_name}</strong>: {m.reason}</li>)}</ul></details>
    </div>}
    {report.ingredients.length === 0 && <p>No ingredient exposure could be calculated from active confirmed medicines.</p>}
    {report.ingredients.map(item => <article className="exposure-ingredient" key={item.ingredient}>
      <div className="exposure-heading"><h4>{item.ingredient}</h4><span>{labels[item.status] || 'Calculation unavailable'}</span></div>
      {item.duplicate_ingredient && <p>Duplicate ingredient detected across these medicine records. This is separate from a dose-limit assessment.</p>}
      <p className="exposure-total"><strong>{item.status === 'complete' ? 'Calculated combined total' : 'Calculated subtotal (incomplete)'}</strong>: {amount(item.status === 'complete' ? item.total_mg_per_day : item.subtotal_mg_per_day)}</p>
      {item.status !== 'complete' && <p>Do not treat this subtotal as the full daily amount.</p>}
      <ul className="exposure-contributions">{item.medicines.map(m => <li key={m.medicine_id}>
        <strong>{m.medicine_name}</strong> — {amount(m.scheduled_daily_mg)}
        <details><summary>Recorded details and calculation</summary>
          <p>{m.ingredient_label}</p><dl className="safety-facts">
            <dt>Ingredient as recorded</dt><dd>{m.ingredient_as_recorded}</dd>
            <dt>Medicine record</dt><dd>#{m.medicine_id}{m.manual_entry ? ' · Manual entry' : ''}</dd>
            <dt>Prescription record</dt><dd>{m.prescription_id ?? 'Not recorded'}</dd>
            <dt>Ingredient source</dt><dd>{m.ingredient_source || 'Not recorded'}</dd>
            <dt>Strength as recorded</dt><dd>{m.recorded_strength || 'Not recorded'}</dd>
            <dt>Dose as recorded</dt><dd>{m.recorded_dose || 'Not recorded'}</dd>
            <dt>Frequency as recorded</dt><dd>{m.recorded_frequency || 'Not recorded'}</dd>
            <dt>Parsed strength</dt><dd>{m.strength_amount == null ? 'Not calculated' : `${m.strength_amount} ${m.strength_unit} per ${m.strength_per_quantity} ${m.strength_per_unit}`}</dd>
            <dt>Parsed dose</dt><dd>{m.dose_quantity == null ? 'Not calculated' : `${m.dose_quantity} ${m.dose_unit}`}</dd>
            <dt>Administrations per day</dt><dd>{m.administrations_per_day ?? 'Not calculated'}</dd>
            {m.quantity_pattern?.length > 0 && <><dt>Dosage-unit quantities by slot</dt><dd>{m.quantity_pattern.join(' – ')} (absolute quantities, not dose multipliers)</dd></>}
          </dl>
          {m.limitations?.map(note => <p key={note}>{note}</p>)}
        </details>
        {m.missing_information?.length > 0 && <ul>{m.missing_information.map(note => <li key={note}>{note}</li>)}</ul>}
      </li>)}</ul>
      <details><summary>Calculation limitations</summary>{item.limitations.map(note => <p key={note}>{note}</p>)}</details>
    </article>)}
    <p className="exposure-incomplete">{report.threshold.message}</p>
    <details><summary>About this calculation</summary>{report.limitations.map(note => <p key={note}>{note}</p>)}</details>
    <Link to="/medicines" className="text-link">Review recorded medicine details</Link>
  </>;
}

export default function DailyExposure({ refreshKey = 0 }) {
  const [version, refresh] = useState(0);
  const [state, setState] = useState({ loading: true, data: null, error: '' });
  useEffect(() => {
    const controller = new AbortController();
    setState({ loading: true, data: null, error: '' });
    request('/safety/daily-exposure?on_date=' + localDay(), { signal: controller.signal }).then(data => {
      if (!data || !Array.isArray(data.ingredients) || !Array.isArray(data.unassessed_medicines) || !data.threshold)
        throw new Error('The daily exposure report could not be read.');
      if (!controller.signal.aborted) setState({ loading: false, data, error: '' });
    }).catch(error => { if (!controller.signal.aborted) setState({ loading: false, data: null, error: error.message }) });
    return () => controller.abort();
  }, [refreshKey, version]);
  useEffect(() => {
    const reload = () => refresh(n => n + 1);
    const visible = () => { if (document.visibilityState === 'visible') reload() };
    window.addEventListener('focus', reload);
    document.addEventListener('visibilitychange', visible);
    const now = new Date(), midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    const timer = setTimeout(reload, midnight.getTime() - now.getTime() + 100);
    return () => { window.removeEventListener('focus', reload); document.removeEventListener('visibilitychange', visible); clearTimeout(timer) };
  }, [version]);
  return <section className="card daily-exposure" aria-labelledby="daily-exposure-title">
    <div className="exposure-heading"><h3 id="daily-exposure-title">Daily Medicine Exposure</h3>
      <button className="button secondary" disabled={state.loading} onClick={() => refresh(n => n + 1)}>Refresh exposure</button></div>
    {state.loading && <p role="status">Calculating recorded daily exposure…</p>}
    {state.error && <div role="alert"><p>{state.error}</p><button className="button secondary" onClick={() => refresh(n => n + 1)}>Try again</button></div>}
    {state.data && <ExposureReport report={state.data} />}
  </section>;
}
