import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import { request } from './api';
import * as notify from './notifications.mjs';
import { OngoingScheduleReview } from './OngoingScheduleReview';

export const STATUS_TEXT = { taken: 'Taken', pending: 'Pending', missed: 'Missed' };

export function safeStorage() {
  try { return window.localStorage } catch { return { getItem: () => null, setItem: () => { throw new Error('no storage') } } }
}

const takenAt = value => {
  if (!value) return '';
  const when = new Date(value.endsWith('Z') ? value : value + 'Z');          // the server stores UTC
  return Number.isNaN(when.getTime()) ? '' : notify.localClock(when);
};

export function Report({ state, children }) {
  if (state.loading) return <p role="status" className="schedule-limit">Loading…</p>;
  if (state.error) return <div role="alert"><p>{state.error}</p><button className="button secondary" onClick={state.reload}>Try again</button></div>;
  return children;
}

export function DoseRow({ dose, busy, onTake, onUndo }) {
  const taken = dose.status === 'taken';
  return <li className={`dose-row ${dose.status}`}>
    <div className="dose-time">
      <strong>{dose.label}</strong>
      <small>{dose.time ? (dose.times_chosen_by_user ? 'chosen by you' : 'saved time') : 'no clock time'}</small>
    </div>
    <div className="dose-main">
      <strong>{dose.name}</strong>
      <span>{dose.dose ? `Dose as saved: ${dose.dose}` : 'Dose not saved'}</span>
      {taken && takenAt(dose.taken_at) && <small>Marked as taken at {takenAt(dose.taken_at)}</small>}
      {dose.medicine_state !== 'active' && <small>This medicine is now {dose.medicine_state}. Past doses are kept in your history.</small>}
    </div>
    <span className={`dose-status ${dose.status}`}>{STATUS_TEXT[dose.status]}</span>
    {taken
      ? <button className="button secondary dose-action" disabled={busy} onClick={() => onUndo(dose)} aria-label={`Undo: ${dose.name}, ${dose.label}`}>Undo</button>
      : <button className="button primary dose-action" disabled={busy} onClick={() => onTake(dose)} aria-label={`Mark as taken: ${dose.name}, ${dose.label}`}>{busy ? 'Saving…' : 'Mark as taken'}</button>}
  </li>;
}

export function DoseSummary({ day }) {
  return <div className="dose-summary" aria-label="Today's doses by status">
    {['taken', 'pending', 'missed'].map(key => <span key={key} className={`dose-count ${key}`}><strong>{day[key]}</strong> {STATUS_TEXT[key]}</span>)}
  </div>;
}

/** Choose clock times for a count-only frequency (BD, TDS, 1-0-1 ...). The times are the patient's own choice, never a doctor's. */
export function TimesForm({ item, onSaved, onCancel }) {
  const count = item.times_per_day_needed || 1;
  const start = item.times_chosen_by_user ? item.slots : [];
  const [times, setTimes] = useState(Array.from({ length: count }, (_, i) => start[i] || ''));
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const save = async event => {
    event.preventDefault();
    if (times.some(t => !t)) { setError(`Choose ${count} time${count > 1 ? 's' : ''}.`); return }
    if (new Set(times).size !== times.length) { setError('Each time must be different.'); return }
    setBusy(true); setError('');
    try { await request(`/medicines/${item.medicine_id}/times`, { method: 'PUT', body: { times } }); onSaved() }
    catch (e) { setError(e.message) } finally { setBusy(false) }
  };
  return <form className="times-form" onSubmit={save}>
    <p className="schedule-limit">Choose reminder times — these are your selections, not your doctor's instructions.</p><p>Choose {count} time{count > 1 ? 's' : ''} for <strong>{item.frequency}</strong>.</p>
    <div className="times-inputs">{times.map((value, i) => <label key={i}>Time {i + 1}
      <input type="time" required value={value} onChange={e => setTimes(times.map((t, j) => j === i ? e.target.value : t))} /></label>)}</div>
    {error && <p role="alert" className="schedule-error">{error}</p>}
    <div className="times-actions"><button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save times'}</button>
      <button type="button" className="button secondary" onClick={onCancel}>Cancel</button></div>
  </form>;
}

export function ConfirmCard({ items, reload }) {
  const [editing, setEditing] = useState(null);
  if (!items.length) return null;
  return <section className="card" aria-label="Schedules needing confirmation">
    <h3>Schedule needs confirmation · {items.length}</h3>
    <p className="schedule-limit">Review these details before reminders can start.</p>
    {items.map(item => <article className="schedule-record" key={item.medicine_id}>
      <strong>{item.name}</strong>
      <p className="schedule-limit">Dose as saved: {item.dose || 'not specified'} · Frequency as saved: {item.frequency || 'not specified'}</p>
      <ul>{item.schedule_issues.map(issue => <li key={issue}>{issue}</li>)}</ul>
      {item.end_date_note && <p className="schedule-limit">{item.end_date_note}</p>}
      {item.can_acknowledge_ongoing && <OngoingScheduleReview item={item} reload={reload} />}
      {editing === item.medicine_id
        ? <TimesForm item={item} onSaved={() => { setEditing(null); reload() }} onCancel={() => setEditing(null)} />
        : <div className="times-actions">
          <Link className="text-link" to="/medicines">Review medicine details</Link>
          {item.times_per_day_needed && <button className="button secondary" onClick={() => setEditing(item.medicine_id)}>Choose my own times</button>}
        </div>}
    </article>)}
  </section>;
}

export function ChosenTimes({ items, reload }) {
  const [editing, setEditing] = useState(null), [error, setError] = useState('');
  if (!items.length) return null;
  const remove = async item => {
    setError('');
    try { await request(`/medicines/${item.medicine_id}/times`, { method: 'DELETE' }); reload() } catch (e) { setError(e.message) }
  };
  return <section className="card" aria-label="Times chosen by you">
    <h3>Times you chose</h3>
    <p className="schedule-limit">These medicines have a daily count only. The clock times are your own choice, not a doctor’s instruction.</p>
    {error && <p role="alert" className="schedule-error">{error}</p>}
    {items.map(item => <article className="schedule-record" key={item.medicine_id}>
      <strong>{item.name}</strong> <span className="schedule-limit">· {item.frequency} · {item.slots.join(', ')}</span>
      {editing === item.medicine_id
        ? <TimesForm item={item} onSaved={() => { setEditing(null); reload() }} onCancel={() => setEditing(null)} />
        : <div className="times-actions"><button className="button secondary" onClick={() => setEditing(item.medicine_id)}>Change times</button>
          <button className="button secondary" onClick={() => remove(item)}>Remove my times</button></div>}
    </article>)}
  </section>;
}

export function AsNeeded({ items }) {
  if (!items.length) return null;
  return <section className="card" aria-label="As-needed medicines">
    <h3>As-needed medicines</h3>
    <p className="schedule-limit">These are taken only when needed, as your prescription says. They have no fixed reminder time.</p>
    <ul className="plain-list">{items.map(i => <li key={i.medicine_id}><strong>{i.name}</strong>{i.dose ? ` · ${i.dose}` : ''}</li>)}</ul>
  </section>;
}

function VaccineGroup({ title, tone, list }) {
  if (!list.length) return null;
  return <div className="vaccine-group"><h4>{title} · {list.length}</h4>
    {list.map(v => <article className="schedule-record" key={v.code}>
      <div className="vaccine-line"><strong>{v.vaccine} · {v.dose}</strong><span className={`dose-status ${tone}`}>{title}</span></div>
      <p className="schedule-limit">Schedule: {v.when_text}{v.due_on ? ` · Date: ${v.due_on}` : ''}</p>
      <p>{v.detail}</p>
    </article>)}
  </div>;
}

export function VaccineCard({ state, embedded = false }) {
  return <section className="card" aria-label="Vaccination reminders">
    <h3>Vaccination reminders</h3>
    <Report state={state}>{state.data && (() => {
      const v = state.data, none = !v.due.length && !v.overdue.length && !v.upcoming.length;
      return <>
        {v.unavailable.map(text => <p className="soft-note schedule-unavailable" key={text}>{text}</p>)}
        <VaccineGroup title="Due" tone="pending" list={v.due} />
        <VaccineGroup title="Overdue" tone="missed" list={v.overdue} />
        <VaccineGroup title="Upcoming" tone="neutral" list={v.upcoming} />
        {none && v.schedule_available && <p>No vaccine doses are due or coming up from the saved schedule.</p>}
        {v.recorded_count > 0 && <p className="schedule-limit">{v.recorded_count} scheduled dose{v.recorded_count > 1 ? 's are' : ' is'} already recorded, so they are not reminded again.</p>}
        {v.custom_records.length > 0 && <p className="schedule-limit">Custom vaccines you recorded: {v.custom_records.map(c => c.vaccine + (c.dose ? ` (${c.dose})` : '')).join(', ')}.</p>}
        {!embedded && <p className="schedule-limit">Source schedule needs clinical verification.</p>}
        <details className="patient-details"><summary>Schedule source and limitations</summary>{v.notes.map(text => <p className="schedule-limit" key={text}>{text}</p>)}<p className="schedule-limit">{v.disclaimer}</p></details>
        {!embedded && <Link className="text-link" to="/vaccines">Open vaccines and record a dose</Link>}
      </>;
    })()}</Report>
  </section>;
}

export function NotificationsCard({ state, onChange }) {
  const [busy, setBusy] = useState(false), [tested, setTested] = useState('');
  const storage = safeStorage();
  const turnOn = async () => { setBusy(true); try { onChange(await notify.enableNotifications(window, storage)) } finally { setBusy(false) } };   // a button press: the only place permission is requested
  const turnOff = () => { notify.disableNotifications(storage); onChange(notify.status(window, storage)) };
  const test = () => setTested(notify.sendTest(window) ? 'A test notification was sent.' : 'The browser did not show a notification.');
  return <section className="card" aria-label="Browser notifications">
    <h3>Browser notifications <span className={`dose-status ${state === 'on' ? 'taken' : 'neutral'}`}>{state === 'on' ? 'On' : state === 'blocked' ? 'Blocked' : state === 'unsupported' ? 'Not supported' : 'Off'}</span></h3>
    {state === 'unsupported' && <p>This browser cannot show notifications. The list on this page still works.</p>}
    {state === 'blocked' && <p role="status">Notifications are blocked for this site in your browser. You can still use the list on this page. To allow them, change the site’s notification permission in your browser settings, then come back.</p>}
    {(state === 'off') && <p>Get a notification at the time of each dose that has a clock time, while MedSafety is open. Nothing is asked until you press the button.</p>}
    {state === 'on' && <p>You will get one notification at the time of each dose that has a clock time, while MedSafety is open in this browser.</p>}
    <div className="times-actions">
      {state === 'off' && <button className="button primary" disabled={busy} onClick={turnOn}>{busy ? 'Waiting…' : 'Turn on notifications'}</button>}
      {state === 'on' && <><button className="button secondary" onClick={turnOff}>Turn off</button><button className="button secondary" onClick={test}>Send a test</button></>}
    </div>
    {tested && <p role="status" className="schedule-limit">{tested}</p>}
    <p className="schedule-limit notify-limit">Keep this Today page open. Browser notifications may not arrive when the tab is asleep or the browser is closed.</p>
    <details className="patient-details"><summary>Notification limitations</summary><p>{notify.EXPLANATION}</p></details>
  </section>;
}
