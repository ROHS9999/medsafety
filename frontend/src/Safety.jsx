import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from './api';
import { safetySummary } from './safetyPresentation.mjs';
import './Safety.css';
import DailyExposure from './DailyExposure';

function useReport(load) {
  const [state, setState] = useState({ loading: true, data: null, error: '' });
  const [version, refresh] = useState(0);
  useEffect(() => {
    let active = true;
    setState({ loading: true, data: null, error: '' });
    load().then(data => active && setState({ loading: false, data, error: '' }))
      .catch(error => active && setState({ loading: false, data: null, error: error.message }));
    return () => { active = false };
  }, [load, version]);
  return { ...state, retry: () => refresh(n => n + 1) };
}

function RequestError({ report }) {
  return <div className="safety-error" role="alert"><p>{report.error || 'The server returned an incomplete report.'}</p>
    <button className="button secondary" onClick={report.retry}>Try again</button></div>;
}

function Facts({ value }) {
  if (value == null) return null;
  if (typeof value !== 'object') return <p>{String(value)}</p>;
  return <dl className="safety-facts">{Object.entries(value).map(([key, text]) =>
    <React.Fragment key={key}><dt>{key.replaceAll('_', ' ')}</dt><dd>{Array.isArray(text) ? text.join(', ') : String(text ?? 'Not specified')}</dd></React.Fragment>)}</dl>;
}

function Warning({ warning, urgent = false }) {
  return <article className={`safety-warning ${urgent ? 'safety-urgent' : ''}`}>
    <div className="safety-warning-heading"><strong>{warning.title}</strong><span>{warning.severity}</span></div>
    <p>{warning.message}</p>
    <details><summary>Source and technical details</summary><Facts value={warning.original} /></details>
  </article>;
}

export default function SafetyPage() {
  const raw = useReport(api.safetyCheck);
  const explanation = useReport(api.safetyExplain);
  const alternatives = useReport(api.alternatives);
  const [tab, setTab] = useState('Findings');
  const [exposureVersion, refreshExposure] = useState(0);
  const summary = safetySummary(raw.data);
  const report = raw.data;
  const extra = explanation.data;
  const serious = summary.valid ? summary.warnings.filter(w => w.urgent) :
    (extra?.findings || []).filter(f => f.kind === 'allergy' || /major|avoid|contraindicated|severe/i.test(f.severity))
      .map((f, i) => ({ key: 'fallback-' + i, title: f.title, severity: f.severity,
        message: f.standard_message || f.explanation, original: f, urgent: true }));
  const conditions = summary.warnings.filter(w => !w.urgent && w.key.startsWith('illness-'));
  const other = summary.warnings.filter(w => !w.urgent && !w.key.startsWith('illness-'));
  return <div className="safety-page">
    <div className="page-intro"><div><div className="eyebrow">MEDICINE REVIEW</div><h2>Safety check</h2>
      <p>Important warnings and missing information.</p></div>
      <button className="button secondary" disabled={raw.loading || explanation.loading || alternatives.loading}
        onClick={() => { raw.retry(); explanation.retry(); alternatives.retry(); refreshExposure(n => n + 1) }}>Refresh check</button></div>
    <section className={`safety-overview ${serious.length ? 'safety-overview-urgent' : ''}`} aria-live="polite">
      <span className="eyebrow">ASSESSMENT STATUS</span>
      <h3>{raw.loading ? 'Checking your medicines…' : summary.status}</h3>
      <p>{raw.loading ? 'Waiting for the safety report.' : summary.description}</p>
      <dl className="safety-counts">
        <div><dt>Medicines checked</dt><dd>{summary.valid && !raw.loading ? summary.checked : '—'}</dd></div>
        <div><dt>Incompletely checked</dt><dd>{summary.valid && !raw.loading ? summary.incomplete : '—'}</dd></div>
        <div><dt>Requiring attention</dt><dd>{summary.valid && !raw.loading ? summary.attention ?? 'Unable to count' : '—'}</dd></div>
      </dl>
      <p className="safety-limit">Attention counts medicines named in reported warnings.</p>
      <p className="safety-limit">This check depends on confirmed medicines, saved health details and available rules. A result without warnings cannot guarantee safety.</p>
    </section>
    {!raw.loading && (!summary.valid || raw.error) && <RequestError report={raw} />}
    {serious.length > 0 && <section aria-label="Serious warnings" className="safety-serious">
      <h3>Warnings requiring prompt review</h3><p>Discuss these reported warnings with your doctor or pharmacist.</p>
      {serious.map(w => <Warning key={w.key} warning={w} urgent />)}
    </section>}
    {conditions.length > 0 && <section aria-label="Condition-related warnings"><h3>Warnings related to your conditions</h3>{conditions.map(w => <Warning key={w.key} warning={w} />)}</section>}
    {!raw.loading && summary.valid && summary.incomplete > 0 && <aside className="patient-attention" aria-label="Incomplete medicine coverage">
      <strong>{summary.incomplete} medicine{summary.incomplete === 1 ? '' : 's'} need ingredient verification or other details.</strong>
      <details className="patient-details"><summary>See medicines and reasons</summary>{summary.medicines.filter(m => m.reasons.length).map(m => <div key={m.id}><strong>{m.name}</strong><ul>{m.reasons.map(reason => <li key={reason}>{reason}</li>)}</ul></div>)}</details>
      <Link to="/medicines" className="text-link">Review ingredients and medicine details</Link>
    </aside>}
    <div className="tab-row" role="tablist" aria-label="Safety results">{['Findings', 'Details', 'Alternatives'].map(name =>
      <button key={name} role="tab" id={`safety-tab-${name}`} aria-selected={tab === name}
        aria-controls="safety-panel" className={tab === name ? 'selected' : ''} onClick={() => setTab(name)}>{name}</button>)}</div>
    <section id="safety-panel" role="tabpanel" aria-labelledby={`safety-tab-${tab}`} className="card">
      {tab === 'Findings' && <>
        {raw.loading ? <p role="status">Loading findings…</p> : summary.valid && <>
          {other.length > 0 ? <><h3>Other reported warnings</h3>{other.map(w => <Warning key={w.key} warning={w} />)}</> :
            <p>{serious.length ? 'The serious warnings are shown above.' : summary.total === 0 ? 'Add and confirm medicines to run a check.' : 'No additional warnings were reported in the available checks.'}</p>}
          {report.questions?.length > 0 && <div className="safety-followup"><strong>Health information is missing</strong><p>{report.questions.length} follow-up question(s) may affect this assessment.</p><Link to="/questions" className="text-link">Review questions</Link></div>}
          <details className="safety-expand"><summary>Check limitations and additional context</summary>
            {[...new Set(report.notes || [])].map(note => <p key={note}>{note}</p>)}
            {report.conditions_ignored?.length > 0 && <><h4>Conditions excluded by the engine</h4>{report.conditions_ignored.map((text, i) => <p key={i}>{text}</p>)}</>}
          </details>
        </>}
        <details className="safety-expand"><summary>Plain-language explanations</summary>
          {explanation.loading ? <p role="status">Loading explanations…</p> : explanation.error ? <RequestError report={explanation} /> :
            extra && <>
              {extra.ai_status && <p>Explanation service status — {extra.ai_status}</p>}
              {(extra.findings || []).filter(f => f.kind !== 'not checked').map((f, i) =>
                <details className="safety-expand" key={i}><summary>{f.title} · {f.severity}</summary><p>{f.explanation}</p>
                  {f.explained_by_ai && <><h4>Original engine wording</h4><p>{f.standard_message}</p></>}
                  {f.source && <p>Source — {f.source}</p>}</details>)}
              {[...new Set(extra.notes || [])].map(note => <p key={note}>{note}</p>)}
            </>}
        </details>
      </>}
      {tab === 'Details' && <>
        <h3>Each medicine’s check status</h3><p>“Checked” refers to ingredients found in interaction data. It does not establish that a medicine is safe.</p>
        {raw.loading ? <p role="status">Loading medicine details…</p> : !summary.valid ? <RequestError report={raw} /> :
          summary.medicines.length ? summary.medicines.map(m =>
            <details className="safety-expand" key={m.id}><summary>{m.name} · {m.reasons.length ? 'Incompletely checked' : 'Checked against available interaction data'}{m.attention ? ' · Requires attention' : ''}</summary>
              <p>Medicine record #{m.id}</p><p>Ingredients checked — {m.salts.join(', ') || 'None reported'}</p>
              {m.reasons.map(reason => <p key={reason}>{reason}</p>)}
              <Link to="/medicines" className="text-link">Review saved medicine details</Link>
            </details>) : <p>No medicines were included in this report.</p>}
        {summary.valid && <details className="safety-expand"><summary>Full original safety report</summary><pre>{JSON.stringify(report, null, 2)}</pre></details>}
      </>}
      {tab === 'Alternatives' && <>
        <h3>Options to discuss with your clinician</h3>
        {alternatives.loading ? <p role="status">Loading options…</p> : alternatives.error ? <RequestError report={alternatives} /> :
          Array.isArray(alternatives.data) && alternatives.data.length ? alternatives.data.map((item, i) =>
            <details className="safety-expand" key={item.medicine_id ?? i}><summary>{item.medicine}</summary><Facts value={item} /></details>) :
            <p>No alternatives were returned by the service.</p>}
        <p className="safety-limit">These are options to discuss with your doctor or pharmacist. Changes to treatment require their guidance.</p>
      </>}
    </section>
    <DailyExposure refreshKey={exposureVersion} />
  </div>;
}
