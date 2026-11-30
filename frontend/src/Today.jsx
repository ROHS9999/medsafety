import { OngoingStatus } from './OngoingScheduleReview';
import React, { useEffect, useState } from 'react';
import { request } from './api';
import { RemindersContent } from './PlanContent';
import * as notify from './notifications.mjs';
import useDoses from './useDoses';
import { AsNeeded, ChosenTimes, ConfirmCard, DoseRow, DoseSummary, NotificationsCard, Report, VaccineCard, safeStorage } from './TodayParts';
import './Schedule.css';

const OTHER_KINDS = ['course_ending', 'not_confirmed', 'questions'];     // medicine and vaccine reminders have their own sections above

function dayLabel(day) {
  const when = new Date(day + 'T00:00:00');
  return Number.isNaN(when.getTime()) ? day : when.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' });
}

export default function TodayPage() {
  const { doses, vaccines, reminders, reload, refreshDoses } = useDoses();
  const [busyKey, setBusyKey] = useState(''), [actionError, setActionError] = useState('');
  const [alerts, setAlerts] = useState(() => notify.status(window, safeStorage()));

  const days = doses.data?.days || [];
  const today = days[0], earlier = days.slice(1).filter(d => d.doses.length);
  const items = doses.data?.plan_items || [];
  const todayDoses = today?.doses;

  // Browser notifications: only while this page is open, only if the person turned them on.
  useEffect(() => {
    if (alerts !== 'on' || !todayDoses) return undefined;
    const tick = () => notify.notifyDue({ env: window, storage: safeStorage(), doses: todayDoses });
    tick();
    const timer = setInterval(tick, 30 * 1000);
    return () => clearInterval(timer);
  }, [alerts, todayDoses]);

  const send = async (path, dose) => {
    setBusyKey(dose.key); setActionError('');
    try { await request(path, { method: 'POST', body: { medicine_id: dose.medicine_id, scheduled_date: dose.scheduled_date, slot: dose.slot } }); refreshDoses() }
    catch (e) { setActionError(e.message) } finally { setBusyKey('') }
  };
  const take = dose => send('/doses/take', dose), undo = dose => send('/doses/undo', dose);
  const row = dose => <DoseRow key={dose.key} dose={dose} busy={busyKey === dose.key} onTake={take} onUndo={undo} />;

  const needsConfirmation = items.filter(i => i.schedule_status === 'needs_confirmation');
  const chosen = items.filter(i => i.times_chosen_by_user);
  const asNeeded = items.filter(i => i.schedule_status === 'as_needed');
  const otherReminders = Array.isArray(reminders.data) ? reminders.data.filter(r => OTHER_KINDS.includes(r.kind)) : null;
  const anyScheduled = items.some(i => i.schedule_status === 'scheduled');
  const nextDose = today?.doses.find(dose => dose.status === 'pending');

  return <div className="schedule-page">
    <div className="page-intro"><div><div className="eyebrow">YOUR MEDICINE SCHEDULE</div><h2>Today & reminders</h2>
      <p>Your saved schedule. Mark doses as you take them.</p></div>
      <button className="button secondary" disabled={doses.loading} onClick={reload}>Refresh</button></div>

    <section className="card" aria-label="Today's medicines">
      <h3>Today’s medicines</h3>
      <Report state={{ ...doses, reload }}>{today && <>
        <p className="schedule-date">{dayLabel(today.date)}</p>
        {today.doses.length > 0 && <DoseSummary day={today} />}
        {nextDose && <div className="next-dose"><strong>Next recorded dose</strong><p>{nextDose.name} · {nextDose.dose || 'Dose not recorded'} · {nextDose.label}</p></div>}
        {actionError && <p role="alert" className="schedule-error">{actionError}</p>}
        {today.doses.length > 0
          ? <ul className="dose-list">{today.doses.map(row)}</ul>
          : <p>{anyScheduled ? 'No doses are scheduled for today.' : items.length ? 'No doses can be scheduled yet. See “Schedule needs confirmation” below.' : 'No active confirmed medicines. Confirm a medicine to see its schedule here.'}</p>}
        <details className="patient-details"><summary>How Pending and Missed work</summary><p className="schedule-limit">Missed means a dose with a clock time was not marked as taken {Math.round((doses.data.grace_minutes || 120) / 60)} hours after that time, or the day ended. A dose with only a time of day, such as morning, stays Pending until the day ends. {doses.data.disclaimer}</p></details>
      </>}</Report>
    </section>

    {!doses.loading && !doses.error && <>
      <ConfirmCard items={needsConfirmation} reload={reload} />
      <OngoingStatus items={items} />
      <ChosenTimes items={chosen} reload={reload} />
      <AsNeeded items={asNeeded} />
    </>}

    <VaccineCard state={{ ...vaccines, reload }} />

    {earlier.length > 0 && <section className="card" aria-label="Recent days">
      <details className="recent-days">
        <summary><h3>Last 7 days</h3></summary>
        <p className="schedule-limit">Stopped and completed medicines stay here as history. A missed dose can be marked as taken if you did take it.</p>
        {earlier.map(day => <div className="recent-day" key={day.date}>
          <h4>{dayLabel(day.date)} <span className="schedule-limit">· {day.taken} taken · {day.missed} missed</span></h4>
          <ul className="dose-list">{day.doses.map(row)}</ul>
        </div>)}
      </details>
    </section>}

    {otherReminders && otherReminders.length > 0 && <section className="card" aria-label="Other reminders">
      <h3>Other reminders</h3><RemindersContent data={otherReminders} />
    </section>}

    <NotificationsCard state={alerts} onChange={setAlerts} />
  </div>;
}
