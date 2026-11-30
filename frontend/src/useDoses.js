import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from './api';
import { localClock, localDay } from './notifications.mjs';

const HISTORY_DAYS = 7;
const REFRESH_MS = 60 * 1000;        // Pending turns into Missed as time passes, so the doses are re-read every minute

const empty = { loading: true, data: null, error: '' };

/**
 * Data for the Today & reminders page (Part 5). useSchedule.js is left as it was, because the Dashboard uses it.
 * The person's OWN date and time are sent, so Missed is judged on their clock and not the server's.
 */
export default function useDoses() {
  const [doses, setDoses] = useState(empty);
  const [vaccines, setVaccines] = useState(empty);
  const [reminders, setReminders] = useState(empty);
  const [version, setVersion] = useState(0);
  const alive = useRef(true);

  const load = useCallback((silent) => {
    const day = localDay(), at = localClock();
    const run = (path, set, check, message) => {
      if (!silent) set(empty);
      return request(path).then(data => {
        if (!check(data)) throw new Error(message);
        if (alive.current) set({ loading: false, data, error: '' });
      }).catch(error => {
        if (!alive.current) return;
        // a quiet refresh that fails keeps what is on screen; the next one tries again
        set(previous => (silent && previous.data) ? previous : { loading: false, data: null, error: error.message });
      });
    };
    run(`/doses?on_date=${day}&at=${at}&days_back=${HISTORY_DAYS}`, setDoses, d => d && Array.isArray(d.days) && Array.isArray(d.plan_items), 'Your doses could not be read.');
    if (!silent) {
      run(`/vaccines/reminders?on_date=${day}`, setVaccines, d => d && Array.isArray(d.due), 'Vaccine reminders could not be read.');
      run(`/reminders?on_date=${day}`, setReminders, Array.isArray, 'The reminders could not be read.');
    }
  }, []);

  const reload = useCallback(() => setVersion(v => v + 1), []);
  const refreshDoses = useCallback(() => load(true), [load]);

  useEffect(() => { alive.current = true; return () => { alive.current = false } }, []);
  useEffect(() => { load(false) }, [load, version]);
  useEffect(() => {
    const timer = setInterval(() => { if (document.visibilityState === 'visible') load(true) }, REFRESH_MS);
    const onShow = () => { if (document.visibilityState === 'visible') load(false) };
    window.addEventListener('focus', onShow);
    document.addEventListener('visibilitychange', onShow);
    const now = new Date(), midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    const nextDay = setTimeout(reload, midnight.getTime() - now.getTime() + 100);
    return () => { clearInterval(timer); clearTimeout(nextDay); window.removeEventListener('focus', onShow); document.removeEventListener('visibilitychange', onShow) };
  }, [load, reload, version]);

  return { doses, vaccines, reminders, reload, refreshDoses };
}
