import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CircleCheck, FlaskConical, HeartPulse, Pill, ShieldAlert, ShieldCheck, Upload, FileText } from 'lucide-react';
import { api } from '../api/endpoints';
import { useAuth } from '../context/AuthContext';
import { Alert, Badge, Button, Card, CardHeader, Disclaimer, PageLoader, cx, levelTone } from '../components/ui';
import { fmtDate } from '../utils';

const val = (r) => (r.status === 'fulfilled' ? r.value : null);

function Stat({ to, icon: Icon, label, value, sub }) {
  return (
    <Link to={to} className="group rounded-xl border border-slate-200 bg-white p-5 shadow-sm transition hover:border-teal-300 hover:shadow">
      <div className="flex items-center justify-between">
        <span className="flex h-10 w-10 items-center justify-center rounded-lg bg-teal-50 text-teal-700"><Icon className="h-5 w-5" /></span>
        <ArrowRight className="h-4 w-4 text-slate-300 transition group-hover:text-teal-600" />
      </div>
      <p className="mt-4 text-3xl font-semibold text-slate-900">{value ?? '—'}</p>
      <p className="text-sm font-medium text-slate-700">{label}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </Link>
  );
}

export default function Dashboard() {
  const { user } = useAuth();
  const [res, setRes] = useState(null);

  useEffect(() => {
    Promise.allSettled([
      api.getProfile(), api.conditions.list(), api.allergies.list(),
      api.medicines.current(), api.prescriptions.list(), api.labs.latest(),
    ]).then(setRes);
  }, []);

  if (!res) return <PageLoader />;
  const [pr, co, al, me, rx, lb] = res;
  const profile = val(pr);
  const conditions = val(co);
  const allergies = val(al);
  const medicines = val(me);
  const prescriptions = val(rx);
  const labs = val(lb);
  // A missing profile (404) is normal; anything else is a real problem.
  const failure = res.find((r) => r.status === 'rejected' && r.reason?.status !== 404);
  const attention = (prescriptions || []).filter((p) => p.reading_status === 'failed' || (p.reading_status !== 'none' && !p.list_confirmed));

  const steps = [
    { done: !!profile, label: 'Create the patient profile', to: '/profile' },
    { done: (conditions?.length || 0) + (allergies?.length || 0) > 0, label: 'Add illnesses and allergies', to: '/conditions' },
    { done: (prescriptions?.length || 0) > 0, label: 'Upload a prescription', to: '/prescriptions/new' },
    { done: (prescriptions || []).some((p) => p.list_confirmed), label: 'Check and confirm the medicine list', to: '/prescriptions' },
    { done: (medicines?.length || 0) > 0 && (medicines || []).some((m) => m.salt_name), label: 'Set the salt of each medicine', to: '/medicines' },
  ];

  return (
    <div>
      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Hello, {profile?.full_name || user?.email || 'there'}</h1>
          <p className="mt-1 text-sm text-slate-500">Here is where your health history and medicines stand.</p>
        </div>
        <div className="flex gap-2">
          <Link to="/prescriptions/new"><Button variant="secondary" icon={Upload}>Upload prescription</Button></Link>
          <Link to="/safety"><Button icon={ShieldCheck}>Safety report</Button></Link>
        </div>
      </div>

      {failure && <Alert tone="error" className="mb-4" title="Some information could not be loaded">{failure.reason?.message}</Alert>}
      {!profile && !failure && (
        <Alert tone="info" className="mb-4" title="Your profile is not created yet">
          Age, pregnancy and the kidney value (eGFR) matter for the safety check. <Link to="/profile" className="font-medium underline">Create the profile</Link>.
        </Alert>
      )}

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat to="/medicines" icon={Pill} label="Current medicines" value={medicines?.length} sub="Confirmed and not finished" />
        <Stat to="/conditions" icon={HeartPulse} label="Conditions" value={conditions?.length} sub={conditions ? `${conditions.filter((c) => c.status === 'ongoing').length} ongoing` : undefined} />
        <Stat to="/allergies" icon={ShieldAlert} label="Allergies" value={allergies?.length} />
        <Stat to="/prescriptions" icon={FileText} label="Prescriptions" value={prescriptions?.length} sub={attention.length ? `${attention.length} need attention` : 'All checked'} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-5">
        <Card className="lg:col-span-2">
          <CardHeader title="Getting started" subtitle="The usual order for a new person." />
          <ul className="divide-y divide-slate-100">
            {steps.map((s, i) => (
              <li key={s.label}>
                <Link to={s.to} className="flex items-center gap-3 px-5 py-3 text-sm hover:bg-slate-50">
                  <span className={cx('flex h-6 w-6 items-center justify-center rounded-full text-xs font-semibold', s.done ? 'bg-emerald-100 text-emerald-700' : 'bg-slate-100 text-slate-500')}>
                    {s.done ? <CircleCheck className="h-4 w-4" /> : i + 1}
                  </span>
                  <span className={s.done ? 'text-slate-500 line-through' : 'font-medium text-slate-800'}>{s.label}</span>
                </Link>
              </li>
            ))}
          </ul>
        </Card>

        <div className="space-y-6 lg:col-span-3">
          <Card>
            <CardHeader title="Prescriptions needing attention" />
            {attention.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500">Nothing to check right now.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {attention.slice(0, 5).map((p) => (
                  <li key={p.id}>
                    <Link to={`/prescriptions/${p.id}`} className="flex items-center justify-between gap-3 px-5 py-3 text-sm hover:bg-slate-50">
                      <span className="font-medium text-slate-800">Prescription of {fmtDate(p.prescription_date)}</span>
                      <Badge tone={p.reading_status === 'failed' ? 'red' : 'amber'}>{p.reading_status === 'failed' ? 'Reading failed' : p.reading_status === 'reading' ? 'Reading…' : 'Check the list'}</Badge>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          <Card>
            <CardHeader title="Latest lab results" actions={<Link to="/labs" className="text-sm font-medium text-teal-700 hover:underline">All results</Link>} />
            {!labs || labs.length === 0 ? (
              <p className="px-5 py-6 text-sm text-slate-500"><FlaskConical className="mr-1 inline h-4 w-4" /> No lab results yet.</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {labs.slice(0, 5).map((l) => (
                  <li key={l.id} className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
                    <div><p className="font-medium text-slate-800">{l.test_name}</p><p className="text-xs text-slate-500">{fmtDate(l.taken_on)}</p></div>
                    <div className="flex items-center gap-2"><span className="text-slate-700">{l.value}{l.unit ? ` ${l.unit}` : ''}</span>{l.flag && <Badge tone={levelTone(l.flag)}>{l.flag}</Badge>}</div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      </div>
      <Disclaimer className="mt-6" />
    </div>
  );
}
