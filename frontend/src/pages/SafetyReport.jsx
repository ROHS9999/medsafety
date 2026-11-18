import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { RefreshCw, ShieldCheck } from 'lucide-react';
import { api } from '../api/endpoints';
import { Alert, Badge, Button, Card, CardHeader, Disclaimer, LevelBadge, PageHeader, PageLoader, Spinner, cx } from '../components/ui';
import { bySeverity } from '../utils';

// CheckedItem has no documented fields, so show whatever it holds in plain words.
const plain = (x) => {
  if (x === null || x === undefined) return '';
  if (typeof x !== 'object') return String(x);
  return Object.entries(x)
    .filter(([, v]) => v !== null && v !== '' && typeof v !== 'object')
    .map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`)
    .join(' · ');
};

const Row = ({ children, tone }) => (
  <li className={cx('rounded-lg border px-4 py-3 text-sm', tone === 'red' ? 'border-red-200 bg-red-50/50' : tone === 'amber' ? 'border-amber-200 bg-amber-50/50' : 'border-slate-200 bg-white')}>{children}</li>
);

function Section({ title, hint, count, children, tone }) {
  if (!count) return null;
  return (
    <Card>
      <CardHeader title={<span className="flex items-center gap-2">{title}<Badge tone={tone || 'slate'}>{count}</Badge></span>} subtitle={hint} />
      <ul className="space-y-2 p-4">{children}</ul>
    </Card>
  );
}

function FullReport({ r }) {
  const interactions = [...(r.interactions || [])].sort(bySeverity('severity'));
  const illness = [...(r.illness_warnings || [])].sort(bySeverity('level'));
  const total = (r.allergy_warnings?.length || 0) + illness.length + interactions.length + (r.duplicates?.length || 0);
  const interactionRow = (w, i) => (
    <Row key={i}>
      <div className="flex flex-wrap items-center gap-2"><LevelBadge level={w.severity} /><span className="font-medium text-slate-900">{w.medicine_a} + {w.medicine_b}</span></div>
      <p className="mt-1 text-xs text-slate-500">{[w.salt_a, w.salt_b].filter(Boolean).join(' + ')}</p>
      <p className="mt-1 text-slate-700">{w.message}</p>
      {w.timing && <p className="mt-1 text-slate-600"><span className="font-medium">Timing:</span> {w.timing}</p>}
      {w.source && <p className="mt-1 text-xs text-slate-400">Source: {w.source}</p>}
    </Row>
  );
  return (
    <div className="space-y-4">
      {total === 0 && <Alert tone="info">No warnings were found in this check. Read the notes below.</Alert>}

      <Section title="Medicines that could not be fully checked" hint="These were not fully checked. Always read the reason." count={r.not_checked?.length} tone="amber">
        {r.not_checked?.map((n, i) => <Row key={i} tone="amber"><span className="font-medium text-slate-900">{n.name}</span><p className="mt-0.5 text-slate-700">{n.reason}</p></Row>)}
      </Section>

      <Section title="Allergy warnings" count={r.allergy_warnings?.length} tone="red">
        {r.allergy_warnings?.map((w, i) => (
          <Row key={i} tone="red">
            <div className="flex flex-wrap items-center gap-2"><Badge tone="red">Allergy</Badge><LevelBadge level={w.allergy_severity} /><span className="font-medium text-slate-900">{w.medicine}{w.salt ? ` (${w.salt})` : ''}</span></div>
            <p className="mt-1 text-slate-700">{w.message}</p>
            <p className="mt-1 text-xs text-slate-500">Allergy: {w.allergy}{w.match ? ` · match: ${w.match}` : ''}{w.family ? ` · family: ${w.family}` : ''}</p>
          </Row>
        ))}
      </Section>

      <Section title="Illness, pregnancy and kidney warnings" count={illness.length} tone="red">
        {illness.map((w, i) => (
          <Row key={i} tone={String(w.level).toLowerCase() === 'avoid' ? 'red' : 'amber'}>
            <div className="flex flex-wrap items-center gap-2"><LevelBadge level={w.level} /><span className="font-medium text-slate-900">{w.medicine}{w.salt ? ` (${w.salt})` : ''}</span><span className="text-slate-500">· {w.illness}</span></div>
            {w.because_of && <p className="mt-1 text-xs text-slate-500">Because of: {w.because_of}</p>}
            <p className="mt-1 text-slate-700">{w.message}</p>
            {w.source && <p className="mt-1 text-xs text-slate-400">Source: {w.source}</p>}
          </Row>
        ))}
      </Section>

      <Section title="Interactions" hint="Rated interactions between medicines taken at the same time." count={interactions.length} tone="amber">{interactions.map(interactionRow)}</Section>

      <Section title="Repeated ingredients" hint="The same ingredient in more than one medicine at the same time." count={r.duplicates?.length} tone="amber">
        {r.duplicates?.map((d, i) => (
          <Row key={i} tone="amber"><span className="font-medium text-slate-900">{d.salt}</span><span className="text-slate-500"> in {(d.medicines || []).join(', ')}</span><p className="mt-1 text-slate-700">{d.message}</p></Row>
        ))}
      </Section>

      <Section title="Timing" hint="Interactions that should not happen because the medicines do not overlap in time." count={r.separated?.length}>{r.separated?.map(interactionRow)}</Section>

      <Section title="Finished courses that may still be active in the body" count={r.still_in_body?.length}>
        {r.still_in_body?.map((s, i) => <Row key={i}>{s}</Row>)}
      </Section>

      {r.unrated?.length > 0 && (
        <details className="rounded-xl border border-slate-200 bg-white shadow-sm">
          <summary className="cursor-pointer px-5 py-4 text-sm font-semibold text-slate-900">Interactions without a seriousness rating ({r.unrated.length}) – show more</summary>
          <ul className="space-y-2 border-t border-slate-100 p-4">{r.unrated.map(interactionRow)}</ul>
        </details>
      )}

      <Card>
        <CardHeader title="What was checked" />
        <div className="space-y-3 p-5 text-sm text-slate-700">
          <div>
            <p className="font-medium text-slate-900">Medicines checked for interactions</p>
            {r.checked?.length ? <ul className="mt-1 list-disc pl-5">{r.checked.map((c, i) => <li key={i}>{plain(c)}</li>)}</ul> : <p className="text-slate-500">None.</p>}
          </div>
          <div><p className="font-medium text-slate-900">Illnesses used</p><p className="text-slate-600">{r.conditions_counted?.length ? r.conditions_counted.join(', ') : 'None.'}</p></div>
          <div><p className="font-medium text-slate-900">Short-term illnesses that are over (not used)</p><p className="text-slate-600">{r.conditions_ignored?.length ? r.conditions_ignored.join(', ') : 'None.'}</p></div>
        </div>
      </Card>
    </div>
  );
}

function Explained({ ex }) {
  const [shown, setShown] = useState({});
  return (
    <div className="space-y-4">
      <Card className="p-5">
        <p className="text-sm font-semibold text-slate-900">{ex.summary}</p>
        {ex.ai_status && <p className="mt-1 text-xs text-slate-500">{ex.ai_status}</p>}
      </Card>
      {ex.findings?.length === 0 && <Alert tone="info">There are no findings to explain. Read the notes below.</Alert>}
      {ex.findings?.map((f, i) => (
        <Card key={i} className="p-5">
          <div className="flex flex-wrap items-center gap-2">
            <LevelBadge level={f.severity} />
            {f.kind && <Badge>{f.kind}</Badge>}
            <h3 className="font-semibold text-slate-900">{f.title}</h3>
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-700">{f.explanation}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-slate-400">
            <Badge tone={f.explained_by_ai ? 'teal' : 'slate'}>{f.explained_by_ai ? 'Explained by AI' : 'Standard message'}</Badge>
            {f.source && <span>Source: {f.source}</span>}
            {f.explained_by_ai && f.standard_message && (
              <button className="font-medium text-teal-700 hover:underline" onClick={() => setShown((s) => ({ ...s, [i]: !s[i] }))}>
                {shown[i] ? 'Hide' : 'Show'} standard message
              </button>
            )}
          </div>
          {shown[i] && <p className="mt-2 rounded-lg bg-slate-50 px-3 py-2 text-sm text-slate-600">{f.standard_message}</p>}
        </Card>
      ))}
    </div>
  );
}

export default function SafetyReport() {
  const [report, setReport] = useState(null);
  const [explained, setExplained] = useState(null);
  const [error, setError] = useState('');
  const [exError, setExError] = useState('');
  const [tab, setTab] = useState('explained');
  const started = useRef(false);

  const load = () => {
    setReport(null); setExplained(null); setError(''); setExError('');
    api.safety.check().then(setReport).catch((e) => setError(e.message));
    api.safety.explain().then(setExplained).catch((e) => setExError(e.message)); // can take up to a minute the first time
  };
  useEffect(() => {
    if (started.current) return; // avoid a double call in React StrictMode
    started.current = true;
    load();
  }, []);

  const view = explained ? tab : exError ? 'full' : tab;
  const notes = [...new Set([...(report?.notes || []), ...(explained?.notes || [])])];
  const nothingChecked = report && !report.checked?.length && !report.not_checked?.length;

  return (
    <div>
      <PageHeader
        title="Safety report"
        subtitle="Allergies, illnesses, interactions, repeated ingredients and timing for your confirmed medicines."
        icon={ShieldCheck}
        actions={<Button variant="secondary" icon={RefreshCw} onClick={load}>Refresh</Button>}
      />
      <Disclaimer className="mb-4" />
      {error && <Alert tone="error" className="mb-4" title="Could not load the safety report">{error}</Alert>}
      {report === null && !error ? (
        <PageLoader text="Checking your medicines…" />
      ) : report && (
        <>
          {nothingChecked && (
            <Alert tone="warning" className="mb-4" title="No confirmed medicines were checked">
              Only confirmed medicines count in the safety check. <Link to="/prescriptions" className="font-medium underline">Check a prescription</Link> or <Link to="/medicines" className="font-medium underline">see my medicines</Link>.
            </Alert>
          )}
          <div className="mb-4 inline-flex rounded-lg bg-slate-100 p-1">
            {[['explained', 'Simple explanations'], ['full', 'Full report']].map(([k, label]) => (
              <button key={k} onClick={() => setTab(k)} className={cx('rounded-md px-4 py-1.5 text-sm font-medium transition', view === k ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700')}>{label}</button>
            ))}
          </div>
          {view === 'explained' ? (
            explained ? <Explained ex={explained} /> : (
              <Card className="flex items-center gap-3 p-6 text-sm text-slate-600"><Spinner /> Writing the explanations in simple words. This can take up to a minute the first time.</Card>
            )
          ) : (
            <>
              {exError && <Alert tone="warning" className="mb-4" title="Simple explanations are not available">The standard report is shown instead. {exError}</Alert>}
              <FullReport r={report} />
            </>
          )}
          <Card className="mt-6">
            <CardHeader title="Notes" subtitle="Always read every note." />
            <ul className="list-disc space-y-1.5 p-5 pl-9 text-sm text-slate-700">
              {notes.length ? notes.map((n, i) => <li key={i}>{n}</li>) : <li>No notes were returned by the backend.</li>}
            </ul>
          </Card>
        </>
      )}
    </div>
  );
}
