import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { useAuth, useToast } from '../context/AppContext.jsx'
import { signup } from '../api/endpoints.js'
import { Button, Field, Disclaimer } from '../components/ui/kit.jsx'
import BlisterHero from '../components/art/BlisterHero.jsx'

export default function Login() {
  const { user, signIn } = useAuth(), toast = useToast(), nav = useNavigate()
  const [tab, setTab] = useState('login'), [email, setEmail] = useState(''), [pw, setPw] = useState('')
  const [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  if (user) return <Navigate to="/" replace />
  const submit = async (e) => {
    e.preventDefault(); setErr('')
    if (tab === 'signup' && (pw.length < 8 || pw.length > 72)) return setErr('Password must be 8 to 72 characters.')
    setBusy(true)
    try {
      if (tab === 'signup') { await signup(email, pw); toast('Account created') }
      await signIn(email, pw); nav('/')
    } catch (x) { setErr(x.message) } finally { setBusy(false) }
  }
  return (
    <div className="min-h-screen grid md:grid-cols-2">
      <div className="halftone bg-primary/10 grid place-items-center p-8 order-1 md:order-none">
        <div className="max-w-sm"><BlisterHero className="w-64 md:w-80 mx-auto" />
          <h1 className="text-4xl md:text-5xl mt-4">Look closely at what you take.</h1>
          <p className="text-muted mt-2">MedSafety reads your prescription and points out risks in plain words.</p></div></div>
      <div className="grid place-items-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm rise" noValidate>
          <div role="tablist" className="flex bg-surface2 rounded-ctl p-1 mb-5">
            {[['login', 'Log in'], ['signup', 'Create account']].map(([k, l]) => (
              <button type="button" role="tab" aria-selected={tab === k} key={k} onClick={() => setTab(k)} className={`flex-1 rounded-ctl font-semibold transition ${tab === k ? 'bg-surface shadow-card' : 'text-muted'}`}>{l}</button>))}
          </div>
          <Field id="em" label="Email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          <Field id="pw" label="Password" type="password" autoComplete={tab === 'signup' ? 'new-password' : 'current-password'} value={pw} onChange={(e) => setPw(e.target.value)} hint={tab === 'signup' ? '8 to 72 characters' : undefined} error={err} required />
          <Button className="w-full" disabled={busy}>{busy ? 'Please wait…' : tab === 'login' ? 'Log in' : 'Create account'}</Button>
          <Disclaimer />
        </form>
      </div>
    </div>)
}
