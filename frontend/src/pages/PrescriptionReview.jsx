import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ArrowLeft, CircleCheck, Pencil, Plus, RefreshCw, ShieldCheck, Trash2 } from 'lucide-react';
import { api } from '../api/endpoints';
import MedicineForm from '../components/MedicineForm';
import PrescriptionFile from '../components/PrescriptionFile';
import SaltEditor from '../components/SaltEditor';
import {
  Alert, Badge, Button, Card, CardHeader, ConfirmDialog, Disclaimer, EmptyState, Modal, PageLoader, Spinner, useToast,
} from '../components/ui';
import { fmtDate, show } from '../utils';

const POLL_MS = 4000;
const MAX_POLLS = 45; // about 3 minutes

function MedicineCard({ m, onConfirm, onEdit, onDelete, onSalt, busy }) {
  const status = m.unclear ? <Badge tone="red">Needs fixing</Badge> : m.confirmed ? <Badge tone="green">Confirmed</Badge> : <Badge tone="amber">Not checked yet</Badge>;
  return (
    <div className={`rounded-xl border p-4 ${m.unclear ? 'border-red-200 bg-red-50/40' : 'border-slate-200 bg-white'}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 className="font-semibold text-slate-900">{m.name}</h3>
        {status}
      </div>
      {m.written_text && (
        <p className="mt-2 rounded-lg bg-slate-100 px-3 py-2 text-sm text-slate-600">
          <span className="text-xs font-semibold uppercase tracking-wide text-slate-400">On the paper</span><br />“{m.written_text}”
        </p>
      )}
      <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-sm sm:grid-cols-4">
        <div><dt className="text-xs text-slate-500">Strength</dt><dd>{show(m.strength)}</dd></div>
        <div><dt className="text-xs text-slate-500">Dose</dt><dd>{show(m.dose)}</dd></div>
        <div><dt className="text-xs text-slate-500">Frequency</dt><dd>{show(m.frequency)}</dd></div>
        <div>
          <dt className="text-xs text-slate-500">Duration</dt>
          <dd>{m.duration_days ? `${m.duration_days} days` : m.duration_text ? `${m.duration_text}${m.confirmed ? ' (long-term)' : ''}` : '—'}</dd>
        </div>
      </dl>
      {(m.start_date || m.end_date) && <p className="mt-2 text-xs text-slate-500">{fmtDate(m.start_date)} → {fmtDate(m.end_date)}</p>}
      {m.problems?.length > 0 && (
        <ul className="mt-3 space-y-1 text-sm text-red-700">
          {m.problems.map((p, i) => <li key={i} className="flex gap-2"><span aria-hidden>•</span>{p}</li>)}
        </ul>
      )}
      <div className="mt-4 flex flex-wrap gap-2">
        {/* An unclear medicine cannot be confirmed as read: it must be fixed first. */}
        {!m.confirmed && !m.unclear && <Button size="sm" icon={CircleCheck} onClick={() => onConfirm(m)} loading={busy === m.id}>Confirm as read</Button>}
        <Button size="sm" variant="secondary" icon={Pencil} onClick={() => onEdit(m)}>{m.confirmed ? 'Edit' : 'Fix and confirm'}</Button>
        <Button size="sm" variant="ghost" icon={Trash2} className="text-red-600 hover:bg-red-50" onClick={() => onDelete(m)}>Delete</Button>
      </div>
      {m.confirmed && (
        <div className="mt-4 border-t border-slate-100 pt-3">
          <p className="mb-1.5 text-xs font-medium text-slate-500">
            Active ingredient (salt){m.half_life_hours ? ` · half-life ${m.half_life_hours} h` : ''}
          </p>
          <SaltEditor key={`${m.id}-${m.salt_name}`} medicine={m} onSaved={onSalt} />
        </div>
      )}
    </div>
  );
}

export default function PrescriptionReview() {
  const { id } = useParams();
  const toast = useToast();
  const [rx, setRx] = useState(null);
  const [meds, setMeds] = useState(null);
  const [doctor, setDoctor] = useState(null);
  const [error, setError] = useState('');
  const [timedOut, setTimedOut] = useState(false);
  const [pollKey, setPollKey] = useState(0);
  const [busy, setBusy] = useState(null);
  const [editing, setEditing] = useState(null); // medicine | {} for add
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [deleting, setDeleting] = useState(null);
  const [rereadAsk, setRereadAsk] = useState(false);
  const [rereading, setRereading] = useState(false);
  const [ticked, setTicked] = useState(false);
  const [finishing, setFinishing] = useState(false);

  const loadMeds = useCallback(() => api.prescriptions.medicines(id).then(setMeds), [id]);

  // Load the prescription, and poll every few seconds while it is still being read.
  useEffect(() => {
    let stop = false;
    let timer;
    let polls = 0;
    setTimedOut(false);
    const tick = async () => {
      try {
        const p = await api.prescriptions.get(id);
        if (stop) return;
        setRx(p);
        if (p.reading_status === 'reading') {
          polls += 1;
          if (polls >= MAX_POLLS) return setTimedOut(true);
          timer = setTimeout(tick, POLL_MS);
        } else {
          await loadMeds();
        }
      } catch (e) {
        if (!stop) setError(e.message);
      }
    };
    tick();
    return () => { stop = true; clearTimeout(timer); };
  }, [id, pollKey, loadMeds]);

  useEffect(() => {
    if (rx?.doctor_id) api.doctors.list().then((l) => setDoctor(l.find((d) => d.id === rx.doctor_id) || null)).catch(() => {});
  }, [rx?.doctor_id]);

  const confirmOne = async (m) => {
    setBusy(m.id);
    try {
      await api.medicines.confirm(m.id);
      await loadMeds();
    } catch (e) {
      toast.error(e.message); // 409: flagged, tells the person what to do
      if (e.status === 409) setEditing(m);
    } finally {
      setBusy(null);
    }
  };

  const saveMedicine = async (payload) => {
    setSaving(true);
    setFormError('');
    try {
      if (editing?.id) await api.medicines.update(editing.id, payload, true); // fix and confirm in one step
      else await api.prescriptions.addMedicine(id, payload); // added by hand counts as confirmed
      toast.success(editing?.id ? 'Medicine saved and confirmed.' : 'Medicine added.');
      setEditing(null);
      await loadMeds();
    } catch (e) {
      setFormError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const removeMedicine = async () => {
    setBusy(deleting.id);
    try {
      await api.medicines.remove(deleting.id);
      toast.success('Medicine deleted.');
      setDeleting(null);
      await loadMeds();
    } catch (e) {
      toast.error(e.message);
    } finally {
      setBusy(null);
    }
  };

  const reread = async () => {
    setRereading(true);
    try {
      const p = await api.prescriptions.reread(id); // answers at once with 202
      setRx(p);
      setMeds(null);
      setRereadAsk(false);
      setPollKey((k) => k + 1);
    } catch (e) {
      toast.error(e.message);
    } finally {
      setRereading(false);
    }
  };

  const finish = async () => {
    setFinishing(true);
    try {
      setRx(await api.prescriptions.confirm(id));
      toast.success('Prescription confirmed.');
    } catch (e) {
      toast.error(e.message); // refused while a medicine is still flagged
    } finally {
      setFinishing(false);
    }
  };

  if (error && !rx) return <Alert tone="error" title="Could not load this prescription">{error} <Link to="/prescriptions" className="underline">Back to history</Link></Alert>;
  if (!rx) return <PageLoader />;

  const reading = rx.reading_status === 'reading';
  const failed = rx.reading_status === 'failed';
  const pending = (meds || []).filter((m) => !m.confirmed || m.unclear).length;
  const canFinish = !reading && meds && pending === 0 && !rx.list_confirmed;

  return (
    <div>
      <Link to="/prescriptions" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-800"><ArrowLeft className="h-4 w-4" /> Prescription history</Link>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Check the reading</h1>
          <p className="mt-1 text-sm text-slate-500">
            Prescription of {fmtDate(rx.prescription_date)}
            {(doctor?.name || rx.doctor_as_written) && <> · {doctor?.name || rx.doctor_as_written}</>}
            {rx.notes && <> · {rx.notes}</>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {rx.list_confirmed ? <Badge tone="green">List confirmed</Badge> : <Badge tone="amber">Not confirmed yet</Badge>}
          {rx.has_file && !reading && <Button size="sm" variant="secondary" icon={RefreshCw} onClick={() => setRereadAsk(true)}>Read again</Button>}
        </div>
      </div>

      {reading && (
        <Alert tone="info" className="mb-4" title="Reading the prescription…">
          <span className="flex items-center gap-2"><Spinner className="h-4 w-4" />
            {timedOut ? 'This is taking longer than expected.' : 'This page updates by itself every few seconds.'}</span>
          {timedOut && <Button size="sm" variant="secondary" className="mt-2" onClick={() => setPollKey((k) => k + 1)}>Keep waiting</Button>}
        </Alert>
      )}
      {failed && (
        <Alert tone="error" className="mb-4" title="The reading failed">
          {rx.reading_error || 'The file could not be read.'}
          <div className="mt-2"><Button size="sm" icon={RefreshCw} onClick={reread} loading={rereading}>Try again</Button></div>
        </Alert>
      )}
      {rx.reading_status === 'none' && <Alert tone="info" className="mb-4">No file was uploaded for this prescription. Add the medicines by hand.</Alert>}
      {rx.reading_note && <Alert tone="warning" className="mb-4" title="Reading warning">{rx.reading_note}</Alert>}
      {(rx.date_as_written || rx.doctor_as_written) && (
        <p className="mb-4 text-xs text-slate-500">
          As written on the paper (not checked): {rx.date_as_written ? `date “${rx.date_as_written}”` : ''}{rx.date_as_written && rx.doctor_as_written ? ', ' : ''}{rx.doctor_as_written ? `doctor “${rx.doctor_as_written}”` : ''}
        </p>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="h-fit lg:sticky lg:top-6">
          <CardHeader title="Prescription photo" subtitle="Compare every line with the list." />
          <div className="p-4"><PrescriptionFile id={id} hasFile={rx.has_file} /></div>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader
              title="Medicines"
              subtitle="Check every line. A missing medicine is more dangerous than a wrong one, and only you can see it."
              actions={<Button size="sm" icon={Plus} onClick={() => { setFormError(''); setEditing({}); }}>Add a missing medicine</Button>}
            />
            <div className="space-y-3 p-4">
              {reading || meds === null ? (
                <PageLoader text={reading ? 'Waiting for the reading…' : 'Loading medicines…'} />
              ) : meds.length === 0 ? (
                <EmptyState title="No medicines in the list" text="If the prescription has medicines, add them by hand. Then confirm the list." />
              ) : (
                meds.map((m) => (
                  <MedicineCard
                    key={m.id}
                    m={m}
                    busy={busy}
                    onConfirm={confirmOne}
                    onEdit={(x) => { setFormError(''); setEditing(x); }}
                    onDelete={setDeleting}
                    onSalt={loadMeds}
                  />
                ))
              )}
            </div>
          </Card>

          {!reading && meds && (
            <Card>
              <div className="space-y-3 p-5">
                {rx.list_confirmed ? (
                  <>
                    <Alert tone="success" title="This list is confirmed">Only confirmed medicines count in the safety check. Set the salt of each medicine above, then open the safety report.</Alert>
                    <Link to="/safety"><Button icon={ShieldCheck}>View safety report</Button></Link>
                  </>
                ) : (
                  <>
                    {pending > 0 && <Alert tone="warning">{pending} medicine{pending > 1 ? 's' : ''} still need{pending > 1 ? '' : 's'} to be confirmed or fixed.</Alert>}
                    <label className="flex items-start gap-2 text-sm text-slate-700">
                      <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300 text-teal-600" checked={ticked} disabled={!canFinish} onChange={(e) => setTicked(e.target.checked)} />
                      Every medicine is listed and correct
                    </label>
                    <Button onClick={finish} loading={finishing} disabled={!canFinish || !ticked}>Confirm the list</Button>
                  </>
                )}
              </div>
            </Card>
          )}
          <Disclaimer />
        </div>
      </div>

      <Modal open={!!editing} onClose={() => !saving && setEditing(null)} title={editing?.id ? 'Fix medicine' : 'Add a missing medicine'} wide>
        {editing && (
          <MedicineForm
            key={editing.id || 'new'}
            initial={editing.id ? editing : null}
            unclear={!!editing.unclear}
            problems={editing.problems}
            submitLabel={editing.id ? 'Save and confirm' : 'Add medicine'}
            onSubmit={saveMedicine}
            onCancel={() => setEditing(null)}
            saving={saving}
            error={formError}
          />
        )}
      </Modal>
      <ConfirmDialog open={!!deleting} danger loading={busy === deleting?.id} title="Delete this medicine?" message={deleting && `“${deleting.name}” will be removed from this prescription.`} confirmLabel="Delete" onConfirm={removeMedicine} onCancel={() => setDeleting(null)} />
      <ConfirmDialog open={rereadAsk} loading={rereading} title="Read the file again?" message="The file is read again in the background. Check the list again afterwards." confirmLabel="Read again" onConfirm={reread} onCancel={() => setRereadAsk(false)} />
    </div>
  );
}
