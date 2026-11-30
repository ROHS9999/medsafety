import { Link } from 'react-router-dom'
import { Sun, Sunrise, Sunset, Moon } from 'lucide-react'
import { useFetch } from '../hooks/useFetch.js'
import { reminders, readingUsage } from '../api/endpoints.js'
import { useAuth } from '../context/AppContext.jsx'
import { Card, Skeleton, Empty, ErrorBox, Disclaimer } from '../components/ui/kit.jsx'

const SLOTS = [['morning', 'Morning', Sunrise], ['afternoon', 'Afternoon', Sun], ['evening', 'Evening', Sunset], ['night', 'Night', Moon]]
export default function Dashboard() {
  const { user } = useAuth()
  const today = useFetch(() => reminders.today(), []), usage = useFetch(() => readingUsage(), [])
  return (
    <div>
      <h1 className="text-4xl md:text-5xl mb-1">Hello, {user.email.split('@')[0]}</h1>
      <p className="text-muted mb-6">Here is your day and what needs a look.</p>
      <div className="grid gap-4 md:grid-cols-3">
        <Card title="Today's plan" className="md:col-span-2">
          {today.loading && <Skeleton rows={2} />}{today.error && <ErrorBox message={today.error} retry={today.reload} />}
          {today.data && (Object.values(today.data.by_slot || {}).flat().length === 0
            ? <Empty title="Nothing scheduled" text="Add a prescription to see your medicines by time of day." action={<Link className="underline font-semibold text-primary" to="/safety">See safety result</Link>} />
            : <div className="grid grid-cols-2 gap-3">{SLOTS.map(([k, l, I]) => (
              <div key={k} className="bg-surface2 rounded-ctl p-3"><p className="flex items-center gap-2 font-semibold"><I size={18} aria-hidden="true" />{l}</p>
                <p className="text-muted">{(today.data.by_slot[k] || []).join(', ') || 'None'}</p></div>))}</div>)}
          {today.data?.not_clear?.length > 0 && <p className="mt-3 font-medium">Not clear from the prescription: {today.data.not_clear.join(', ')}. Ask your doctor or pharmacist.</p>}
        </Card>
        <Card title="Photo readings">
          {usage.loading && <Skeleton rows={1} />}{usage.error && <ErrorBox message={usage.error} />}
          {usage.data && <><p className="font-display text-5xl">{usage.data.remaining}<span className="text-xl text-muted"> of {usage.data.limit_per_day} left today</span></p>
            <p className="text-muted text-sm mt-1">Resets at {new Date(usage.data.resets_at).toLocaleString()}</p></>}
        </Card>
      </div>
      <Disclaimer />
    </div>)
}
