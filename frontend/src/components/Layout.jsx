import { useState } from 'react';
import { Navigate, NavLink, Outlet, useLocation } from 'react-router-dom';
import {
  FlaskConical, HeartPulse, History, LayoutDashboard, LogOut, Menu, Pill,
  ShieldAlert, ShieldCheck, Stethoscope, Upload, User, X,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { cx } from './ui';

const NAV = [
  { group: 'Overview', items: [{ to: '/', label: 'Dashboard', icon: LayoutDashboard }] },
  {
    group: 'Health history',
    items: [
      { to: '/profile', label: 'Patient profile', icon: User },
      { to: '/conditions', label: 'Medical conditions', icon: HeartPulse },
      { to: '/allergies', label: 'Allergies', icon: ShieldAlert },
      { to: '/labs', label: 'Lab results', icon: FlaskConical },
      { to: '/doctors', label: 'Doctors', icon: Stethoscope },
    ],
  },
  {
    group: 'Medicines',
    items: [
      { to: '/prescriptions/new', label: 'Upload prescription', icon: Upload },
      { to: '/prescriptions', label: 'Prescription history', icon: History },
      { to: '/medicines', label: 'My medicines', icon: Pill },
      { to: '/safety', label: 'Safety report', icon: ShieldCheck },
    ],
  },
];

function Sidebar({ onNavigate }) {
  const { user, logout } = useAuth();
  return (
    <div className="flex h-full flex-col bg-white">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-teal-600 text-white">
          <ShieldCheck className="h-5 w-5" />
        </span>
        <div className="leading-tight">
          <p className="text-base font-semibold text-slate-900">MedSafety</p>
          <p className="text-xs text-slate-500">Medication safety assistant</p>
        </div>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
        {NAV.map((g) => (
          <div key={g.group}>
            <p className="px-2 pb-1 text-xs font-semibold uppercase tracking-wide text-slate-400">{g.group}</p>
            {g.items.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end
                onClick={onNavigate}
                className={({ isActive }) =>
                  cx(
                    'flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition',
                    isActive ? 'bg-teal-50 text-teal-700' : 'text-slate-600 hover:bg-slate-50 hover:text-slate-900',
                  )
                }
              >
                <Icon className="h-[18px] w-[18px]" />
                {label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="border-t border-slate-100 p-3">
        <p className="truncate px-2 pb-2 text-xs text-slate-500" title={user?.email}>{user?.email || 'Logged in'}</p>
        <button onClick={logout} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-slate-600 hover:bg-slate-50">
          <LogOut className="h-[18px] w-[18px]" /> Log out
        </button>
      </div>
    </div>
  );
}

export default function Layout() {
  const { token } = useAuth();
  const [open, setOpen] = useState(false);
  const location = useLocation();
  if (!token) return <Navigate to="/login" replace state={{ from: location }} />;

  return (
    <div className="min-h-screen lg:pl-64">
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-64 border-r border-slate-200 lg:block">
        <Sidebar />
      </aside>

      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-900/40" onClick={() => setOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-72 shadow-xl">
            <Sidebar onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}

      <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
        <button onClick={() => setOpen((o) => !o)} aria-label="Open menu" className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100">
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
        <span className="font-semibold text-slate-900">MedSafety</span>
      </header>

      <main className="mx-auto max-w-6xl px-4 py-6 sm:px-8 sm:py-8">
        <Outlet />
        <p className="mt-10 border-t border-slate-200 pt-4 text-center text-xs text-slate-400">
          Decision support, not medical advice. Ask a doctor or pharmacist. Use fake patients only while testing.
        </p>
      </main>
    </div>
  );
}
