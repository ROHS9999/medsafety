import { HeartPulse } from 'lucide-react';
import CrudPage from '../components/CrudPage';
import { Alert, Badge, LevelBadge } from '../components/ui';
import { api } from '../api/endpoints';
import { fmtDate, todayISO } from '../utils';

const SEVERITY = ['mild', 'moderate', 'severe'].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) }));

const fields = [
  { name: 'name', label: 'Illness', required: true, full: true, placeholder: 'e.g. Asthma, Type 2 diabetes' },
  {
    name: 'acuity_type', label: 'Type', required: true,
    options: [{ value: 'acute', label: 'Acute (short-term, it heals)' }, { value: 'chronic', label: 'Chronic (long-term)' }],
    type: 'select',
  },
  { name: 'severity', label: 'Severity', type: 'select', options: SEVERITY },
  { name: 'status', label: 'Status', type: 'select', required: true, options: [{ value: 'ongoing', label: 'Ongoing' }, { value: 'resolved', label: 'Resolved' }] },
  { name: 'diagnosed_date', label: 'Diagnosed on', type: 'date' },
  { name: 'resolved_date', label: 'Resolved on', type: 'date' },
];

const columns = [
  { key: 'name', label: 'Illness', render: (c) => <span className="font-medium text-slate-900">{c.name}</span> },
  { key: 'acuity_type', label: 'Type', render: (c) => (c.acuity_type === 'chronic' ? 'Long-term (chronic)' : 'Short-term (acute)') },
  { key: 'severity', label: 'Severity', render: (c) => (c.severity ? <LevelBadge level={c.severity} /> : '—') },
  { key: 'status', label: 'Status', render: (c) => <Badge tone={c.status === 'resolved' ? 'green' : 'amber'}>{c.status}</Badge> },
  { key: 'diagnosed_date', label: 'Diagnosed', render: (c) => fmtDate(c.diagnosed_date) },
  { key: 'resolved_date', label: 'Resolved', render: (c) => fmtDate(c.resolved_date) },
];

export default function Conditions() {
  return (
    <CrudPage
      title="Medical conditions"
      subtitle="Illnesses used by the safety check."
      icon={HeartPulse}
      noun="Condition"
      resource={api.conditions}
      fields={fields}
      columns={columns}
      defaults={{ status: 'ongoing', acuity_type: 'chronic' }}
      emptyText="Add the person's illnesses so medicines can be checked against them."
      filters={[{
        name: 'status', param: 'status', label: 'Show', type: 'select',
        options: [{ value: '', label: 'All illnesses' }, { value: 'ongoing', label: 'Ongoing' }, { value: 'resolved', label: 'Resolved' }],
      }]}
      rowActions={[{
        label: 'Mark resolved',
        show: (c) => c.status !== 'resolved',
        transform: (p) => ({ ...p, status: 'resolved', resolved_date: p.resolved_date || todayISO() }),
        success: 'Condition marked as resolved.',
      }]}
      validate={(p) => (p.diagnosed_date && p.resolved_date && p.resolved_date < p.diagnosed_date ? 'The resolved date cannot be before the diagnosed date.' : '')}
      intro={
        <Alert tone="info" className="mb-4">
          Acute means short-term (it heals). Chronic means long-term. A resolved short-term illness is ignored by the safety check; a long-term one is not.
        </Alert>
      }
    />
  );
}
