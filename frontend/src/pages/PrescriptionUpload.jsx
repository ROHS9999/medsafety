import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { FileUp, Upload } from 'lucide-react';
import { api } from '../api/endpoints';
import { Alert, Button, Card, Field, Input, PageHeader, Select, Textarea, cx, useToast } from '../components/ui';
import { todayISO } from '../utils';

const MAX = 10 * 1024 * 1024;

export default function PrescriptionUpload() {
  const navigate = useNavigate();
  const toast = useToast();
  const inputRef = useRef(null);
  const [doctors, setDoctors] = useState([]);
  const [date, setDate] = useState(todayISO());
  const [doctorId, setDoctorId] = useState('');
  const [notes, setNotes] = useState('');
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [drag, setDrag] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => { api.doctors.list().then(setDoctors).catch(() => {}); }, []);
  useEffect(() => () => preview && URL.revokeObjectURL(preview), [preview]);

  const pick = (f) => {
    if (!f) return;
    if (!(f.type.startsWith('image/') || f.type === 'application/pdf')) return setError('Please choose a photo or a PDF.');
    if (f.size > MAX) return setError('The file is larger than 10 MB. Please choose a smaller file.');
    setError('');
    setFile(f);
    setPreview(f.type.startsWith('image/') ? URL.createObjectURL(f) : null);
  };

  const submit = async (e) => {
    e.preventDefault();
    if (!file) return setError('Choose the prescription photo or PDF first.');
    if (!date) return setError('Prescription date is required.');
    if (date > todayISO()) return setError('The prescription date cannot be in the future.');
    setSaving(true);
    setError('');
    try {
      const form = new FormData();
      form.append('prescription_date', date);
      if (doctorId) form.append('doctor_id', doctorId); // do not send doctor_id when there is none
      if (notes.trim()) form.append('notes', notes.trim());
      form.append('file', file); // no Content-Type header: the browser adds the boundary
      const created = await api.prescriptions.create(form);
      toast.success('Prescription uploaded. Reading has started.');
      navigate(`/prescriptions/${created.id}`);
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <PageHeader title="Upload a prescription" subtitle="Upload a photo or PDF (up to 10 MB). It is read in the background, then you check every line." icon={Upload} />
      <Card className="max-w-3xl">
        <form onSubmit={submit} className="space-y-5 p-5" noValidate>
          {error && <Alert tone="error">{error}</Alert>}
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files?.[0]); }}
            onClick={() => inputRef.current?.click()}
            className={cx('flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed px-6 py-10 text-center transition', drag ? 'border-teal-500 bg-teal-50' : 'border-slate-300 hover:border-teal-400 hover:bg-slate-50')}
          >
            <input ref={inputRef} type="file" accept="image/*,application/pdf" className="hidden" onChange={(e) => pick(e.target.files?.[0])} />
            {preview ? (
              <img src={preview} alt="Selected prescription" className="max-h-64 rounded-lg object-contain" />
            ) : (
              <FileUp className="h-10 w-10 text-slate-400" />
            )}
            <p className="mt-3 text-sm font-medium text-slate-700">{file ? file.name : 'Click to choose a file, or drop it here'}</p>
            <p className="mt-1 text-xs text-slate-500">{file ? `${(file.size / 1024 / 1024).toFixed(2)} MB` : 'Photo or PDF, up to 10 MB'}</p>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Prescription date" required><Input type="date" max={todayISO()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
            <Field label="Doctor (optional)">
              <Select value={doctorId} onChange={(e) => setDoctorId(e.target.value)}>
                <option value="">No doctor selected</option>
                {doctors.map((d) => <option key={d.id} value={d.id}>{d.name}{d.speciality ? ` – ${d.speciality}` : ''}</option>)}
              </Select>
            </Field>
            <Field label="Notes (optional)" className="sm:col-span-2"><Textarea value={notes} onChange={(e) => setNotes(e.target.value)} /></Field>
          </div>
          <Alert tone="info">The AI reading sends the file to Google and the free tier may keep it. Use fake patients only.</Alert>
          <div className="flex justify-end"><Button type="submit" icon={Upload} loading={saving}>Upload and read</Button></div>
        </form>
      </Card>
    </div>
  );
}
