import { useEffect, useState } from 'react'
import { NavLink, Outlet, Navigate } from 'react-router-dom'
import { Home, Pill, ShieldAlert, Sun, Moon, LogOut, Stethoscope, HeartPulse, Lock, Syringe } from 'lucide-react'
import { useAuth, useTheme } from '../../context/AppContext.jsx'
import { Banner } from '../ui/kit.jsx'
import { health } from '../../api/endpoints.js'

const NAV = [
  ['/', 'Home', Home], ['/illnesses', 'Illnesses', HeartPulse], ['/allergies', 'Allergies', ShieldAlert],
  ['/doctors', 'Doctors', Stethoscope], ['/safety', 'Safety result', Pill], ['/privacy', 'Privacy', Lock],
]
const cls = ({ isActive }) => `flex items-center gap-3 rounded-ctl px-3 transition ${isActive ? 'bg-accent text-white font-bold' : 'text-white/80 hover:bg-white/10'}`

export default function AppShell() {
  const { user, ready, signOut } = useAuth()
  const { dark, toggle } = useTheme()
  const [down, setDown] = useState(false)
  useEffect(() => {
    const h = (e) => setDown(e.detail === 'down'); window.addEventListener('ms-net', h)
    return () => window.removeEventListener('ms-net', h)
  }, [])
  useEffect(() => { // quietly retry /health while the server is waking up
    if (!down) return
    const t = setInterval(() => health().catch(() => {}), 5000); return () => clearInterval(t)
  }, [down])
  if (!ready) return <p className="p-8">Loading…</p>
  if (!user) return <Navigate to="/login" replace />
  return (
    <div className="min-h-screen md:flex">
      <aside className="hidden md:flex w-64 shrink-0 flex-col bg-charcoal text-white p-4 sticky top-0 h-screen">
        <p className="font-display text-3xl px-3 py-4">Med<span className="text-accent">Safety</span></p>
        <nav aria-label="Main" className="flex flex-col gap-1 flex-1">{NAV.map(([to, l, I]) => <NavLink key={to} to={to} end={to === '/'} className={cls}><I size={20} aria-hidden="true" />{l}</NavLink>)}</nav>
        <p className="text-sm text-white/60 px-3 break-all">{user.email}</p>
      </aside>
      <div className="flex-1 min-w-0">
        {down && <Banner>Waking the server, please wait. This can take about a minute on free hosting.</Banner>}
        <header className="flex items-center justify-between px-4 md:px-8 py-3 border-b border-line">
          <span className="font-display text-2xl md:hidden">Med<span className="text-accent">Safety</span></span><span className="hidden md:block" />
          <div className="flex gap-2">
            <button onClick={toggle} aria-label={dark ? 'Switch to light theme' : 'Switch to dark theme'} className="rounded-ctl w-11 grid place-items-center hover:bg-surface2">{dark ? <Sun size={20} /> : <Moon size={20} />}</button>
            <button onClick={signOut} className="rounded-ctl px-3 flex items-center gap-2 hover:bg-surface2"><LogOut size={18} aria-hidden="true" />Log out</button>
          </div>
        </header>
        <main className="p-4 md:p-8 pb-28 md:pb-8 max-w-5xl mx-auto"><Outlet /></main>
      </div>
      <nav aria-label="Main mobile" className="md:hidden fixed bottom-0 inset-x-0 bg-charcoal text-white grid grid-cols-6 p-1 z-30">
        {NAV.map(([to, l, I]) => <NavLink key={to} to={to} end={to === '/'} aria-label={l} className={({ isActive }) => `flex flex-col items-center justify-center text-[11px] rounded-ctl py-1 ${isActive ? 'bg-accent font-bold' : 'text-white/80'}`}><I size={20} aria-hidden="true" />{l.split(' ')[0]}</NavLink>)}
      </nav>
    </div>)
}
