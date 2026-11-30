import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { request } from './api';
import { consentDate } from './uiPresentation.mjs';
import { Disclosure, LoadState, useRecords } from './PatientShared';

export function ChatConsentView({ data, checked, onCheck, busy, error, onAccept, onWithdraw }) {
  const when = consentDate(data.accepted_at);
  return <>
    <p><strong>Optional external AI.</strong> When enabled, your question and relevant medical facts go to Groq. Images, private notes and earlier messages are excluded.</p>
    <p>Saved-record answers work without this permission. Chat messages are not saved by MedSafety.</p>
    <Disclosure title="What Groq receives and how consent works"><p>{data.text}</p>
      <a className="text-link" href="https://console.groq.com/docs/your-data" target="_blank" rel="noreferrer">Groq data policy</a></Disclosure>
    {!data.existing_ai_permission && <p className="patient-attention">Existing AI permission is off. <Link to="/consent">Review that permission</Link> before using Groq.</p>}
    {!data.configured && <p className="muted">Groq is not configured. Saved-record chat is available.</p>}
    {data.accepted ? <><p>Groq consent is active{when ? ` · ${when.label}` : ''}.</p>
      <button className="button secondary" disabled={busy} onClick={onWithdraw}>Withdraw Groq consent</button></> : <>
      <label className="check-line"><input type="checkbox" checked={checked} onChange={event => onCheck(event.target.checked)} />I allow the stated medical facts and my question to be sent to Groq when I enable it.</label>
      <button className="button secondary" disabled={!checked || busy} onClick={onAccept}>{busy ? 'Saving…' : 'Allow Groq chat'}</button>
    </>}
    {error && <p role="alert">{error}</p>}
  </>;
}

export default function ChatPrivacy({ onChange, refreshKey = 0 }) {
  const state = useRecords('/chat/consent');
  const [checked, setChecked] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  useEffect(() => { onChange?.(state.data) }, [state.data, onChange]);
  useEffect(() => { if (refreshKey) state.reload() }, [refreshKey]);
  const change = async accept => {
    setBusy(true); setError('');
    try {
      await request('/chat/consent', { method: accept ? 'POST' : 'DELETE', body: accept ? { accept: true, version: state.data.version } : undefined });
      setChecked(false); state.reload();
    } catch (err) { setError(err.message) } finally { setBusy(false) }
  };
  return <section className="card patient-card chat-consent" aria-label="Groq chat privacy">
    <h3>Groq chat permission</h3><LoadState state={state}>{state.data && <ChatConsentView data={state.data} checked={checked} onCheck={setChecked}
      busy={busy} error={error} onAccept={() => change(true)} onWithdraw={() => change(false)} />}</LoadState>
  </section>;
}
