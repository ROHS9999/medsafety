import { useCallback, useEffect, useState } from 'react';
import { request } from './api';

function localDay() {
  const now = new Date();
  return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-');
}

export default function useSchedule() {
  const [version, setVersion] = useState(0);
  const [plan, setPlan] = useState({ loading: true, data: null, error: '' });
  const [reminders, setReminders] = useState({ loading: true, data: null, error: '' });
  const reload = useCallback(() => setVersion(value => value + 1), []);
  useEffect(() => {
    let active = true;
    const day = localDay();
    setPlan({ loading: true, data: null, error: '' });
    setReminders({ loading: true, data: null, error: '' });
    request('/reminders/today?on_date=' + day).then(data => {
      if (!data || !Array.isArray(data.items)) throw new Error('The medicine plan could not be read.');
      if (active) setPlan({ loading: false, data, error: '' });
    }).catch(error => active && setPlan({ loading: false, data: null, error: error.message }));
    request('/reminders?on_date=' + day).then(data => {
      if (!Array.isArray(data)) throw new Error('The reminders could not be read.');
      if (active) setReminders({ loading: false, data, error: '' });
    }).catch(error => active && setReminders({ loading: false, data: null, error: error.message }));
    return () => { active = false };
  }, [version]);
  useEffect(() => {
    window.addEventListener('focus', reload);
    const visible = () => { if (document.visibilityState === 'visible') reload() };
    document.addEventListener('visibilitychange', visible);
    // Refresh at local midnight while a page stays open.
    const now = new Date(), midnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    const timer = setTimeout(reload, midnight.getTime() - now.getTime() + 100);
    return () => {
      window.removeEventListener('focus', reload);
      document.removeEventListener('visibilitychange', visible);
      clearTimeout(timer);
    };
  }, [reload, version]);
  return { plan: { ...plan, reload }, reminders: { ...reminders, reload }, reload };
}
