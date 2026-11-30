import { useEffect, useRef } from 'react'
import { ShieldCheck, WifiOff } from 'lucide-react'
import { severityStyle } from '../../utils/severity.js'

export const DISCLAIMER = 'This is support, not a replacement for your doctor or pharmacist.'
export const Disclaimer = () => (
  <p className="flex items-center gap-2 text-sm text-muted border-t border-line pt-3 mt-6"><ShieldCheck size={18} aria-hidden="true" />{DISCLAIMER}</p>)

const V = { primary: 'bg-primary text-onprimary hover:brightness-110', secondary: 'bg-surface2 text-ink hover:bg-line', danger: 'bg-danger text-onprimary hover:brightness-110', ghost: 'text-primary hover:bg-surface2' }
export const Button = ({ variant = 'primary', className = '', ...p }) => (
  <button {...p} className={`inline-flex items-center justify-center gap-2 rounded-ctl px-5 font-semibold transition active:scale-[.97] disabled:opacity-50 disabled:cursor-not-allowed ${V[variant]} ${className}`} />)

// "Blister" card: a row of pill dots on top echoes the artwork.
export const Card = ({ title, children, className = '', lift = false }) => (
  <section className={`rise relative bg-surface rounded-card shadow-card border border-line p-5 md:p-7 ${lift ? 'card-lift' : ''} ${className}`}>
    <span aria-hidden="true" className="absolute top-3 right-4 flex gap-1.5">{[0, 1, 2].map((i) => <i key={i} className={`h-2 w-5 rounded-full ${i === 0 ? 'bg-accent' : 'bg-line'}`} />)}</span>
    {title && <h2 className="text-2xl mb-3 pr-16">{title}</h2>}{children}</section>)

export const Field = ({ label, hint, error, as: As = 'input', options, id, ...p }) => (
  <div className="mb-4">
    <label htmlFor={id} className="block font-semibold mb-1">{label}</label>
    {As === 'select'
      ? <select id={id} {...p} className="w-full rounded-ctl border border-line bg-surface px-3"><option value="">Choose…</option>{options.map((o) => <option key={o}>{o}</option>)}</select>
      : <As id={id} {...p} aria-invalid={!!error} aria-describedby={error ? id + '-e' : undefined} className={`w-full rounded-ctl border bg-surface px-3 py-2 ${error ? 'border-danger' : 'border-line'}`} />}
    {hint && <p className="text-sm text-muted mt-1">{hint}</p>}
    {error && <p id={id + '-e'} className="text-sm text-danger mt-1 font-medium">{error}</p>}
  </div>)

export const SeverityBadge = ({ text }) => {
  const { cls, Icon } = severityStyle(text)
  return <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold ${cls}`}><Icon size={16} aria-hidden="true" />{text || 'Not rated'}</span>
}

export const Skeleton = ({ rows = 3 }) => (
  <div aria-busy="true" aria-label="Loading">{Array.from({ length: rows }).map((_, i) => <div key={i} className="shimmer h-16 rounded-ctl mb-3" />)}</div>)

export const Empty = ({ title, text, action }) => (
  <div className="halftone rounded-card border border-dashed border-line p-8 text-center">
    <div className="bg-surface/90 inline-block rounded-ctl px-5 py-4"><h3 className="text-xl">{title}</h3><p className="text-muted mb-3">{text}</p>{action}</div></div>)

export const ErrorBox = ({ message, retry }) => (
  <div role="alert" className="rounded-ctl bg-dangerbg text-danger p-4 font-medium">{message} {retry && <button onClick={retry} className="underline ml-2">Try again</button>}</div>)

export const Banner = ({ children }) => (
  <div role="status" aria-live="polite" className="bg-charcoal text-white px-4 py-2 flex items-center gap-2 text-sm"><WifiOff size={18} aria-hidden="true" />{children}</div>)

export function Modal({ open, onClose, title, children }) {
  const ref = useRef(null)
  useEffect(() => {
    if (!open) return
    const prev = document.activeElement, box = ref.current
    const items = () => box.querySelectorAll('button,input,select,textarea,a[href]')
    items()[0]?.focus()
    const key = (e) => {
      if (e.key === 'Escape') onClose()
      if (e.key === 'Tab') { const f = [...items()], a = document.activeElement
        if (e.shiftKey && a === f[0]) { e.preventDefault(); f[f.length - 1].focus() } else if (!e.shiftKey && a === f[f.length - 1]) { e.preventDefault(); f[0].focus() } }
    }
    document.addEventListener('keydown', key)
    return () => { document.removeEventListener('keydown', key); prev?.focus() }
  }, [open, onClose])
  if (!open) return null
  return (
    <div className="fixed inset-0 z-40 bg-charcoal/70 grid place-items-center p-4" onMouseDown={onClose}>
      <div ref={ref} role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => e.stopPropagation()} className="pop bg-surface rounded-card border border-line p-6 w-full max-w-md max-h-[90vh] overflow-auto">
        <h2 className="text-2xl mb-3">{title}</h2>{children}</div></div>)
}
export const Confirm = ({ open, title, text, onYes, onClose, busy }) => (
  <Modal open={open} onClose={onClose} title={title}><p className="mb-5">{text}</p>
    <div className="flex gap-3 justify-end"><Button variant="secondary" onClick={onClose}>Cancel</Button><Button variant="danger" disabled={busy} onClick={onYes}>{busy ? 'Working…' : 'Yes, continue'}</Button></div></Modal>)
