import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Pill, ShieldCheck, Upload } from 'lucide-react';
import { api } from '../api/endpoints';
import SaltEditor from '../components/SaltEditor';
import { Alert, Button, Card, EmptyState, PageHeader, PageLoader } from '../components/ui';
import { fmtDate, show } from '../utils';

export default function MyMedicines() {
  const [items, setItems] = useState(null);
  const [error, setError] = useState('');

  const load = () => api.medicines.current().then(setItems).catch((e) => { setError(e.message); setItems([]); });
  useEffect(() => { load(); }, []);

  return (
    <div>
      <PageHeader
        title="My medicines"
        subtitle="Medicines you take now: confirmed and not finished."
        icon={Pill}
        actions={<Link to="/safety"><Button icon={ShieldCheck}>Safety report</Button></Link>}
      />
      {error && <Alert tone="error" className="mb-4">{error}</Alert>}
      {items === null ? <PageLoader /> : items.length === 0 && !error ? (
        <Card>
          <EmptyState
            icon={Pill}
            title="No current medicines"
            text="Medicines appear here once you have confirmed them on a prescription."
            action={<Link to="/prescriptions/new"><Button icon={Upload}>Upload prescription</Button></Link>}
          />
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {items.map((m) => (
            <Card key={m.id} className="p-5">
              <div className="flex items-start justify-between gap-2">
                <h3 className="font-semibold text-slate-900">{m.name}</h3>
                <Link to={`/prescriptions/${m.prescription_id}`} className="text-xs font-medium text-teal-700 hover:underline">Prescription</Link>
              </div>
              <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm">
                <div><dt className="text-xs text-slate-500">Strength</dt><dd>{show(m.strength)}</dd></div>
                <div><dt className="text-xs text-slate-500">Dose</dt><dd>{show(m.dose)}</dd></div>
                <div><dt className="text-xs text-slate-500">Frequency</dt><dd>{show(m.frequency)}</dd></div>
                <div><dt className="text-xs text-slate-500">Duration</dt><dd>{m.duration_days ? `${m.duration_days} days` : show(m.duration_text) === '—' ? 'Long-term' : m.duration_text}</dd></div>
                <div><dt className="text-xs text-slate-500">Started</dt><dd>{fmtDate(m.start_date)}</dd></div>
                <div><dt className="text-xs text-slate-500">Ends</dt><dd>{fmtDate(m.end_date)}</dd></div>
              </dl>
              <div className="mt-4 border-t border-slate-100 pt-3">
                <p className="mb-1.5 text-xs font-medium text-slate-500">Active ingredient (salt){m.half_life_hours ? ` · half-life ${m.half_life_hours} h` : ''}</p>
                <SaltEditor key={`${m.id}-${m.salt_name}`} medicine={m} onSaved={load} />
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
