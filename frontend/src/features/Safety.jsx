import { useState } from 'react'
import { Bot } from 'lucide-react'
import { useFetch } from '../hooks/useFetch.js'
import { safety } from '../api/endpoints.js'
import { Card, Skeleton, Empty, ErrorBox, SeverityBadge, Disclaimer } from '../components/ui/kit.jsx'

const List = ({ title, items }) => items?.length > 0 && (
  <Card title={title}><ul className="list-disc pl-5 space-y-1">{items.map((x, i) => <li key={i}>{typeof x === 'string' ? x : [x.name || x.medicine, x.reason].filter(Boolean).join(': ')}</li>)}</ul></Card>)

export default function Safety() {
  const [tab, setTab] = useState('findings')
  const ex = useFetch(() => safety.explain(), []), raw = useFetch(() => safety.check(), []), alt = useFetch(() => safety.alternatives(), [])
  const [showStd, setShowStd] = useState({})
  return (
    <div>
      <h1 className="text-4xl mb-1">Safety result</h1>
      <p className="text-muted mb-4">What the check found among your confirmed medicines.</p>
      <div role="tablist" className="flex gap-1 bg-surface2 rounded-ctl p-1 mb-5 overflow-x-auto">
        {[['findings', 'Findings'], ['details', 'Details'], ['alt', 'Alternatives']].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`flex-1 px-4 rounded-ctl font-semibold whitespace-nowrap ${tab === k ? 'bg-surface shadow-card' : 'text-muted'}`}>{l}</button>))}</div>

      {tab === 'findings' && <>
        {ex.loading && <><p role="status" className="mb-3 font-medium">Checking your medicines. The first time this can take up to a minute.</p><Skeleton /></>}
        {ex.error && <ErrorBox message={ex.error} retry={ex.reload} />}
        {ex.data && <div className="grid gap-4">
          <Card title="Summary"><p>{ex.data.summary}</p></Card>
          {ex.data.findings.length === 0 && <Empty title="No warning found among the checked medicines" text="This does not mean everything is fine. See what was not checked below." />}
          {ex.data.findings.map((f, i) => (
            <Card key={i} lift><div className="flex flex-wrap items-center gap-2 mb-2 pr-14"><SeverityBadge text={f.severity} /><span className="text-sm text-muted capitalize">{f.kind}</span></div>
              <h3 className="text-xl">{f.title}</h3><p className="mt-1">{f.explanation}</p>
              {f.explained_by_ai && <p className="mt-2 text-sm flex items-center gap-1 text-muted"><Bot size={16} aria-hidden="true" />Reworded by AI
                <button className="underline ml-2" aria-expanded={!!showStd[i]} onClick={() => setShowStd({ ...showStd, [i]: !showStd[i] })}>{showStd[i] ? 'Hide' : 'Show'} standard message</button></p>}
              {showStd[i] && <p className="mt-2 bg-surface2 rounded-ctl p-3 text-sm">{f.standard_message}</p>}
              {f.source && <p className="text-sm text-muted mt-2">Source: {f.source}</p>}</Card>))}
          <List title="Notes" items={ex.data.notes} />
        </div>}</>}

      {tab === 'details' && <>
        {raw.loading && <Skeleton />}{raw.error && <ErrorBox message={raw.error} retry={raw.reload} />}
        {raw.data && <div className="grid gap-4">
          <List title="Not checked" items={raw.data.not_checked} /><List title="Notes" items={raw.data.notes} />
          <List title="Checked" items={raw.data.checked} /><List title="Allergy warnings" items={raw.data.allergy_warnings?.map((w) => w.message || JSON.stringify(w))} />
          <List title="Illnesses counted" items={raw.data.conditions_counted} /><List title="Illnesses ignored (finished)" items={raw.data.conditions_ignored} />
          {raw.data.not_checked?.length === 0 && <p className="text-muted">Nothing was left out of the check.</p>}
        </div>}</>}

      {tab === 'alt' && <>
        {alt.loading && <Skeleton />}{alt.error && <ErrorBox message={alt.error} retry={alt.reload} />}
        {alt.data?.length === 0 && <Empty title="No options to discuss" text="Nothing came up that needs a different option." />}
        {alt.data && <div className="grid gap-4">{alt.data.map((a) => (
          <Card key={a.medicine_id} title={a.medicine}><p className="font-semibold">Ask your doctor about these options:</p>
            <ul className="list-disc pl-5">{a.options?.map((o, i) => <li key={i}>{typeof o === 'string' ? o : o.name || JSON.stringify(o)}</li>)}</ul><p className="text-muted mt-2">{a.message}</p></Card>))}</div>}</>}
      <Disclaimer />
    </div>)
}
