import { useState } from 'react';
import { Alert, Button, Field, Input } from './ui';

const text = (v) => {
  const t = (v ?? '').toString().trim();
  return t === '' ? null : t;
};

/**
 * Add / fix a medicine. PUT replaces the whole medicine, so every field is sent.
 * For a medicine the reader was unsure about, the person must tick that they
 * checked the line against the photo before it can be saved as confirmed.
 */
export default function MedicineForm({ initial, problems = [], unclear = false, submitLabel, onSubmit, onCancel, saving, error }) {
  const [v, setV] = useState({
    name: initial?.name ?? '',
    strength: initial?.strength ?? '',
    dose: initial?.dose ?? '',
    frequency: initial?.frequency ?? '',
    // Pre-fill the duration from the reader's guess when nothing is confirmed yet.
    duration_days: initial?.duration_days ?? initial?.suggested_duration_days ?? '',
    start_date: initial?.start_date ?? '',
    end_date: initial?.end_date ?? '',
  });
  const [checked, setChecked] = useState(!unclear);
  const [problem, setProblem] = useState('');
  const set = (k) => (e) => setV((s) => ({ ...s, [k]: e.target.value }));

  const submit = (e) => {
    e.preventDefault();
    if (!v.name.trim()) return setProblem('Medicine name is required.');
    if (v.duration_days !== '' && (!Number.isInteger(Number(v.duration_days)) || Number(v.duration_days) < 1)) return setProblem('Duration must be a whole number of days (leave empty for long-term).');
    if (v.start_date && v.end_date && v.end_date < v.start_date) return setProblem('The end date cannot be before the start date.');
    if (!checked) return setProblem('Please tick the box to confirm you checked this line against the photo.');
    setProblem('');
    onSubmit({
      name: v.name.trim(),
      strength: text(v.strength),
      dose: text(v.dose),
      frequency: text(v.frequency),
      duration_days: v.duration_days === '' ? null : Number(v.duration_days),
      start_date: text(v.start_date),
      end_date: text(v.end_date),
    });
  };

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {unclear && (
        <Alert tone="warning" title="The reader was unsure about this line">
          {initial?.written_text && <p>On the paper: <span className="font-medium">“{initial.written_text}”</span></p>}
          {problems.length > 0 && <ul className="mt-1 list-disc pl-5">{problems.map((p, i) => <li key={i}>{p}</li>)}</ul>}
        </Alert>
      )}
      {(problem || error) && <Alert tone="error">{problem || error}</Alert>}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Medicine name" required className="sm:col-span-2"><Input value={v.name} onChange={set('name')} placeholder="e.g. Tab Paracetamol" /></Field>
        <Field label="Strength"><Input value={v.strength} onChange={set('strength')} placeholder="e.g. 500 mg" /></Field>
        <Field label="Dose"><Input value={v.dose} onChange={set('dose')} placeholder="e.g. 1 tablet" /></Field>
        <Field label="Frequency"><Input value={v.frequency} onChange={set('frequency')} placeholder="e.g. twice a day" /></Field>
        <Field label="Duration (days)" hint={initial?.duration_text ? `On the paper: “${initial.duration_text}”. Leave empty for long-term.` : 'Leave empty for long-term (no end date).'}>
          <Input type="number" min="1" value={v.duration_days} onChange={set('duration_days')} />
        </Field>
        <Field label="Start date"><Input type="date" value={v.start_date} onChange={set('start_date')} /></Field>
        <Field label="End date"><Input type="date" value={v.end_date} onChange={set('end_date')} /></Field>
      </div>
      {unclear && (
        <label className="flex items-start gap-2 text-sm text-slate-700">
          <input type="checkbox" className="mt-0.5 h-4 w-4 rounded border-slate-300 text-teal-600" checked={checked} onChange={(e) => setChecked(e.target.checked)} />
          I checked this line against the prescription photo and the values above are correct.
        </label>
      )}
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="secondary" onClick={onCancel} disabled={saving}>Cancel</Button>
        <Button type="submit" loading={saving}>{submitLabel}</Button>
      </div>
    </form>
  );
}
