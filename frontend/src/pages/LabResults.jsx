import { FlaskConical } from 'lucide-react';
import CrudPage from '../components/CrudPage';
import { Badge, levelTone } from '../components/ui';
import { api } from '../api/endpoints';
import { fmtDate, show, todayISO } from '../utils';

const fields = [
  { name: 'test_name', label: 'Test', required: true, full: true, placeholder: 'e.g. eGFR, HbA1c' },
  { name: 'value', label: 'Result', type: 'number', required: true },
  { name: 'unit', label: 'Unit', placeholder: 'e.g. mg/dL' },
  { name: 'taken_on', label: 'Taken on', type: 'date', required: true, max: todayISO(), hint: 'The date cannot be in the future.' },
  { name: 'reference_low', label: 'Normal range: low', type: 'number' },
  { name: 'reference_high', label: 'Normal range: high', type: 'number' },
];

const columns = [
  { key: 'test_name', label: 'Test', render: (l) => <span className="font-medium text-slate-900">{l.test_name}</span> },
  { key: 'value', label: 'Result', render: (l) => `${l.value}${l.unit ? ` ${l.unit}` : ''}` },
  {
    key: 'flag', label: 'Flag',
    render: (l) => (l.flag ? <Badge tone={levelTone(l.flag)}>{l.flag}</Badge> : <span className="text-slate-400">—</span>),
  },
  {
    key: 'range', label: 'Normal range',
    render: (l) => (l.reference_low === null && l.reference_high === null ? '—' : `${show(l.reference_low)} – ${show(l.reference_high)}`),
  },
  { key: 'taken_on', label: 'Taken on', render: (l) => fmtDate(l.taken_on) },
];

export default function LabResults() {
  return (
    <CrudPage
      title="Lab results"
      subtitle="Test results, newest first. The flag is shown when a normal range is given."
      icon={FlaskConical}
      noun="Result"
      resource={api.labs}
      fields={fields}
      columns={columns}
      emptyText="Add test results such as eGFR (kidney function). They help the safety check."
      filters={[
        { name: 'view', label: 'View', type: 'select', options: [{ value: '', label: 'All results' }, { value: 'latest', label: 'Latest of each test' }] },
        { name: 'test_name', param: 'test_name', label: 'Test name', type: 'text', placeholder: 'e.g. eGFR' },
      ]}
      listFn={(q) => (q.view === 'latest' ? api.labs.latest() : api.labs.list({ test_name: q.test_name }))}
      validate={(p) => (p.taken_on > todayISO() ? 'The date cannot be in the future.' : '')}
    />
  );
}
