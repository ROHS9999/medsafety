import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useFetch } from '../hooks/useFetch.js'
import { consent, deleteMe } from '../api/endpoints.js'
import { setToken } from '../api/client.js'
import { useToast } from '../context/AppContext.jsx'
import { Button, Card, Field, Modal, Skeleton, ErrorBox, Disclaimer } from '../components/ui/kit.jsx'

export default function Privacy() {
  const c = useFetch(() => consent.get(), []), toast = useToast(), nav = useNavigate()
  const [agree, setAgree] = useState(false), [step, setStep] = useState(0), [pw, setPw] = useState(''), [err, setErr] = useState(''), [busy, setBusy] = useState(false)
  const run = async (fn, msg) => { setBusy(true); try { await fn(); toast(msg); c.reload() } catch (x) { toast(x.message, 'err') } finally { setBusy(false) } }
  const wipe = async () => {
    setBusy(true); setErr('')
    try { await deleteMe(pw); setToken(null); nav('/goodbye') } catch (x) { setErr(x.status === 401 ? 'That password is not correct.' : x.message); setStep(2) } finally { setBusy(false) }
  }
  return (
    <div className="grid gap-4">
      <h1 className="text-4xl">Privacy and data</h1>
      <Card title="Photo reading consent">
        {c.loading && <Skeleton rows={1} />}{c.error && <ErrorBox message={c.error} retry={c.reload} />}
        {c.data && <>
          <p className="whitespace-pre-line mb-3">{c.data.text}</p>
          {c.data.accepted ? <><p className="font-semibold mb-3">You agreed on {new Date(c.data.accepted_at).toLocaleDateString()}.</p>
            <Button variant="secondary" disabled={busy} onClick={() => run(() => consent.withdraw(), 'Consent withdrawn')}>Withdraw consent</Button></>
            : <><label className="flex gap-3 items-start mb-3"><input type="checkbox" className="mt-1 h-6 w-6" checked={agree} onChange={(e) => setAgree(e.target.checked)} />I agree to send my prescription photo to Google's AI to be read.</label>
              <Button disabled={!agree || busy} onClick={() => run(() => consent.accept(c.data.version), 'Consent saved')}>Save my choice</Button></>}</>}
      </Card>
      <Card title="Delete my data"><p className="mb-3">This removes your account and all your health records for good. It cannot be undone.</p>
        <Button variant="danger" onClick={() => { setPw(''); setErr(''); setStep(1) }}>Delete my account</Button></Card>
      <Modal open={step === 1} onClose={() => setStep(0)} title="Are you sure?"><p className="mb-4">Everything will be erased: profile, illnesses, allergies, prescriptions and photos.</p>
        <div className="flex gap-3 justify-end"><Button variant="secondary" onClick={() => setStep(0)}>Keep my data</Button><Button variant="danger" onClick={() => setStep(2)}>Continue</Button></div></Modal>
      <Modal open={step === 2} onClose={() => setStep(0)} title="Type your password"><Field id="dp" label="Password" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} error={err} />
        <div className="flex gap-3 justify-end"><Button variant="secondary" onClick={() => setStep(0)}>Cancel</Button><Button variant="danger" disabled={!pw || busy} onClick={wipe}>{busy ? 'Deleting…' : 'Delete everything now'}</Button></div></Modal>
      <Disclaimer />
    </div>)
}
