import React, { useEffect, useRef } from 'react';
import { Link, NavLink, useLocation } from 'react-router-dom';
import { Home, Pill, FileText, ShieldCheck, CalendarDays, Syringe, Layers, Bell, UserRound, ChevronDown, Upload, CirclePlus, MessageCircle, BriefcaseMedical, Menu, LogOut, Search } from 'lucide-react';
import HelixBrand from './HelixBrand';
import ThemeSwitch from './ThemeSwitch';

export const PRIMARY_NAV = [[Home,'Home','/'],[Pill,'Medicines','/medicines'],[FileText,'Prescriptions','/prescriptions'],[ShieldCheck,'Safety Check','/safety'],[CalendarDays,'Reminders','/today'],[Syringe,'Vaccines','/vaccines']];
export const RECORD_NAV = [['My Profile','/profile'],['Illnesses','/conditions'],['Allergies','/allergies'],['Test Results','/labs'],['Doctors','/doctors'],['Timeline','/timeline'],['Health Summary','/summary'],['Emergency Card','/emergency'],['Follow-up Questions','/questions'],['Privacy & Data','/privacy'],['Search Records','/search']];
export const FLOATING_NAV = [[Home,'Overview','/'],[Upload,'Upload','/prescriptions?action=upload'],[CirclePlus,'Add Medicine','/medicines?action=add'],[ShieldCheck,'Safety Check','/safety'],[CalendarDays,'Reminders','/today'],[MessageCircle,'Chat','/chat'],[BriefcaseMedical,'Emergency','/emergency']];
export function PremiumShell({ user, logout, children, banner, footer }) {
  const location=useLocation(), header=useRef(null), main=useRef(null);
  useEffect(() => {
    header.current?.querySelectorAll('details[open]').forEach(detail=>detail.removeAttribute('open'));
    // Route changes are announced/focused without moving focus on initial mount.
    if (!document.querySelector('[role=dialog]')) main.current?.focus({preventScroll:true}); window.scrollTo({top:0,behavior:'auto'});
  },[location.pathname]);
  useEffect(() => {
    const escape=e=>{if(e.key==='Escape'){header.current?.querySelectorAll('details[open]').forEach(detail=>{detail.removeAttribute('open');detail.querySelector('summary')?.focus()})}};
    document.addEventListener('keydown',escape);return()=>document.removeEventListener('keydown',escape);
  },[]);
  const initial=(user?.full_name || user?.email || 'M').trim().charAt(0).toUpperCase();
  return <div className="ms-app-shell">
    <a className="ms-skip-link" href="#ms-main-content">Skip to content</a>
    <header className="ms-header" ref={header}><div className="ms-header-inner">
      <HelixBrand />
      <nav className="ms-primary-nav" aria-label="Main navigation">{PRIMARY_NAV.map(([Icon,label,to])=><NavLink end={to==='/'} to={to} key={to}><Icon size={20}/><span>{label}</span></NavLink>)}
        <details className="ms-records-menu"><summary><Layers size={20}/>Records<ChevronDown size={14}/></summary><div className="ms-menu-panel">{RECORD_NAV.map(([label,to])=><Link key={to} to={to}>{label}</Link>)}</div></details>
      </nav>
      <div className="ms-header-tools"><ThemeSwitch />
        <Link className="ms-header-icon" to="/today" aria-label="Notifications and reminders"><Bell size={23}/></Link>
        <details className="ms-account-menu"><summary className="ms-avatar" aria-label="Your account">{initial}</summary><div className="ms-menu-panel"><Link to="/profile"><UserRound size={17}/>My Profile</Link><Link to="/privacy">Privacy & Data</Link><button onClick={logout}><LogOut size={17}/>Sign out</button></div></details>
        <details className="ms-mobile-menu"><summary aria-label="Open navigation"><Menu size={24}/></summary><nav className="ms-menu-panel" aria-label="All pages">{PRIMARY_NAV.map(([Icon,label,to])=><NavLink to={to} end={to==='/'} key={to}><Icon size={18}/>{label}</NavLink>)}{RECORD_NAV.map(([label,to])=><Link to={to} key={to}>{label}</Link>)}</nav></details>
      </div>
    </div></header>
    <main id="ms-main-content" tabIndex={-1} ref={main} className={'ms-main-content '+(location.pathname==='/'?'ms-home-content':'ms-record-content')}>{banner}{children}{footer}</main>
    <nav className="ms-floating-nav" aria-label="Quick actions">{FLOATING_NAV.map(([Icon,label,to])=><NavLink end={to==='/'} to={to} key={to} className={({isActive})=>`${isActive?'is-active ':''}${label==='Emergency'?'ms-emergency-action':''}`}><Icon size={28}/><span>{label}</span></NavLink>)}</nav>
    <svg className="ms-bottom-waves" viewBox="0 0 1600 120" preserveAspectRatio="none" aria-hidden="true"><path d="M0 20C200 20 240 150 520 120H0Z"/><path d="M1600 25C1400 5 1360 115 1090 120H1600Z"/><path d="M1600 68C1470 20 1390 110 1210 120H1600Z"/></svg>
  </div>;
}
