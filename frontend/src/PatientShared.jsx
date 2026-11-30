import React, { useEffect, useState } from 'react';
import { request } from './api';
import './PatientUX.css';

export function useRecords(path) {
  const [version, bump] = useState(0), [state, setState] = useState({ loading: true, data: null, error: '' });
  useEffect(() => {
    const controller = new AbortController();
    setState({ loading: true, data: null, error: '' });
    request(path, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setState({ loading: false, data, error: '' });
    }).catch(error => { if (!controller.signal.aborted) setState({ loading: false, data: null, error: error.message }) });
    return () => controller.abort();
  }, [path, version]);
  return { ...state, reload: () => bump(n => n + 1) };
}

export function LoadState({ state, children }) {
  if (state.loading) return <p role="status">Loading your records…</p>;
  if (state.error) return <div role="alert"><p>{state.error}</p><button className="button secondary" onClick={state.reload}>Try again</button></div>;
  return children;
}

export function Disclosure({ title = 'More details', children, open = false }) {
  return <details className="patient-details" open={open || undefined}><summary>{title}</summary>{children}</details>;
}

export function Intro({ title, description, action }) {
  return <div className="page-intro patient-intro"><div><h2>{title}</h2>{description && <p>{description}</p>}</div>{action}</div>;
}

export function dayText(value) {
  if (!value) return 'Not recorded';
  const when = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? value + 'T12:00:00' : value);
  return Number.isNaN(when.getTime()) ? String(value) : when.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}
