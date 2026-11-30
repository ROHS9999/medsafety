import { useState } from 'react'
import { Pencil, Trash2, Plus } from 'lucide-react'
import { useFetch } from '../hooks/useFetch.js'
import { useToast } from '../context/AppContext.jsx'
import { Button, Card, Field, Modal, Confirm, Skeleton, Empty, ErrorBox, SeverityBadge, Disclaimer } from '../components/ui/kit.jsx'

// One screen for lists with add / edit / delete. Each page below only supplies its fields.
export default function CrudPage({ title, intro, noun, api, fields, primary, secondary }) {
  const toast = useToast()
  const { data, error, loading, reload } = useFetch(() => api.list(), [])
  const [edit, setEdit] = useState(null), [form, setForm] = useState({}), [errs, setErrs] = useState({})
  const [del, setDel] = useState(null), [busy, setBusy] = useState(false)
  const open = (row) => { setEdit(row || {}); setForm(row ? { ...row } : Object.fromEntries(fields.filter((f) => f.default).map((f) => [f.name, f.default]))); setErrs({}) }
  const save = async (e) => {
    e.preventDefault()
    const bad = {}; fields.forEach((f) => { if (f.required && !String(form[f.name] ?? '').trim()) bad[f.name] = 'This is required.' })
    if (form.status === 'ongoing' && form.resolved_date) bad.resolved_date = 'An ongoing illness cannot have a resolved date.'
    if (form.resolved_date && form.diagnosed_date && form.resolved_date < form.diagnosed_date) bad.resolved_date = 'Resolved date cannot be before diagnosed date.'
    if (form.phone && !/^[0-9+\-() ]{7,20}$/.test(form.phone)) bad.phone = 'Use digits, + - ( ) and spaces, 7 to 20 characters.'
    setErrs(bad); if (Object.keys(bad).length) return
    const body = {}; fields.forEach((f) => { if (form[f.name] !== '' && form[f.name] != null) body[f.name] = form[f.name] })
    setBusy(true)
    try { edit.id ? await api.update(edit.id, body) : await api.create(body); toast('Saved'); setEdit(null); reload() }
    catch (x) { toast(x.message, 'err'); setErrs({ _: x.message }) } finally { setBusy(false) }
  }
  const remove = async () => {
    setBusy(true)
    try { await api.remove(del.id); toast('Deleted'); setDel(null); reload() } catch (x) { toast(x.message, 'err') } finally { setBusy(false) }
  }
  return (
    <div>
      <div className="flex flex-wrap items-end justify-between gap-3 mb-5">
        <div><h1 className="text-4xl">{title}</h1><p className="text-muted max-w-xl">{intro}</p></div>
        <Button onClick={() => open()}><Plus size={18} aria-hidden="true" />Add {noun}</Button></div>
      {loading && <Skeleton />}
      {error && <ErrorBox message={error} retry={reload} />}
      {data && data.length === 0 && <Empty title={`No ${noun}s yet`} text={`Add your first ${noun} so the safety check has the full picture.`} action={<Button onClick={() => open()}>Add {noun}</Button>} />}
      <ul className="grid gap-3 md:grid-cols-2">
        {data?.map((r, i) => (
          <li key={r.id} style={{ animationDelay: `${i * 50}ms` }} className="rise">
            <Card lift>
              <p className="text-xl font-display pr-16">{r[primary]}</p>
              <p className="text-muted">{secondary.map((k) => r[k]).filter(Boolean).join(', ')}</p>
              {r.severity && <div className="mt-2"><SeverityBadge text={r.severity[0].toUpperCase() + r.severity.slice(1)} /></div>}
              <div className="flex gap-2 mt-3"><Button variant="secondary" onClick={() => open(r)}><Pencil size={16} aria-hidden="true" />Edit</Button><Button variant="ghost" onClick={() => setDel(r)}><Trash2 size={16} aria-hidden="true" />Delete</Button></div>
            </Card></li>))}
      </ul>
      <Modal open={!!edit} onClose={() => setEdit(null)} title={`${edit?.id ? 'Edit' : 'Add'} ${noun}`}>
        <form onSubmit={save} noValidate>
          {fields.map((f) => <Field key={f.name} id={'f-' + f.name} label={f.label + (f.required ? ' (required)' : '')} type={f.type || 'text'} as={f.options ? 'select' : 'input'} options={f.options} hint={f.hint}
            value={form[f.name] ?? ''} onChange={(e) => setForm({ ...form, [f.name]: e.target.value })} error={errs[f.name]} autoComplete="off" />)}
          {errs._ && <p role="alert" className="text-danger font-medium mb-3">{errs._}</p>}
          <div className="flex gap-3 justify-end"><Button type="button" variant="secondary" onClick={() => setEdit(null)}>Cancel</Button><Button disabled={busy}>{busy ? 'Saving…' : 'Save'}</Button></div>
        </form></Modal>
      <Confirm open={!!del} busy={busy} title={`Delete this ${noun}?`} text="This cannot be undone." onYes={remove} onClose={() => setDel(null)} />
      <Disclaimer />
    </div>)
}
