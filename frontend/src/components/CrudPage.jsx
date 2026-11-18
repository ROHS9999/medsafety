import { useCallback, useEffect, useState } from 'react';
import { Pencil, Plus, Search, Trash2 } from 'lucide-react';
import {
  Alert, Button, Card, ConfirmDialog, EmptyState, Field, Input, Modal, PageHeader,
  PageLoader, Select, Textarea, useToast,
} from './ui';

// Turn form values into the exact JSON the backend expects. PUT replaces the whole
// object, so every field is always sent (empty ones as null).
export function toPayload(fields, values) {
  const out = {};
  fields.forEach((f) => {
    const v = values[f.name];
    if (f.type === 'checkbox') out[f.name] = !!v;
    else if (f.type === 'number') out[f.name] = v === '' || v === null || v === undefined ? null : Number(v);
    else {
      const t = typeof v === 'string' ? v.trim() : v;
      out[f.name] = t === '' || t === undefined ? null : t;
    }
  });
  return out;
}

const initialValues = (fields, item, defaults) =>
  Object.fromEntries(fields.map((f) => [f.name, item?.[f.name] ?? (item ? '' : defaults[f.name] ?? (f.type === 'checkbox' ? false : ''))]));

function RecordForm({ fields, initial, defaults, validate, onSubmit, onCancel, saving, error }) {
  const [values, setValues] = useState(() => initialValues(fields, initial, defaults));
  const [problem, setProblem] = useState('');
  const set = (name, v) => setValues((s) => ({ ...s, [name]: v }));

  const submit = (e) => {
    e.preventDefault();
    const missing = fields.find((f) => f.required && (values[f.name] === '' || values[f.name] === null));
    if (missing) return setProblem(`${missing.label} is required.`);
    const payload = toPayload(fields, values);
    const msg = validate?.(payload);
    if (msg) return setProblem(msg);
    setProblem('');
    onSubmit(payload);
  };

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      {(problem || error) && <Alert tone="error">{problem || error}</Alert>}
      <div className="grid gap-4 sm:grid-cols-2">
        {fields.map((f) => (
          <Field key={f.name} label={f.label} required={f.required} hint={f.hint} className={f.full ? 'sm:col-span-2' : ''}>
            {f.type === 'select' ? (
              <Select value={values[f.name]} onChange={(e) => set(f.name, e.target.value)}>
                {!f.required && <option value="">Not set</option>}
                {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
              </Select>
            ) : f.type === 'textarea' ? (
              <Textarea value={values[f.name]} onChange={(e) => set(f.name, e.target.value)} placeholder={f.placeholder} />
            ) : (
              <Input
                type={f.type || 'text'}
                step={f.type === 'number' ? 'any' : undefined}
                max={f.max}
                value={values[f.name]}
                onChange={(e) => set(f.name, e.target.value)}
                placeholder={f.placeholder}
              />
            )}
          </Field>
        ))}
      </div>
      <div className="flex justify-end gap-2 pt-2">
        <Button variant="secondary" onClick={onCancel} disabled={saving}>Cancel</Button>
        <Button type="submit" loading={saving}>Save</Button>
      </div>
    </form>
  );
}

/**
 * Generic list + add / edit / delete screen used for conditions, allergies,
 * lab results and doctors.
 */
export default function CrudPage({
  title, subtitle, icon, noun, resource, fields, columns, defaults = {}, filters = [],
  listFn, rowActions = [], validate, emptyText, intro,
}) {
  const toast = useToast();
  const [items, setItems] = useState(null);
  const [error, setError] = useState('');
  const [query, setQuery] = useState(() => Object.fromEntries(filters.map((f) => [f.name, f.defaultValue ?? ''])));
  const [editing, setEditing] = useState(null); // null = closed, {} = new, item = edit
  const [saving, setSaving] = useState(false);
  const [formError, setFormError] = useState('');
  const [deleting, setDeleting] = useState(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setError('');
      const params = Object.fromEntries(filters.filter((f) => f.param).map((f) => [f.param, query[f.name]]));
      setItems(listFn ? await listFn(query) : await resource.list(params));
    } catch (e) {
      setError(e.message);
      setItems([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query]);

  useEffect(() => {
    const hasText = filters.some((f) => f.type === 'text');
    const t = setTimeout(load, hasText ? 300 : 0);
    return () => clearTimeout(t);
  }, [load]); // eslint-disable-line react-hooks/exhaustive-deps

  const save = async (payload) => {
    setSaving(true);
    setFormError('');
    try {
      if (editing?.id) await resource.update(editing.id, payload);
      else await resource.create(payload);
      toast.success(`${noun} ${editing?.id ? 'updated' : 'added'}.`);
      setEditing(null);
      load();
    } catch (e) {
      setFormError(e.message);
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    setBusy(true);
    try {
      await resource.remove(deleting.id);
      toast.success(`${noun} deleted.`);
      setDeleting(null);
      load();
    } catch (e) {
      toast.error(e.message);
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (action, item) => {
    try {
      await resource.update(item.id, action.transform(toPayload(fields, initialValues(fields, item, {}))));
      toast.success(action.success);
      load();
    } catch (e) {
      toast.error(e.message);
    }
  };

  return (
    <div>
      <PageHeader
        title={title}
        subtitle={subtitle}
        icon={icon}
        actions={<Button icon={Plus} onClick={() => { setFormError(''); setEditing({}); }}>Add {noun.toLowerCase()}</Button>}
      />
      {intro}
      <Card>
        {filters.length > 0 && (
          <div className="flex flex-wrap items-end gap-3 border-b border-slate-100 px-5 py-4">
            {filters.map((f) => (
              <Field key={f.name} label={f.label} className="w-full sm:w-64">
                {f.type === 'select' ? (
                  <Select value={query[f.name]} onChange={(e) => setQuery((q) => ({ ...q, [f.name]: e.target.value }))}>
                    {f.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                  </Select>
                ) : (
                  <div className="relative">
                    <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
                    <Input className="pl-9" placeholder={f.placeholder} value={query[f.name]} onChange={(e) => setQuery((q) => ({ ...q, [f.name]: e.target.value }))} />
                  </div>
                )}
              </Field>
            ))}
          </div>
        )}
        {error && <div className="p-5"><Alert tone="error" title="Could not load the list">{error}</Alert></div>}
        {items === null ? (
          <PageLoader />
        ) : items.length === 0 && !error ? (
          <EmptyState
            icon={icon}
            title={`No ${noun.toLowerCase()} records found`}
            text={emptyText}
            action={<Button icon={Plus} onClick={() => { setFormError(''); setEditing({}); }}>Add {noun.toLowerCase()}</Button>}
          />
        ) : (
          items.length > 0 && (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-sm">
                <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500">
                  <tr>
                    {columns.map((c) => <th key={c.key} className="px-5 py-3 font-medium">{c.label}</th>)}
                    <th className="px-5 py-3 text-right font-medium">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {items.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50/60">
                      {columns.map((c) => (
                        <td key={c.key} className="px-5 py-3 align-top text-slate-700">{c.render ? c.render(item) : (item[c.key] ?? '—')}</td>
                      ))}
                      <td className="px-5 py-3 align-top">
                        <div className="flex items-center justify-end gap-1">
                          {rowActions.filter((a) => a.show(item)).map((a) => (
                            <Button key={a.label} size="sm" variant="secondary" onClick={() => runAction(a, item)}>{a.label}</Button>
                          ))}
                          <Button size="sm" variant="ghost" icon={Pencil} onClick={() => { setFormError(''); setEditing(item); }} aria-label={`Edit ${noun}`} />
                          <Button size="sm" variant="ghost" icon={Trash2} className="text-red-600 hover:bg-red-50" onClick={() => setDeleting(item)} aria-label={`Delete ${noun}`} />
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
      </Card>

      <Modal open={!!editing} onClose={() => !saving && setEditing(null)} title={editing?.id ? `Edit ${noun.toLowerCase()}` : `Add ${noun.toLowerCase()}`}>
        {editing && (
          <RecordForm
            key={editing.id || 'new'}
            fields={fields}
            initial={editing.id ? editing : null}
            defaults={defaults}
            validate={validate}
            onSubmit={save}
            onCancel={() => setEditing(null)}
            saving={saving}
            error={formError}
          />
        )}
      </Modal>

      <ConfirmDialog
        open={!!deleting}
        danger
        loading={busy}
        title={`Delete ${noun.toLowerCase()}?`}
        message="This cannot be undone."
        confirmLabel="Delete"
        onConfirm={remove}
        onCancel={() => setDeleting(null)}
      />
    </div>
  );
}
