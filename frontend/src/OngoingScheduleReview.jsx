import React, { useState } from 'react';
import { request } from './api';
import { localDay } from './notifications.mjs';

export function OngoingScheduleReview({ item, reload }) {
  const [checked, setChecked] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const save = async e => { e.preventDefault(); setBusy(true); setError(''); try {
    await request(`/medicines/${item.medicine_id}/schedule-acknowledgement`, { method: 'POST', body: { ongoing: checked, clinician_schedule_confirmed: checked, on_date: localDay() } }); reload();
  } catch (e) { setError(e.message) } finally { setBusy(false) } };
  return <form className="times-form" onSubmit={save} aria-label={`Review ongoing schedule for ${item.name}`}>
    <label className="check-line"><input type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} />I am still taking this medicine, and the saved dose, start date and schedule match my clinician's instructions.</label>
    <p className="small">Enable reminders for seven days, then review again. This review period is not a prescribed treatment duration.</p>
    <button className="button primary" disabled={!checked || busy}>{busy ? 'Saving…' : 'Confirm ongoing schedule'}</button>
    {error && <p role="alert">{error}</p>}
  </form>;
}

export function OngoingStatus({ items }) {
  const ongoing = items.filter(item => item.acknowledgement_review_on);
  if (!ongoing.length) return null;
  return <section className="card" aria-label="Ongoing schedule review"><h3>Ongoing treatment review</h3>
    <p>End date not recorded — please confirm treatment duration with your prescriber.</p>
    <ul>{ongoing.map(item => <li key={item.medicine_id}><strong>{item.name}</strong> · Review your acknowledgement on {item.acknowledgement_review_on}.</li>)}</ul>
    <p className="small">Reminders pause when this acknowledgement expires or the schedule changes. No treatment end date has been added.</p>
  </section>;
}
