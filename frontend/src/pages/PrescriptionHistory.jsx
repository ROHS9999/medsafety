import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { History, Trash2, Upload } from 'lucide-react';
import { api } from '../api/endpoints';
import { Alert, Badge, Button, Card, ConfirmDialog, EmptyState, Field, PageHeader, PageLoader, Select, useToast } from '../components/ui';
import { fmtDate } from '../utils';

const STATUS = {
  none: ['slate', 'No file'],
  reading: ['sky', 'Reading…'],
  ready: ['green', 'Read'],
  failed: ['red', 'Failed'],
};

export default function PrescriptionHistory() {
  const toast = useToast();
  const [items, setItems] = useState(null);
  const [doctors, setDoctors] = useState([]);
  const [doctorId, setDoctorId] = useState('');
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api.doctors.list().then(setDoctors).catch(() => {}); }, []);

  const load = () =>
    api.prescriptions.list({ doctor_id: doctorId })
      .then((l) => { setItems(l); setError(''); })
      .catch((e) => { setError(e.message); setItems([]); });
  useEffect(() => { load(); }, [doctorId]); // eslint-disable-line react-hooks/exhaustive-deps

  const remove = async () => {
    setBusy(true);
    try {
      await api.prescriptions.remove(deleting.id);
      toast.success('Prescription deleted.');
      setDeleting(null);
      load();
    } catch (e) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  };

  const doctorName = (p) => doctors.find((d) => d.id === p.doctor_id)?.name || p.doctor_as_written || '—';

  return (
    <div>
      <PageHeader
        title="Prescription history"
        subtitle="Newest first."
        icon={History}
        actions={<Link to="/prescriptions/new"><Button icon={Upload}>Upload prescription</Button></Link>}
      />
      <Card>
        <div className="border-b border-slate-100 px-5 py-4">
          <Field label="Doctor" className="w-full sm:w-64">
            <Select value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
              <option value="">All doctors</option>
              {doctors.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </Select>
          </Field>
        </div>
        {error && <div className="p-5"><Alert tone="error">{error}</Alert></div>}
        {items === null ? <PageLoader /> : items.length === 0 && !error ? (
          <EmptyState icon={History} title="No prescriptions yet" text="Upload a prescription photo to start." action={<Link to="/prescriptions/new"><Button icon={Upload}>Upload prescription</Button></Link>} />
        ) : (
          items.length > 0 && (
            <ul className="divide-y divide-slate-100">
              {items.map((p) => {
                const [tone, label] = STATUS[p.reading_status] || ['slate', p.reading_status];
                return (
                  <li key={p.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-4 hover:bg-slate-50/60">
                    <Link to={`/prescriptions/${p.id}`} className="min-w-0 flex-1">
                      <p className="font-medium text-slate-900">{fmtDate(p.prescription_date)}</p>
                      <p className="mt-0.5 truncate text-sm text-slate-500">{doctorName(p)}{p.notes ? ` · ${p.notes}` : ''}</p>
                    </Link>
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge tone={tone}>{label}</Badge>
                      <Badge tone={p.list_confirmed ? 'green' : 'amber'}>{p.list_confirmed ? 'List confirmed' : 'Not confirmed'}</Badge>
                      <Link to={`/prescriptions/${p.id}`}><Button size="sm" variant="secondary">{p.list_confirmed ? 'Open' : 'Check'}</Button></Link>
                      <Button size="sm" variant="ghost" icon={Trash2} className="text-red-600 hover:bg-red-50" aria-label="Delete prescription" onClick={() => setDeleting(p)} />
                    </div>
                  </li>
                );
              })}
            </ul>
          )
        )}
      </Card>
      <ConfirmDialog
        open={!!deleting}
        danger
        loading={busy}
        title="Delete this prescription?"
        message="The prescription, its file and its medicines will be deleted. This cannot be undone."
        confirmLabel="Delete"
        onConfirm={remove}
        onCancel={() => setDeleting(null)}
      />
    </div>
  );
}
