import { useState } from 'react';
import { Navigate, useLocation, useNavigate } from 'react-router-dom';
import { Pill, ShieldCheck, FileSearch } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { API_BASE } from '../api/client';
import { Alert, Button, Field, Input, cx } from '../components/ui';

export default function Login() {
  const { token, expired, login, signup } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  if (token) return <Navigate to={location.state?.from?.pathname || '/'} replace />;

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (!email.trim() || !password) return setError('Enter your email and password.');
    if (mode === 'signup') {
      if (password.length < 8) return setError('The password must have at least 8 characters.');
      if (password !== confirm) return setError('The two passwords do not match.');
    }
    setLoading(true);
    try {
      if (mode === 'signup') await signup(email.trim(), password);
      else await login(email.trim(), password);
      navigate(location.state?.from?.pathname || '/', { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const tab = (m, label) => (
    <button
      type="button"
      onClick={() => { setMode(m); setError(''); }}
      className={cx('flex-1 rounded-md px-3 py-2 text-sm font-medium transition', mode === m ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700')}
    >
      {label}
    </button>
  );

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="hidden flex-col justify-between bg-gradient-to-br from-teal-700 to-teal-900 p-12 text-white lg:flex">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/15"><ShieldCheck className="h-6 w-6" /></span>
          <span className="text-xl font-semibold">MedSafety</span>
        </div>
        <div>
          <h1 className="text-3xl font-semibold leading-tight">Medication safety and health history, in one place.</h1>
          <p className="mt-3 max-w-md text-teal-100">
            Keep allergies, illnesses and prescriptions together, and check new medicines against them.
          </p>
          <ul className="mt-8 space-y-4 text-sm text-teal-50">
            <li className="flex items-center gap-3"><FileSearch className="h-5 w-5" /> Upload a prescription photo and check every line</li>
            <li className="flex items-center gap-3"><Pill className="h-5 w-5" /> Track the medicines you take now</li>
            <li className="flex items-center gap-3"><ShieldCheck className="h-5 w-5" /> Read a clear safety report in simple words</li>
          </ul>
        </div>
        <p className="text-xs text-teal-200">Decision support, not medical advice.</p>
      </div>

      <div className="flex items-center justify-center px-6 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-6 flex items-center gap-2 lg:hidden">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-600 text-white"><ShieldCheck className="h-5 w-5" /></span>
            <span className="text-lg font-semibold text-slate-900">MedSafety</span>
          </div>
          <h2 className="text-2xl font-semibold text-slate-900">{mode === 'login' ? 'Welcome back' : 'Create your account'}</h2>
          <p className="mt-1 text-sm text-slate-500">{mode === 'login' ? 'Log in to continue.' : 'It takes a few seconds.'}</p>

          <div className="mt-6 flex rounded-lg bg-slate-100 p-1">{tab('login', 'Log in')}{tab('signup', 'Sign up')}</div>

          <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
            {expired && mode === 'login' && !error && <Alert tone="warning">Your session ended. Please log in again.</Alert>}
            {error && <Alert tone="error">{error}</Alert>}
            <Field label="Email" required>
              <Input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@example.com" />
            </Field>
            <Field label="Password" required hint={mode === 'signup' ? 'At least 8 characters.' : undefined}>
              <Input type="password" autoComplete={mode === 'login' ? 'current-password' : 'new-password'} value={password} onChange={(e) => setPassword(e.target.value)} />
            </Field>
            {mode === 'signup' && (
              <Field label="Confirm password" required>
                <Input type="password" autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} />
              </Field>
            )}
            <Button type="submit" loading={loading} className="w-full">{mode === 'login' ? 'Log in' : 'Create account'}</Button>
          </form>

          <Alert tone="info" className="mt-6">
            Use fake patients only. The AI parts send data to Google, and the free tier may keep it.
          </Alert>
          <p className="mt-4 text-center text-xs text-slate-400">Backend: {API_BASE}</p>
        </div>
      </div>
    </div>
  );
}
