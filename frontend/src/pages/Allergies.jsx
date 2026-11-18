import { ShieldAlert } from 'lucide-react';
import CrudPage from '../components/CrudPage';
import { LevelBadge } from '../components/ui';
import { api } from '../api/endpoints';

const fields = [
  { name: 'substance', label: 'Substance', required: true, full: true, placeholder: 'e.g. Penicillin, Sulpha, Aspirin' },
  { name: 'reaction', label: 'Reaction', placeholder: 'e.g. Rash, swelling' },
  {
    name: 'severity', label: 'Severity', type: 'select',
    options: ['mild', 'moderate', 'severe'].map((v) => ({ value: v, label: v[0].toUpperCase() + v.slice(1) })),
  },
];

const columns = [
  { key: 'substance', label: 'Substance', render: (a) => <span className="font-medium text-slate-900">{a.substance}</span> },
  { key: 'reaction', label: 'Reaction' },
  { key: 'severity', label: 'Severity', render: (a) => (a.severity ? <LevelBadge level={a.severity} /> : '—') },
];

export default function Allergies() {
  return (
    <CrudPage
      title="Allergies"
      subtitle="Allergies are matched against every confirmed medicine."
      icon={ShieldAlert}
      noun="Allergy"
      resource={api.allergies}
      fields={fields}
      columns={columns}
      emptyText="No allergies recorded yet. Add any known drug allergies, even mild ones."
    />
  );
}
