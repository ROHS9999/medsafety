import React from 'react';
import { Link } from 'react-router-dom';
import './Schedule.css';

function PlanRecord({ item }) {
  return <article className="schedule-record">
    <strong>{item.name}</strong>
    {item.schedule_status === 'scheduled' && <p className="schedule-timing">Recorded timing — {item.slots.join(', ')}</p>}
    <p>{item.dose || 'Dose not specified'} · {item.frequency || 'Frequency not specified'}</p>
    {!item.salt_name && <p className="patient-attention">Active ingredient not recorded.</p>}
    <details className="patient-details"><summary>Course details</summary><dl><div><dt>Dose</dt><dd>{item.dose || 'Not specified'}</dd></div>
      <div><dt>Frequency as saved</dt><dd>{item.frequency || 'Not specified'}</dd></div>
      <div><dt>Duration as written</dt><dd>{item.duration_text || 'Not specified'}</dd></div>
      <div><dt>Course dates</dt><dd>{item.starts_on || 'Not specified'} → {item.ends_on || 'Not specified'}</dd></div></dl></details>
    {item.schedule_status === 'needs_confirmation' && <ul>{item.schedule_issues?.map(issue => <li key={issue}>{issue}</li>)}</ul>}
    {item.schedule_status === 'as_needed' && <p>{item.note}</p>}
    <Link className="text-link" to="/medicines">Review medicine details</Link>
  </article>;
}

export default function PlanContent({ data }) {
  if (!data || !Array.isArray(data.items)) return <p role="alert">The schedule is unavailable. Refresh to try again.</p>;
  const scheduled = data.items.filter(item => item.schedule_status === 'scheduled');
  const needed = data.items.filter(item => item.schedule_status === 'as_needed');
  const pending = data.items.filter(item => !['scheduled', 'as_needed'].includes(item.schedule_status));
  return <div className="schedule-content">
    <p className="schedule-date">Plan date · {data.date}</p>
    {!data.items.length && <p>No confirmed medicines are active for this date. Future and finished courses are excluded.</p>}
    {scheduled.length > 0 && <section aria-label="Scheduled medicines"><h4>Scheduled medicines</h4>{scheduled.map(item => <PlanRecord key={item.medicine_id} item={item} />)}</section>}
    {needed.length > 0 && <section aria-label="As-needed medicines"><h4>As-needed medicines</h4>{needed.map(item => <PlanRecord key={item.medicine_id} item={item} />)}</section>}
    {pending.length > 0 && <section aria-label="Schedules needing confirmation"><h4>Schedule needs confirmation · {pending.length}</h4>
      <p>These records need review before a schedule can be shown.</p>{pending.map(item => <PlanRecord key={item.medicine_id} item={{ ...item, schedule_status: 'needs_confirmation' }} />)}</section>}
    <details className="patient-details"><summary>About this schedule</summary><p className="schedule-limit">{data.disclaimer}</p></details>
  </div>;
}

export function RemindersContent({ data, limit }) {
  if (!Array.isArray(data)) return <p role="alert">Reminders are unavailable. Refresh to try again.</p>;
  if (!data.length) return <p>No reminders right now.</p>;
  const shown = limit ? data.slice(0, limit) : data;
  return <div className="schedule-content">
    {shown.map((item, index) => <article className="schedule-record" key={item.kind + '-' + (item.ref_id ?? index)}>
      <strong>{item.title}</strong><p>{item.detail}</p>{item.date && <p>Date · {item.date}</p>}
      {['medicine_schedule', 'schedule_needs_confirmation', 'course_ending', 'not_confirmed'].includes(item.kind) && <Link className="text-link" to="/medicines">Review medicines</Link>}
      {item.kind === 'questions' && <Link className="text-link" to="/questions">Review questions</Link>}
      {item.kind === 'vaccine' && <Link className="text-link" to="/vaccines">Review vaccines</Link>}
    </article>)}
    {limit && data.length > limit && <Link className="text-link" to="/today">View all {data.length} reminders</Link>}
  </div>;
}
