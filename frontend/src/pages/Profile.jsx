import { useEffect, useState } from 'react';
import { User } from 'lucide-react';
import { api } from '../api/endpoints';
import { Alert, Button, Card, Field, Input, PageHeader, PageLoader, Select, Textarea, useToast } from '../components/ui';

const BLOOD = ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-'];
const EMPTY = { full_name: '', age: '', sex: '', blood_group: '', is_pregnant: '', kidney_egfr: '', liver_note: '' };

const toForm = (p) => ({
  full_name: p.full_name ?? '',
  age: p.age ?? '',
  sex: p.sex ?? '',
  blood_group: p.blood_group ?? '',
  is_pregnant: p.is_pregnant === true ? 'yes' : p.is_pregnant === false ? 'no' : '',
  kidney_egfr: p.kidney_egfr ?? '',
  liver_note: p.liver_note ?? '',
});

export default function Profile() {
  const toast = useToast();
  const [form, setForm] = useState(null);
  const [exists, setExists] = useState(true);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    api.getProfile()
      .then((p) => setForm(toForm(p)))
      .catch((e) => {
        if (e.status === 404) { setExists(false); setForm(EMPTY); } // no profile yet: empty form
        else { setError(e.message); setForm(EMPTY); }
      });
  }, []);

  if (!form) return <PageLoader />;
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (!form.full_name.trim()) return setError('Full name is required.');
    if (form.age !== '' && (!Number.isInteger(Number(form.age)) || Number(form.age) < 0 || Number(form.age) > 130)) return setError('Age must be a whole number between 0 and 130.');
    if (form.kidney_egfr !== '' && Number.isNaN(Number(form.kidney_egfr))) return setError('eGFR must be a number.');
    setSaving(true);
    try {
      // PUT replaces everything, so every field is sent (empty ones as null).
      const saved = await api.saveProfile({
        full_name: form.full_name.trim(),
        age: form.age === '' ? null : Number(form.age),
        sex: form.sex || null,
        blood_group: form.blood_group || null,
        is_pregnant: form.is_pregnant === '' ? null : form.is_pregnant === 'yes',
        kidney_egfr: form.kidney_egfr === '' ? null : Number(form.kidney_egfr),
        liver_note: form.liver_note.trim() || null,
      });
      setForm(toForm(saved));
      setExists(true);
      toast.success('Profile saved.');
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <PageHeader title="Patient profile" subtitle="Basic details used by the safety check." icon={User} />
      {!exists && <Alert tone="info" className="mb-4" title="No profile yet">Fill in the form to create it.</Alert>}
      <Card className="max-w-3xl">
        <form onSubmit={submit} className="space-y-5 p-5" noValidate>
          {error && <Alert tone="error">{error}</Alert>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Full name" required className="sm:col-span-2"><Input value={form.full_name} onChange={set('full_name')} /></Field>
            <Field label="Age"><Input type="number" min="0" max="130" value={form.age} onChange={set('age')} /></Field>
            <Field label="Sex">
              <Select value={form.sex} onChange={set('sex')}>
                <option value="">Not set</option>
                <option value="female">Female</option>
                <option value="male">Male</option>
                <option value="other">Other</option>
              </Select>
            </Field>
            <Field label="Blood group">
              <Select value={form.blood_group} onChange={set('blood_group')}>
                <option value="">Not set</option>
                {BLOOD.map((b) => <option key={b}>{b}</option>)}
              </Select>
            </Field>
            <Field label="Pregnant" hint="Optional, but it matters for the safety check.">
              <Select value={form.is_pregnant} onChange={set('is_pregnant')}>
                <option value="">Not set</option>
                <option value="no">No</option>
                <option value="yes">Yes</option>
              </Select>
            </Field>
            <Field label="Kidney value (eGFR)" hint="Optional, but it matters for the safety check.">
              <Input type="number" step="any" value={form.kidney_egfr} onChange={set('kidney_egfr')} />
            </Field>
            <Field label="Liver note" className="sm:col-span-2">
              <Textarea value={form.liver_note} onChange={set('liver_note')} placeholder="Anything about liver health that a doctor should know" />
            </Field>
          </div>
          <div className="flex justify-end"><Button type="submit" loading={saving}>Save profile</Button></div>
        </form>
      </Card>
    </div>
  );
}
