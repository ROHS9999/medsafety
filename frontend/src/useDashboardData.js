import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { readingUsage } from './dashboardPresentation.mjs';

function useResource(load, version, allowMissing = false) {
  const [state, setState] = useState({ data: null, loading: true, error: '' });
  useEffect(() => {
    let active = true;
    setState({ data: null, loading: true, error: '' });
    load().then(data => active && setState({ data, loading: false, error: '' }))
      .catch(error => active && setState({ data: null, loading: false,
        error: allowMissing && error.status === 404 ? '' : error.message }));
    return () => { active = false };
  }, [load, version, allowMissing]);
  return state;
}

export default function useDashboardData() {
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion(value => value + 1), []);
  const profile = useResource(api.profile, version, true);
  const safety = useResource(api.safetyCheck, version);
  const usage = useResource(api.usage, version);
  useEffect(() => {
    const visible = () => { if (document.visibilityState === 'visible') refresh() };
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', visible);
    const timer = setInterval(visible, 60000);
    return () => {
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', visible);
      clearInterval(timer);
    };
  }, [refresh]);
  const resetAt = readingUsage(usage.data)?.reset?.getTime();
  useEffect(() => {
    if (!resetAt || resetAt <= Date.now()) return;
    const timer = setTimeout(refresh, Math.min(resetAt - Date.now() + 100, 86400000));
    return () => clearTimeout(timer);
  }, [resetAt, refresh]);
  return { profile, safety, usage, refresh };
}
