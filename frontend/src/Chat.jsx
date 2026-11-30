import FloatingField from './FloatingField';
import React, { useEffect, useRef, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { request } from './api';
import ChatPrivacy from './ChatPrivacy';
import { Disclosure, Intro } from './PatientShared';

export const suggestions = ['What medicines am I currently taking?', 'What allergies have I recorded?',
  'Do my medicines have any known interactions?', 'What was my latest kidney test result?',
  'Which vaccinations have I recorded?', 'What information is missing from my records?'];

export function ChatThread({ messages }) {
  return <div className="chat-thread" role="log" aria-label="Health record conversation" aria-live="polite" aria-relevant="additions">
    {messages.map((message, index) => <article key={index} className={'chat-bubble ' + message.role}>
      <strong>{message.role === 'user' ? 'You' : 'MedSafety'}</strong>
      {message.role === 'user' ? <p>{message.text}</p> : <>
        {message.reply.facts?.length ? <ul>{message.reply.facts.map(fact => <li key={fact.id} className={fact.important ? 'chat-important' : ''}>
          <span>{fact.text}</span>{/^\/(?!\/)/.test(fact.source_path) && <Link to={fact.source_path}>{fact.source_label}</Link>}
        </li>)}</ul> : <p>{message.reply.answer}</p>}
        {message.reply.details?.some(fact => fact.important) && <p className="patient-attention" role="alert">{message.reply.details.filter(fact => fact.important).length} additional serious findings need review. <Link to="/safety">Open all safety findings</Link> or expand the details below.</p>}
        {message.reply.details?.length > 0 && <Disclosure title="Medicine verification, evidence and record details"><ul>{message.reply.details.map(fact => <li key={fact.id}><span>{fact.text}</span>{/^\/(?!\/)/.test(fact.source_path) && <Link to={fact.source_path}>{fact.source_label}</Link>}</li>)}</ul></Disclosure>}
        <p className="chat-notice">{message.reply.notice}</p>
      </>}
    </article>)}
  </div>;
}

export default function ChatPage() {
  const location = useLocation(), navigate = useNavigate();
  const [question, setQuestion] = useState(() => typeof location.state?.initialQuestion === 'string' ? location.state.initialQuestion.slice(0, 800) : ''), [messages, setMessages] = useState([]), [consent, setConsent] = useState(null);
  const [useAI, setUseAI] = useState(false), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const controller = useRef(null), end = useRef(null);
  const allowed = Boolean(consent?.accepted && consent?.existing_ai_permission && consent?.configured);
  useEffect(() => { if (!allowed) setUseAI(false) }, [allowed]);
  useEffect(() => () => controller.current?.abort(), []);
  useEffect(() => { if (messages.length) end.current?.scrollIntoView({ block: 'nearest' }) }, [messages]);
  const send = async text => {
    const input = text.trim();
    if (busy || input.length < 2 || input.length > 800) return;
    setBusy(true); setError('');
    controller.current = new AbortController();
    const signal = controller.current.signal;
    try {
      const reply = await request('/chat', { method: 'POST', body: { question: input, use_ai: useAI && allowed }, signal });
      if (!reply || !Array.isArray(reply.facts) || typeof reply.answer !== 'string') throw new Error('The reply could not be read. Please try again.');
      if (!signal.aborted) { setMessages(previous => [...previous, { role: 'user', text: input }, { role: 'assistant', reply }].slice(-40)); setQuestion('') }
    } catch (err) { if (!signal.aborted) setError(err.message) } finally { if (!signal.aborted) setBusy(false) }
  };
  useEffect(() => {
    const initial = location.state?.initialQuestion;
    if (!location.state?.sendLocal || typeof initial !== 'string' || initial.trim().length < 2 || initial.length > 800) return;
    // Strict Mode cleanup cancels the first timer; one explicit dashboard send uses local records only.
    const timer = setTimeout(() => { send(initial); navigate('/chat', { replace: true, state: null }) }, 0);
    return () => clearTimeout(timer);
  }, []);
  return <div className="patient-page chat-page"><Intro title="Ask about your records" description="Find medicines, results and warnings saved in your account."
    action={<button className="button secondary" disabled={busy || !messages.length} onClick={() => setMessages([])}>Clear conversation</button>} />
    <section className="card patient-card"><p>I can explain saved information, but cannot diagnose, prescribe or tell you to change treatment.</p>
      {!messages.length && <div className="chat-suggestions" aria-label="Suggested questions">{suggestions.map(text =>
        <button key={text} className="button secondary" disabled={busy} onClick={() => send(text)}>{text}</button>)}</div>}
      <ChatThread messages={messages} /><div ref={end} />
      {busy && <p role="status">Checking your saved records…</p>}
      {error && <p role="alert" className="patient-attention">{error} Your question is kept below so you can retry.</p>}
      <form className="chat-form" onSubmit={event => { event.preventDefault(); send(question) }}>
        <FloatingField label="Your question" multiline rows={2} maxLength={800} required minLength={2} value={question} onChange={event => setQuestion(event.target.value)} />
        <label className="check-line"><input type="checkbox" disabled={!allowed || busy} checked={useAI && allowed} onChange={event => setUseAI(event.target.checked)} />Use Groq AI (optional)</label>
        <div className="patient-actions"><button className="button primary" disabled={busy || question.trim().length < 2}>{busy ? 'Checking…' : 'Send question'}</button>
          <span className="muted">{useAI && allowed ? 'Relevant facts will be sent to Groq.' : 'Saved-record mode · no external AI request'}</span></div>
      </form>
    </section>
    <Disclosure title="Optional AI and privacy"><ChatPrivacy onChange={setConsent} /></Disclosure>
  </div>;
}
