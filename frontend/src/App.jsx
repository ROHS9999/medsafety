import { PremiumShell } from './PremiumShell';
import HelixBrand from './HelixBrand';
import ThemeSwitch from './ThemeSwitch';
import FloatingField from './FloatingField';
import { useTheme } from './theme';
import SmartMedicineReview from './SmartMedicineReview';
import ChatPage from './Chat';
import PatientModal from './PatientModal';
import { localDay } from './notifications.mjs';
import { TimelinePage, SummaryPage, EmergencyPage, PrivacyPage, VaccinesPage } from './PatientPages';
import { ConsentText, ConsentAccepted, ExtractionFields, LabHistoryNote } from './UICleanup';
import { emergencyValue, emergencyEmpty } from './uiPresentation.mjs';
import DashboardPage from './Dashboard';
import TodayPage from './Today';
import MedicinesPage from './Medicines';
import SafetyPage from './Safety';
import React, { useEffect, useMemo, useState } from 'react'; import { Link, NavLink, Route, Routes, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'; import { Moon, Sun, Pencil, Activity, AlertCircle, AlertTriangle, ArrowRight, Bell, CalendarDays, Check, CheckCircle2, ChevronRight, ClipboardList, Clock3, FileHeart, FilePlus2, FileText, Heart, HeartPulse, Home, Info, LoaderCircle as Spinner, LogOut, Menu, Pill, Plus, Search, Shield, ShieldAlert, ShieldCheck, Stethoscope, Syringe, Trash2, UserRound, X } from 'lucide-react'; import { api, ApiError } from './api'; import { useAuth } from './auth';
import 'ldrs/grid';
const DISCLAIMER = 'This is support, not a replacement for your doctor or pharmacist.';
const nav = [{ label: 'Overview', path: '/', icon: Home, group: 'YOUR SPACE' }, { label: 'My profile', path: '/profile', icon: UserRound, group: 'YOUR SPACE' }, { label: 'Prescriptions', path: '/prescriptions', icon: FileText, group: 'HEALTH RECORDS' }, { label: 'My medicines', path: '/medicines', icon: Pill, group: 'HEALTH RECORDS' }, { label: 'Safety check', path: '/safety', icon: ShieldCheck, group: 'HEALTH RECORDS' }, { label: 'Illnesses', path: '/conditions', icon: HeartPulse, group: 'HEALTH RECORDS' }, { label: 'Allergies', path: '/allergies', icon: AlertCircle, group: 'HEALTH RECORDS' }, { label: 'Test results', path: '/labs', icon: Activity, group: 'HEALTH RECORDS' }, { label: 'Doctors', path: '/doctors', icon: Stethoscope, group: 'HEALTH RECORDS' }, { label: 'Today & reminders', path: '/today', icon: CalendarDays, group: 'TOOLS' }, { label: 'Timeline', path: '/timeline', icon: Clock3, group: 'TOOLS' }, { label: 'Vaccines', path: '/vaccines', icon: Syringe, group: 'TOOLS' }, { label: 'Health summary', path: '/summary', icon: ClipboardList, group: 'TOOLS' }, { label: 'Emergency card', path: '/emergency', icon: Shield, group: 'TOOLS' }, { label: 'Ask your records', path: '/chat', icon: FileHeart, group: 'TOOLS' }, { label: 'Privacy & data', path: '/privacy', icon: ShieldCheck, group: 'TOOLS' }];
const titles = Object.fromEntries(nav.map(n => [n.path, n.label]));
function Loader({ text = 'Loading your information…' }) { return <div className="loader-wrap" role="status" aria-live="polite"><div className="loader-brandline">MEDSAFETY <i /> HEALTH RECORD</div><div className="loader-stage"><span className="loader-ring" /><span className="loader-ring inner" /><l-grid size="75" speed="1.5" color="var(--terracotta)" aria-hidden="true" /><span className="loader-cross">+</span></div><span className="loader-message">{text}</span><span className="loader-track" aria-hidden="true"><i /></span></div> }
function Toast({ toast, close }) { useEffect(() => { if (!toast) return; const t = setTimeout(close, 4500); return () => clearTimeout(t) }, [toast, close]); return toast ? <div className={`toast ${toast.type || ''}`} role="status" aria-live="polite"><span>{toast.type === 'error' ? <AlertCircle size={17} /> : <CheckCircle2 size={17} />}</span>{toast.text}<button className="icon-button" onClick={close} aria-label="Dismiss"><X size={16} /></button></div> : null }
const conditionFields = [
    ['name', 'Illness or condition', 'combo', true],
    ['acuity_type', 'Type', 'select', [
        ['acute', 'Acute (short-term)'],
        ['chronic', 'Chronic (long-term)']
    ]],
    ['severity', 'Severity', 'select', ['mild', 'moderate', 'severe']],
    ['status', 'Status', 'select', ['ongoing', 'resolved']],
    ['diagnosed_date', 'Diagnosed on', 'date'],
    ['resolved_date', 'Resolved on', 'date']
];

const allergyFields = [
    ['substance', 'Allergy or substance', 'text', true],
    ['reaction', 'Reaction'],
    ['severity', 'Severity', 'select', ['mild', 'moderate', 'severe']]
];

const doctorFields = [
    ['name', 'Doctor’s name', 'text', true],
    ['speciality', 'Speciality'],
    ['clinic', 'Clinic or hospital'],
    ['phone', 'Phone', 'tel']
];

function Modal(props) { return <PatientModal {...props} /> }

function App() {
    const auth = useAuth(), loc = useLocation();
    const { dark, toggleTheme } = useTheme();
    const [toast, setToast] = useState(null), [wake, setWake] = useState(false);
    const notify = (text, type = 'success') => setToast({ text, type });
    useEffect(() => {
        if (!auth.token) return;
        let live = true, timer;
        api.health().then(() => live && setWake(false)).catch(error => {
            if (live && error.status === 0) { setWake(true); timer = setInterval(() => api.health().then(() => live && setWake(false)).catch(() => {}), 12000) }
        });
        return () => { live = false; clearInterval(timer) };
    }, [auth.token]);
    if (auth.loading) return <div className="auth-loading"><Brand /><Loader /></div>;
    if (!auth.token) return <><Routes><Route path="/goodbye" element={<Goodbye />} /><Route path="*" element={<AuthPage notify={notify} darkMode={dark} toggleTheme={toggleTheme} />} /></Routes><Toast toast={toast} close={() => setToast(null)} /></>;
    const banner = wake ? <div className="server-banner" role="status"><Spinner className="spin" size={17} /><span>Connecting to your local server. Please wait.</span></div> : null;
    return <><PremiumShell user={auth.user} logout={auth.logout} banner={banner}
      footer={!['/summary', '/emergency'].includes(loc.pathname) ? <Disclaimer /> : null}>
      <Routes><Route path="/" element={<Dashboard />} /><Route path="/profile" element={<Profile notify={notify} />} /><Route path="/conditions" element={<ResourcePage kind="conditions" title="Illnesses" fields={conditionFields} notify={notify} help="Finished short-term illnesses are ignored by the check. Long-term illnesses always count." />} /><Route path="/allergies" element={<ResourcePage kind="allergies" title="Allergies" fields={allergyFields} notify={notify} />} /><Route path="/doctors" element={<ResourcePage kind="doctors" title="Doctors" fields={doctorFields} notify={notify} />} /><Route path="/labs" element={<Labs notify={notify} />} /><Route path="/prescriptions" element={<Prescriptions notify={notify} />} /><Route path="/prescriptions/:id/check" element={<PrescriptionCheck notify={notify} />} /><Route path="/medicines" element={<Medicines notify={notify} />} /><Route path="/safety" element={<Safety />} /><Route path="/questions" element={<Questions notify={notify} />} /><Route path="/today" element={<Today />} /><Route path="/timeline" element={<Timeline />} /><Route path="/search" element={<SearchResults />} /><Route path="/summary" element={<Summary />} /><Route path="/emergency" element={<Emergency notify={notify} />} /><Route path="/vaccines" element={<Vaccines notify={notify} />} /><Route path="/chat" element={<ChatPage />} /><Route path="/privacy" element={<Privacy notify={notify} />} /><Route path="/consent" element={<Consent notify={notify} />} /><Route path="*" element={<NotFound />} /></Routes>
    </PremiumShell><Toast toast={toast} close={() => setToast(null)} /></>;
}
function Brand() { return <HelixBrand /> }
function useLoad(loader, deps = []) { const [data, setData] = useState(null), [loading, setLoading] = useState(true), [error, setError] = useState(''), [refresh, setRefresh] = useState(0); useEffect(() => { let alive = true; setLoading(true); setError(''); loader().then(d => alive && setData(d)).catch(e => alive && setError(e.message)).finally(() => alive && setLoading(false)); return () => { alive = false } }, [refresh, ...deps]); return { data, loading, error, reload: () => setRefresh(x => x + 1), setData } }
function PageIntro({ eyebrow = 'YOUR HEALTH RECORD', title, description, action }) { return <div className="page-intro"><div><div className="eyebrow">{eyebrow}</div><h2>{title}</h2><p>{description}</p></div>{action}</div> }
function Card({ children, className = '' }) { return <section className={`card ${className}`}>{children}</section> }
function SectionTitle({ children, link, to }) { return <div className="section-title"><h3>{children}</h3>{link && <Link to={to} className="text-link">{link}<ArrowRight size={15} /></Link>}</div> }
function Disclaimer() { return <div className="footer-disclaimer"><Shield size={15} /><span>{DISCLAIMER}</span></div> }
function ErrorState({ text, retry }) { return <div className="error-state"><AlertCircle size={19} /><div><strong>We couldn’t load this just now.</strong><p>{text}</p>{retry && <button className="text-link" onClick={retry}>Try again <ArrowRight size={14} /></button>}</div></div> }
function InlineError({ text }) { return <div className="inline-error"><AlertCircle size={17} /><span>{text}</span></div> }
function SkeletonRows({ count = 4 }) { return <div className="skeleton-list">{Array.from({ length: count }, (_, i) => <div className="skeleton-row" key={i}><span /><div><i /><i /></div></div>)}</div> }
function Empty({ icon: Icon = FileText, title, body, action }) { return <div className="empty-state"><span className="empty-icon"><Icon size={24} /></span><h4>{title}</h4><p>{body}</p>{action}</div> }
function Dashboard() { return <DashboardPage /> }

function Record({ item, kind, remove }) {
    const join = (...a) => a.filter(v => v !== null && v !== undefined && v !== '').join(' · ');
    const cap = v => v ? String(v)[0].toUpperCase() + String(v).slice(1) : '';
    let Icon = FileText, title = '', sub = '', badge = null;
    if (kind === 'conditions') { Icon = HeartPulse; title = item.name; sub = join(item.acuity_type === 'chronic' ? 'Long-term' : item.acuity_type === 'acute' ? 'Short-term' : '', cap(item.status), item.diagnosed_date && `Diagnosed ${item.diagnosed_date}`, item.resolved_date && `Resolved ${item.resolved_date}`); badge = item.severity }
    else if (kind === 'allergies') { Icon = AlertCircle; title = item.substance; sub = item.reaction || ''; badge = item.severity }
    else if (kind === 'doctors') { Icon = Stethoscope; title = item.name; sub = join(item.speciality, item.clinic, item.phone) }
    else if (kind === 'labs') { Icon = Activity; title = join(item.test_name, `${item.value ?? ''} ${item.unit || ''}`.trim()); sub = join(item.taken_on, (item.reference_low != null || item.reference_high != null) && `Range ${item.reference_low ?? '–'} to ${item.reference_high ?? '–'}`); badge = item.flag }
    else if (kind === 'contacts') { Icon = UserRound; title = item.name; sub = join(item.relation, item.phone) }
    else { title = item.name || item.title || ''; sub = item.detail || '' }
    return <div className="record-row"><span className="record-mark"><Icon size={18} /></span><div className="record-main"><strong>{title}</strong>{sub && <span>{sub}</span>}</div>{badge && <span className={`badge ${badge}`}>{cap(badge)}</span>}{remove && <button type="button" className="icon-button danger-hover" onClick={remove} aria-label={`Delete ${title}`}><Trash2 size={16} /></button>}</div>
}
function ResourcePage({ kind, title, fields, notify, help }) { const { data, loading, error, reload } = useLoad(() => api.list(kind)); const [open, setOpen] = useState(false), [busy, setBusy] = useState(false), [form, setForm] = useState({ status: 'ongoing' }), [problem, setProblem] = useState(''); const save = async e => { e.preventDefault(); setBusy(true); try { await api.create(kind, form); setOpen(false); setForm({}); reload(); notify(`${title.slice(0, -1)} added.`) } catch (x) { setProblem(x.message) } finally { setBusy(false) } }; const del = async id => { if (!confirm(`Delete this ${title.slice(0, -1).toLowerCase()}? This cannot be undone.`)) return; try { await api.remove(kind, id); reload(); notify('Record removed.') } catch (e) { notify(e.message, 'error') } }; return <><PageIntro title={`Your ${title.toLowerCase()}`} description={`Keep your ${title.toLowerCase()} together. This information helps put medicine checks in context.`} action={<button className="button primary" onClick={() => setOpen(true)}><Plus size={17} />Add {title.slice(0, -1).toLowerCase()}</button>} />{help && <div className="info-banner"><Info size={18} /><span>{help}</span></div>}<Card className="list-card">{loading ? <SkeletonRows /> : error ? <ErrorState text={error} retry={reload} /> : Array.isArray(data) && data.length ? <div className="record-list">{data.map((r, i) => <Record key={r.id || i} item={r} kind={kind} remove={() => del(r.id)} />)}</div> : <Empty icon={kind === 'allergies' ? AlertCircle : kind === 'doctors' ? Stethoscope : HeartPulse} title={`No ${title.toLowerCase()} added yet`} body={`Add your details so your personal record stays up to date.`} action={<button className="button secondary small-btn" onClick={() => setOpen(true)}><Plus size={15} />Add one</button>} />}</Card>{open && <Modal title={`Add ${title.slice(0, -1).toLowerCase()}`} close={() => setOpen(false)}><form className="form-stack" onSubmit={save}><Fields fields={fields} value={form} setValue={setForm} />{problem && <InlineError text={problem} />}<div className="modal-actions"><button className="button secondary" type="button" onClick={() => setOpen(false)}>Cancel</button><button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save record'}</button></div></form></Modal>}</> }
const CONDITION_SUGGESTIONS = (() => {
    const raw = [
        ['Asthma', 'chronic', ['wheezing']], ['Type 2 diabetes', 'chronic', ['diabetes', 'sugar', 'diabetes mellitus']],
        ['Hypertension', 'chronic', ['high blood pressure', 'high bp', 'bp']], ['Heart failure', 'chronic', ['cardiac failure', 'chf']],
        ['Arrhythmia', 'chronic', ['irregular heartbeat', 'atrial fibrillation', 'afib', 'palpitations']],
        ['COPD', 'chronic', ['chronic obstructive pulmonary disease', 'emphysema', 'chronic bronchitis']],
        ['Epilepsy', 'chronic', ['seizures', 'fits']], ['Chronic kidney disease', 'chronic', ['ckd', 'kidney disease', 'renal failure', 'kidney failure']],
        ['Type 1 diabetes', 'chronic', ['diabetes']], ['Coronary artery disease', 'chronic', ['heart disease', 'angina', 'cad']],
        ['Hypothyroidism', 'chronic', ['thyroid', 'underactive thyroid']], ['Hyperthyroidism', 'chronic', ['thyroid', 'overactive thyroid']],
        ['Thyroid disorder', 'chronic', ['thyroid', 'goitre']], ['Hepatitis B', 'chronic', ['hepatitis', 'liver']], ['Hepatitis C', 'chronic', ['hepatitis', 'liver']],
        ['Hepatitis', '', ['hepatitis a', 'jaundice', 'liver infection']], ['Anaemia', '', ['anemia', 'low hemoglobin', 'low haemoglobin', 'iron deficiency']],
        ['Liver cirrhosis', 'chronic', ['liver disease', 'cirrhosis']], ['Stomach ulcer', 'chronic', ['peptic ulcer', 'gastric ulcer', 'duodenal ulcer']],
        ['G6PD deficiency', 'chronic', ['g6pd']], ['High cholesterol', 'chronic', ['cholesterol', 'hyperlipidaemia', 'dyslipidemia']], ['Gout', 'chronic', ['uric acid']],
        ['Migraine', 'chronic', ['headache']], ['Depression', 'chronic', []], ['Anxiety disorder', 'chronic', ['anxiety']],
        ['Rheumatoid arthritis', 'chronic', ['arthritis', 'joint pain']], ['Osteoarthritis', 'chronic', ['arthritis', 'joint pain']],
        ['Osteoporosis', 'chronic', []], ['Tuberculosis', '', ['tb']],
        ['Fever', 'acute', []], ['Common cold', 'acute', ['cold', 'cough']], ['Influenza', 'acute', ['flu']],
        ['Urinary tract infection', 'acute', ['uti']], ['Pneumonia', 'acute', []], ['Gastroenteritis', 'acute', ['diarrhoea', 'loose motions', 'stomach flu']],
        ['Dengue', 'acute', []], ['Malaria', 'acute', []], ['Typhoid', 'acute', []], ['COVID-19', 'acute', ['covid', 'coronavirus']],
        ['Acute bronchitis', 'acute', ['bronchitis']], ['Sinusitis', 'acute', []], ['Tonsillitis', 'acute', ['sore throat']],
        ['Food poisoning', 'acute', []], ['Conjunctivitis', 'acute', ['eye infection']],
    ];
    const seen = new Set();
    return raw.filter(([n]) => { const k = n.toLowerCase(); if (seen.has(k)) return false; seen.add(k); return true })
        .map(([name, type, aliases]) => ({ name, type, aliases }));
})();
const ACUITY_TAG = { chronic: 'Long-term', acute: 'Short-term' };

function ConditionCombo({ name, label, required, value, setValue }) {
    const uid = React.useId(), listId = `${uid}-list`, inputId = `${uid}-input`;
    const [open, setOpen] = useState(false), [active, setActive] = useState(-1);
    const text = value[name] ?? '', q = text.trim().toLowerCase();
    const matches = useMemo(() => {
        if (!q) return CONDITION_SUGGESTIONS.slice(0, 8);
        return CONDITION_SUGGESTIONS.filter(s => s.name.toLowerCase().includes(q) || s.aliases.some(a => a.includes(q)))
            .sort((a, b) => Number(b.name.toLowerCase().startsWith(q)) - Number(a.name.toLowerCase().startsWith(q))).slice(0, 8);
    }, [q]);
    const pick = s => { setValue({ ...value, [name]: s.name, ...(!value.acuity_type && s.type ? { acuity_type: s.type } : {}) }); setOpen(false); setActive(-1) };
    const onKey = e => {
        if (e.key === 'ArrowDown') { e.preventDefault(); if (!open) { setOpen(true); setActive(0) } else setActive(a => matches.length ? (a + 1) % matches.length : -1) }
        else if (e.key === 'ArrowUp') { e.preventDefault(); if (open && matches.length) setActive(a => a <= 0 ? matches.length - 1 : a - 1) }
        else if (e.key === 'Enter' && open && active >= 0 && matches[active]) { e.preventDefault(); pick(matches[active]) }
        else if (e.key === 'Escape' && open) { e.preventDefault(); e.stopPropagation(); setOpen(false) }
        else if (e.key === 'Tab') setOpen(false)
    };
    return <div className="combo-wrap">
        <label htmlFor={inputId}>{label}</label>
        <input id={inputId} role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" aria-activedescendant={open && active >= 0 ? `${uid}-opt-${active}` : undefined}
            autoComplete="off" placeholder="Search or type your own" required={required} value={text}
            onChange={e => { setValue({ ...value, [name]: e.target.value }); setOpen(true); setActive(-1) }}
            onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={onKey} />
        {open && <ul id={listId} role="listbox" className="combo-list" aria-label="Suggested conditions">
            {matches.length ? matches.map((s, i) => <li key={s.name} id={`${uid}-opt-${i}`} role="option" aria-selected={i === active}
                className={`combo-option ${i === active ? 'active' : ''}`} onMouseDown={e => { e.preventDefault(); pick(s) }} onMouseEnter={() => setActive(i)}>
                <span>{s.name}</span>{s.type && <small>{ACUITY_TAG[s.type]}</small>}</li>)
                : <li role="presentation" className="combo-empty">No matching suggestion. Keep typing to use “{text.trim()}” as your own condition.</li>}
        </ul>}
    </div>
}
const LAB_TESTS = (() => {
    const raw = [
        ['Haemoglobin (Hb)', ['g/dL', 'g/L'], ['hb', 'hemoglobin', 'haemoglobin']],
        ['Blood Glucose (Fasting)', ['mg/dL', 'mmol/L'], ['fbs', 'fasting blood sugar', 'fasting glucose', 'blood sugar', 'sugar']],
        ['Blood Glucose (Random)', ['mg/dL', 'mmol/L'], ['rbs', 'random blood sugar', 'random glucose', 'blood sugar', 'sugar']],
        ['HbA1c', ['%', 'mmol/mol'], ['a1c', 'glycated haemoglobin', 'glycosylated hemoglobin']],
        ['Serum Creatinine', ['mg/dL', 'µmol/L'], ['creatinine', 'kidney']],
        ['eGFR', ['mL/min/1.73 m²'], ['gfr', 'kidney function', 'estimated gfr']],
        ['Blood Urea', ['mg/dL', 'mmol/L'], ['urea', 'kidney']],
        ['Total Cholesterol', ['mg/dL', 'mmol/L'], ['cholesterol', 'lipid']],
        ['HDL Cholesterol', ['mg/dL', 'mmol/L'], ['hdl', 'good cholesterol', 'lipid']],
        ['LDL Cholesterol', ['mg/dL', 'mmol/L'], ['ldl', 'bad cholesterol', 'lipid']],
        ['Triglycerides', ['mg/dL', 'mmol/L'], ['tg', 'lipid']],
        ['TSH', ['mIU/L', 'µIU/mL'], ['thyroid', 'thyroid stimulating hormone']],
        ['ALT (SGPT)', ['U/L', 'IU/L'], ['alt', 'sgpt', 'alanine aminotransferase', 'liver']],
        ['AST (SGOT)', ['U/L', 'IU/L'], ['ast', 'sgot', 'aspartate aminotransferase', 'liver']],
        ['Total Bilirubin', ['mg/dL', 'µmol/L'], ['bilirubin', 'jaundice', 'liver']],
        ['Vitamin D', ['ng/mL', 'nmol/L'], ['25-oh vitamin d', 'vit d', 'vitamin d3']],
        ['Vitamin B12', ['pg/mL', 'pmol/L'], ['b12', 'cobalamin', 'vit b12']],
        ['Platelet Count', ['×10³/µL', '×10⁹/L', 'lakh/cumm'], ['platelets', 'plt']],
        ['White Blood Cell Count', ['×10³/µL', '×10⁹/L', 'cells/cumm'], ['wbc', 'tlc', 'total leucocyte count', 'white cells']],
    ];
    const seen = new Set();
    return raw.filter(([n]) => { const k = n.toLowerCase(); if (seen.has(k)) return false; seen.add(k); return true })
        .map(([name, units, aliases]) => ({ name, units, aliases }));
})();
const GENERAL_UNITS = ['mg/dL', 'g/dL', 'mmol/L', 'µmol/L', 'U/L', 'IU/L', '%', 'ng/mL', 'pg/mL', 'mIU/L', 'mL/min/1.73 m²', '×10³/µL'];
const findLabTest = n => LAB_TESTS.find(t => t.name.toLowerCase() === String(n || '').trim().toLowerCase());

function SuggestInput({ label, text, onText, onPick, options, required, placeholder, emptyText }) {
    const uid = React.useId(), listId = `${uid}-list`, inputId = `${uid}-input`;
    const [open, setOpen] = useState(false), [active, setActive] = useState(-1);
    const pick = o => { onPick(o); setOpen(false); setActive(-1) };
    const onKey = e => {
        if (e.key === 'ArrowDown') { e.preventDefault(); if (!open) { setOpen(true); setActive(0) } else setActive(a => options.length ? (a + 1) % options.length : -1) }
        else if (e.key === 'ArrowUp') { e.preventDefault(); if (open && options.length) setActive(a => a <= 0 ? options.length - 1 : a - 1) }
        else if (e.key === 'Enter' && open && active >= 0 && options[active]) { e.preventDefault(); pick(options[active]) }
        else if (e.key === 'Escape' && open) { e.preventDefault(); e.stopPropagation(); setOpen(false) }
        else if (e.key === 'Tab') setOpen(false)
    };
    return <div className="combo-wrap">
        <label htmlFor={inputId}>{label}</label>
        <input id={inputId} role="combobox" aria-expanded={open} aria-controls={listId} aria-autocomplete="list" aria-activedescendant={open && active >= 0 ? `${uid}-opt-${active}` : undefined}
            autoComplete="off" placeholder={placeholder} required={required} value={text}
            onChange={e => { onText(e.target.value); setOpen(true); setActive(-1) }}
            onFocus={() => setOpen(true)} onBlur={() => setOpen(false)} onKeyDown={onKey} />
        {open && <ul id={listId} role="listbox" className="combo-list" aria-label={label}>
            {options.length ? options.map((o, i) => <li key={o.key} id={`${uid}-opt-${i}`} role="option" aria-selected={i === active}
                className={`combo-option ${i === active ? 'active' : ''}`} onMouseDown={e => { e.preventDefault(); pick(o) }} onMouseEnter={() => setActive(i)}>
                <span>{o.label}</span>{o.tag && <small>{o.tag}</small>}</li>)
                : <li role="presentation" className="combo-empty">{emptyText}</li>}
        </ul>}
    </div>
}

function TestNameField({ label, required, value, setValue }) {
    const text = value.test_name ?? '', q = text.trim().toLowerCase();
    const options = useMemo(() => {
        const list = q ? LAB_TESTS.filter(t => t.name.toLowerCase().includes(q) || t.aliases.some(a => a.includes(q)))
            .sort((a, b) => Number(b.name.toLowerCase().startsWith(q)) - Number(a.name.toLowerCase().startsWith(q))) : LAB_TESTS;
        return list.slice(0, 8).map(t => ({ key: t.name, label: t.name, tag: t.units[0] }));
    }, [q]);
    const onText = t => { const hit = findLabTest(t), next = { ...value, test_name: t }; if (hit && !value.unit) next.unit = hit.units[0]; setValue(next) };
    const onPick = o => {
        const t = findLabTest(o.key), prev = findLabTest(value.test_name);
        const keep = value.unit && (prev === t || !(prev?.units || []).includes(value.unit));
        setValue({ ...value, test_name: t.name, unit: keep ? value.unit : t.units[0] });
    };
    return <SuggestInput label={label} text={text} onText={onText} onPick={onPick} options={options} required={required}
        placeholder="Search or type a test" emptyText={`No matching test. Keep typing to use “${text.trim()}” as your own test name.`} />
}

function UnitField({ label, value, setValue }) {
    const test = findLabTest(value.test_name), text = value.unit ?? '', q = text.trim().toLowerCase();
    const options = test ? test.units.map((u, i) => ({ key: u, label: u, tag: i === 0 ? 'Usual' : '' }))
        : (q ? GENERAL_UNITS.filter(u => u.toLowerCase().includes(q)) : GENERAL_UNITS).slice(0, 8).map(u => ({ key: u, label: u }));
    return <SuggestInput label={label} text={text} onText={u => setValue({ ...value, unit: u })} onPick={o => setValue({ ...value, unit: o.key })} options={options}
        placeholder="Suggested, you can edit" emptyText={`No matching unit. Keep typing to use “${text.trim()}” as your own unit.`} />
}
function Fields({ fields, value, setValue }) { return <div className="field-grid">{fields.map(([name, label, type = 'text', opts]) => type === 'combo' ? <ConditionCombo key={name} name={name} label={label} required={opts === true} value={value} setValue={setValue} /> : type === 'testname' ? <TestNameField key={name} label={label} required={opts === true} value={value} setValue={setValue} /> : type === 'unit' ? <UnitField key={name} label={label} value={value} setValue={setValue} /> : type === 'note' ? <p key={name} className="field-wide field-help">{label}</p> : <label key={name}>{label}{type === 'select' ? <select required={Array.isArray(opts) && ['name', 'acuity_type', 'severity'].includes(name)} value={value[name] ?? ''} onChange={e => setValue({ ...value, [name]: e.target.value })}><option value="">Select…</option>{opts.map(o => { const [v, l] = Array.isArray(o) ? o : [o, o[0].toUpperCase() + o.slice(1)]; return <option key={v} value={v}>{l}</option> })}</select> : <input type={type} step={type === 'number' ? 'any' : undefined} required={opts === true} value={value[name] ?? ''} onChange={e => setValue({ ...value, [name]: e.target.value })} />}</label>)}</div> }
function Profile({ notify }) {
    const { data, loading, error, reload } = useLoad(api.profile);
    const [form, setForm] = useState({}), [busy, setBusy] = useState(false), [err, setErr] = useState(''), [open, setOpen] = useState(false);
    useEffect(() => { if (data) setForm({ ...data }) }, [data]);

    const personalFields = [['full_name', 'Full name', 'text', true], ['age', 'Age', 'number'], ['sex', 'Sex', 'select', ['female', 'male', 'other']], ['blood_group', 'Blood group', 'select', ['A+', 'A-', 'B+', 'B-', 'AB+', 'AB-', 'O+', 'O-']]];
    const medicalFields = [['is_pregnant', 'Currently pregnant?', 'select', ['true', 'false']], ['kidney_egfr', 'Kidney function (eGFR)', 'number'], ['liver_note', 'Liver health notes']];

    const renderField = ([n, l, t = 'text', opts]) => (
        <label key={n}>{l}
            {t === 'select'
                ? <select value={form?.[n] ?? ''} onChange={e => setForm({ ...form, [n]: e.target.value })}><option value="">Prefer not to say</option>{opts.map(o => <option key={o} value={o}>{o === 'true' ? 'Yes' : o === 'false' ? 'No' : o}</option>)}</select>
                : <input type={t} min={t === 'number' ? 0 : undefined} max={n === 'age' ? 130 : n === 'kidney_egfr' ? 200 : undefined} required={opts === true} value={form?.[n] ?? ''} onChange={e => setForm({ ...form, [n]: e.target.value })} />}
        </label>
    );

    const save = async e => {
        e.preventDefault(); setBusy(true); setErr('');
        try {
            await api.saveProfile({ ...form, age: form.age === '' ? null : Number(form.age), kidney_egfr: form.kidney_egfr === '' ? null : Number(form.kidney_egfr), is_pregnant: form.is_pregnant === 'true' || form.is_pregnant === true });
            reload(); notify('Your profile has been saved.')
        } catch (x) { setErr(x.message) } finally { setBusy(false) }
    };

    return <>
        <PageIntro title="Your profile" description="The details that help make medicine checks more personal and useful." />
        <div className="info-banner"><Info size={18} /><span>Pregnancy and kidney function can affect how medicines are checked. Leave a value blank if it is unknown.</span></div>
        {loading ? <Loader /> : error && !form ? <ErrorState text={error} retry={reload} /> :
            <form className="profile-stack" onSubmit={save}>
                <Card className="form-card">
                    <div className="form-section-heading"><span className="form-section-icon"><UserRound size={18} /></span><div><strong>Personal information</strong><p>Keep these details up to date.</p></div></div>
                    <div className="form-stack"><div className="field-grid">{personalFields.map(renderField)}</div></div>
                </Card>

                <Card className="form-card medical-card">
                    <button type="button" className="collapse-toggle" aria-expanded={open} aria-controls="medical-panel" onClick={() => setOpen(v => !v)}>
                        <span className="form-section-heading"><span className="form-section-icon"><HeartPulse size={18} /></span><span><strong>Medical &amp; health information</strong><p>Optional. Used for pregnancy and kidney checks.</p></span></span>
                        <ChevronRight size={18} className={`collapse-chevron ${open ? 'open' : ''}`} aria-hidden="true" />
                    </button>
                    <div id="medical-panel" className={`collapsible ${open ? 'open' : ''}`} aria-hidden={!open}>
                        <div className="collapsible-inner"><div className="form-stack medical-fields"><div className="field-grid">{medicalFields.map(renderField)}</div></div></div>
                    </div>
                </Card>

                {err && <InlineError text={err} />}
                <div className="form-footer profile-footer"><span><ShieldCheck size={15} />Visible only to you</span><button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save profile'} <ArrowRight size={16} /></button></div>
            </form>}
    </>
} function Labs({ notify }) { const { data, loading, error, reload } = useLoad(() => api.list('labs')), latest = useLoad(() => api.list('labs/latest')); const [open, setOpen] = useState(false), [f, sf] = useState({}), [err, se] = useState(''), [busy, sb] = useState(false); const fields = [['test_name', 'Test name', 'testname', true], ['value', 'Result value', 'number', true], ['unit', 'Unit', 'unit'], ['taken_on', 'Date taken', 'date', true], ['reference_low', 'Reference low', 'number'], ['reference_high', 'Reference high', 'number'], ['_ref_note', 'Enter the reference range shown on your laboratory report. Normal ranges may vary by laboratory, age, sex and testing method.', 'note']]; const save = async e => { e.preventDefault(); sb(true); try { await api.create('labs', { ...f, value: Number(f.value), reference_low: f.reference_low ? Number(f.reference_low) : null, reference_high: f.reference_high ? Number(f.reference_high) : null }); setOpen(false); sf({}); reload(); latest.reload(); notify('Test result added.') } catch (x) { se(x.message) } finally { sb(false) } }; return <><PageIntro title="Test results" description="Your saved laboratory results." action={<button className="button primary" onClick={() => setOpen(true)}><Plus size={17} />Add result</button>} /><Card className="latest-card"><SectionTitle>Latest by test</SectionTitle>{latest.loading ? <SkeletonRows count={2} /> : latest.error ? <ErrorState text={latest.error} retry={latest.reload} /> : Array.isArray(latest.data) && latest.data.length ? <div className="latest-grid">{latest.data.map((x, i) => <div className="lab-tile" key={x.id || i}><span className="eyebrow">{x.test_name}</span><strong>{x.value} <small>{x.unit}</small></strong><span className={`badge ${x.flag || 'neutral'}`}>{x.flag || 'No range flag'}</span><small className="muted">{x.taken_on}</small><LabHistoryNote result={x} results={data} /></div>)}</div> : <p className="muted small">Your latest results will appear here.</p>}</Card><Card className="list-card"><SectionTitle>All results</SectionTitle>{loading ? <SkeletonRows /> : error ? <ErrorState text={error} retry={reload} /> : Array.isArray(data) && data.length ? <div className="record-list">{data.map((r, i) => <Record key={r.id || i} item={r} kind="labs" remove={async () => { if (confirm('Delete this result?')) { try { await api.remove('labs', r.id); reload(); latest.reload(); notify('Result removed.') } catch (e) { notify(e.message, 'error') } } }} />)}</div> : <Empty icon={Activity} title="No test results yet" body="Add a result to keep your health history together." action={<button className="button secondary small-btn" onClick={() => setOpen(true)}><Plus size={15} />Add result</button>} />}</Card>{open && <Modal title="Add a test result" close={() => setOpen(false)}><form className="form-stack" onSubmit={save}><Fields fields={fields} value={f} setValue={sf} />{err && <InlineError text={err} />}<div className="modal-actions"><button className="button secondary" type="button" onClick={() => setOpen(false)}>Cancel</button><button className="button primary" disabled={busy}>{busy ? 'Saving…' : 'Save result'}</button></div></form></Modal>}</> }

function Prescriptions({ notify }) { const { data, loading, error, reload } = useLoad(() => api.list('prescriptions')); const usage = useLoad(api.usage), doctors = useLoad(() => api.list('doctors')); const [open, setOpen] = useState(false), [form, setForm] = useState({}), [busy, setBusy] = useState(false), [err, setErr] = useState(''); const [routeParams, setRouteParams] = useSearchParams(); useEffect(() => { if (routeParams.get('action') === 'upload') { setOpen(true); const next = new URLSearchParams(routeParams); next.delete('action'); setRouteParams(next, { replace: true }) } }, [routeParams, setRouteParams]); const upload = async e => { e.preventDefault(); setErr(''); if (form.file && form.file.size > 10 * 1024 * 1024) { setErr('File exceeds the 10 MB limit.'); return } setBusy(true); try { const consent = await api.consent(); if (form.file && !consent.accepted) { setErr('Please accept the photo-reading consent before uploading.'); return } const body = new FormData(); body.set('prescription_date', form.prescription_date); body.set('notes', form.notes || ''); if (form.doctor_id) body.set('doctor_id', form.doctor_id); if (form.file) body.set('file', form.file); const d = await api.upload(body); setOpen(false); setForm({}); reload(); usage.reload(); notify('Prescription added.'); if (d?.reading_status === 'reading' || d?.reading_status === 'ready') location.href = `/prescriptions/${d.id}/check` } catch (x) { setErr(x.message) } finally { setBusy(false) } }; const del = async id => { if (!confirm('Delete this prescription and its medicines?')) return; try { await api.remove('prescriptions', id); reload(); notify('Prescription removed.') } catch (e) { notify(e.message, 'error') } }; return <><PageIntro title="Prescriptions" description="Upload a photo or add a prescription record." action={<button className="button primary" onClick={() => setOpen(true)}><FilePlus2 size={17} />Add prescription</button>} /><Card className="usage-card"><div className="usage-icon"><FileHeart size={19} /></div><div className="usage-content"><div className="eyebrow">PHOTO READING USAGE</div><strong>{usage.loading ? 'Checking availability…' : usage.data ? `${usage.data.remaining} of ${usage.data.limit_per_day} readings remaining today` : 'Usage limit unavailable'}</strong><p>Photo reading sends the file to Google AI. Your permission is required.</p></div><Link className="text-link" to="/consent">Review consent <ArrowRight size={15} /></Link></Card><Card className="list-card">{loading ? <SkeletonRows /> : error ? <ErrorState text={error} retry={reload} /> : Array.isArray(data) && data.length ? <div className="record-list">{data.map(p => <div className="record-row" key={p.id}><span className="record-mark"><FileText size={18} /></span><div className="record-main"><strong>Prescription · {p.prescription_date}</strong><span>{p.notes || p.doctor_as_written || p.doctor_id && 'Linked to a doctor' || 'Medicine list'}</span></div><span className={`badge ${p.reading_status === 'failed' ? 'danger' : p.reading_status === 'reading' ? 'caution' : ''}`}>{({ none: 'Saved', ready: 'Ready to review', reading: 'Reading', failed: 'Needs attention' })[p.reading_status] || 'Saved'}</span>{p.reading_status === 'failed' && <button className="text-link" onClick={async () => { try { await api.read(p.id); notify('Reading started.'); reload() } catch (e) { notify(e.message, 'error') } }}>Read again</button>}<Link className="icon-button" to={`/prescriptions/${p.id}/check`} aria-label="Review prescription"><ChevronRight size={18} /></Link><button className="icon-button danger-hover" onClick={() => del(p.id)} aria-label="Delete prescription"><Trash2 size={16} /></button></div>)}</div> : <Empty icon={FileText} title="Your prescriptions live here" body="Add your first prescription to start building a clear medicine history." action={<button className="button secondary small-btn" onClick={() => setOpen(true)}><Plus size={15} />Add prescription</button>} />}</Card>{open && <Modal title="Add a prescription" close={() => setOpen(false)}><form className="form-stack" onSubmit={upload}><label>Prescription date<input required type="date" max={localDay()} value={form.prescription_date || ''} onChange={e => setForm({ ...form, prescription_date: e.target.value })} /></label><label>Doctor (optional)<select value={form.doctor_id || ''} onChange={e => setForm({ ...form, doctor_id: e.target.value })}><option value="">No doctor selected</option>{(doctors.data || []).map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</select></label><label>Notes<textarea rows="3" value={form.notes || ''} onChange={e => setForm({ ...form, notes: e.target.value })} /></label><label>Prescription photo or PDF<input type="file" accept="image/jpeg,image/png,.pdf" onChange={e => setForm({ ...form, file: e.target.files?.[0] })} /><small className="muted">JPG, PNG or PDF · up to 10 MB. Photo reading requires consent.</small></label>{form.file && <ConsentPrompt />}{err && <InlineError text={err} />}<div className="modal-actions"><button type="button" className="button secondary" onClick={() => setOpen(false)}>Cancel</button><button disabled={busy || Boolean(form.file && usage.data && usage.data.remaining === 0)} className="button primary">{busy ? 'Adding…' : 'Save prescription'}</button></div></form></Modal>}</> }
function ConsentPrompt() { const { data, loading, reload } = useLoad(api.consent); const [accepted, setAccepted] = useState(false), [busy, sb] = useState(false), [err, se] = useState(''); if (loading) return <Loader text="Checking photo consent…" />; if (data?.accepted) return <div className="soft-note"><ShieldCheck size={16} />Photo reading consent is on file.</div>; return <div className="consent-box"><strong>Photo reading consent</strong><ConsentText text={data?.text} /><label className="check-line"><input type="checkbox" checked={accepted} onChange={e => setAccepted(e.target.checked)} />I agree to send this prescription for AI reading.</label>{err && <InlineError text={err} />}<button type="button" className="text-link" disabled={!accepted || busy} onClick={async () => { sb(true); try { await api.acceptConsent({ accept: true, version: data?.version }); reload(); se('') } catch (e) { se(e.message) } finally { sb(false) } }}>{busy ? 'Saving consent…' : 'Save my consent'}</button></div> }
function PrescriptionCheck({ notify }) {
    const { id } = useParams(), { data: pres, loading, error, reload } = useLoad(() => api.prescription(id), [id]);
    const { data: meds, loading: ml, error: me, reload: mr } = useLoad(() => api.medicines(id), [id]);
    const [photo, setPhoto] = useState(''), [showPhoto, setShowPhoto] = useState(false), [nothing, sn] = useState(false), [form, sf] = useState({}), [err, se] = useState('');
    const [rereading, setRereading] = useState(false), [waited, setWaited] = useState(0), lastStatus = React.useRef(null);
    useEffect(() => { let alive = true; api.prescriptionFile(id).then(u => alive && setPhoto(u)).catch(() => { }); return () => { alive = false; if (photo) URL.revokeObjectURL(photo) } }, [id]);
    // While the AI is reading: check again every 3 seconds.
    useEffect(() => { if (pres?.reading_status === 'reading') { const t = setInterval(() => { setWaited(w => w + 3); reload() }, 3000); return () => clearInterval(t) } }, [pres?.reading_status]);
    // When reading ends (ready or failed), load the medicines again. Before, the list was only loaded once, so it stayed empty.
    useEffect(() => { const s = pres?.reading_status; if (lastStatus.current === 'reading' && s && s !== 'reading') mr(); if (s && s !== 'reading') setWaited(0); if (s) lastStatus.current = s }, [pres?.reading_status]);
    if (error && !pres) return <ErrorState text={error} retry={reload} />;
    if (!pres) return <Loader text="Opening your prescription…" />;
    const list = Array.isArray(meds) ? meds : [], waiting = list.filter(m => !m.confirmed), flagged = waiting.filter(m => m.unclear);
    const reading = pres.reading_status === 'reading', slow = reading && waited >= 240;
    const canConfirm = nothing && !reading && list.length > 0 && flagged.length === 0;
    const add = async e => { e.preventDefault(); try { await api.addMedicine(id, { ...form, duration_days: form.duration_days ? Number(form.duration_days) : null }); sf({}); se(''); mr(); notify('Medicine added.') } catch (x) { se(x.message) } };
    const finish = async () => { try { await api.confirmPrescription(id); notify('Prescription confirmed.'); location.href = '/safety' } catch (e) { se(e.message) } };
    const readAgain = async () => { setRereading(true); se(''); try { await api.read(id); sn(false); reload(); notify('Reading started.') } catch (x) { se(x.message) } finally { setRereading(false) } };
    const readAgainButton = <button className="button secondary small-btn" onClick={readAgain} disabled={rereading}>{rereading ? 'Starting…' : 'Read again'}</button>;
    return <>
        <PageIntro title="Review your prescription" description="Check each medicine against the original prescription." action={<Link className="button secondary" to="/prescriptions">Back to prescriptions</Link>} />
        {reading && <div className="server-banner"><Loader text="Reading…" />{slow ? 'This is taking longer than usual. You can read it again or add medicines by hand.' : 'Reading the prescription. Medicines will appear here when ready.'}{slow && pres.has_file && readAgainButton}</div>}
        {pres.reading_status === 'failed' && <div className="info-banner"><AlertTriangle size={18} /><span>{pres.reading_error || 'We could not read this prescription.'}</span>{pres.has_file && readAgainButton}</div>}
        <div className="review-grid">
            <Card><SectionTitle>Prescription photo <button className="text-link" onClick={() => setShowPhoto(v => !v)}>{showPhoto ? 'Hide photo' : 'Show photo'}</button></SectionTitle>{showPhoto && photo ? <img className="prescription-image" src={photo} alt="Uploaded prescription" /> : showPhoto ? <p className="muted small">Photo unavailable or this prescription has no file.</p> : <p className="muted small">Open the photo to check the medicine list.</p>}{pres.reading_note && <p className="support-note">{pres.reading_note}</p>}</Card>
            <Card><SectionTitle>Medicines on this prescription</SectionTitle>
                {ml && !meds ? <SkeletonRows /> : me && !meds ? <ErrorState text={me} retry={mr} /> : list.length ? <div className="record-list">{list.map(m => m.autofill ? <SmartMedicineReview key={m.id} m={m} refresh={mr} notify={notify} /> : <MedicineRow key={m.id} m={m} refresh={mr} notify={notify} />)}</div>
                    : reading ? <SkeletonRows />
                        : pres.reading_status === 'ready' ? <Empty icon={Pill} title="No medicines were found" body="The AI could not find a medicine line in this photo. Check the photo, read it again, or add medicines by hand below." action={pres.has_file ? readAgainButton : null} />
                            : <Empty icon={Pill} title="No medicines yet" body="Add medicines as written on the prescription." />}
                {pres.reading_status === 'ready' && pres.has_file && list.length > 0 && <p className="micro-copy">Something missing or wrong? <button className="text-link" onClick={readAgain} disabled={rereading}>Read the photo again</button>. Medicines you confirmed or added by hand stay. Waiting ones are replaced. This uses one of today’s readings.</p>}
                <details className="patient-details"><summary>Add a missing medicine</summary><form className="form-stack add-medicine-form" onSubmit={add}><strong>Add a medicine by hand</strong><div className="field-grid"><label>Medicine name<input required value={form.name || ''} onChange={e => sf({ ...form, name: e.target.value })} /></label><label>Strength<input value={form.strength || ''} onChange={e => sf({ ...form, strength: e.target.value })} /></label><label>Dose<input value={form.dose || ''} onChange={e => sf({ ...form, dose: e.target.value })} /></label><label>Frequency<input value={form.frequency || ''} onChange={e => sf({ ...form, frequency: e.target.value })} /></label></div><button className="button secondary small-btn"><Plus size={15} />Add medicine</button></form></details>
            </Card>
        </div>
        <Card className="confirm-card">
            <label className="check-line"><input type="checkbox" checked={nothing} onChange={e => sn(e.target.checked)} />I checked the photo, nothing is missing.</label>
            <button disabled={!canConfirm} className="button primary" onClick={finish}>Confirm medicines <ArrowRight size={16} /></button>
            <div className="confirm-notes">
                <p className="micro-copy">Saves this list and opens Safety check.</p>
                {flagged.length > 0 && <p className="small">{flagged.length} medicine{flagged.length > 1 ? 's' : ''} still need{flagged.length > 1 ? '' : 's'} review. Choose Review or Edit, save the checked details, then confirm the medicine.</p>}
                {!reading && list.length === 0 && <p className="small">Add at least one medicine to continue.</p>}
                {err && <InlineError text={err} />}
            </div>
        </Card>
    </>
}
function MedicineRow({ m, refresh, notify }) {
    const [editing, setEditing] = useState(false), [f, sf] = useState({}), [suggestion, su] = useState(null), [busy, sb] = useState(false), [err, se] = useState('');
    // No active ingredient saved: ask the brand list for a suggestion. It is only shown, never saved by itself.
    useEffect(() => { let alive = true; if (!m.salt_name && m.name) api.brand(m.name).then(r => alive && su(r?.match || null)).catch(() => { }); else su(null); return () => { alive = false } }, [m.id, m.name, m.salt_name]);
    const startEdit = () => { sf({ name: m.name || '', strength: m.strength || '', dose: m.dose || '', frequency: m.frequency || '', duration: String(m.duration_days ?? m.suggested_duration_days ?? ''), salt: m.salt_name || '' }); se(''); setEditing(true) };
    const set = key => e => sf({ ...f, [key]: e.target.value });
    const save = async andConfirm => {
        const name = (f.name || '').trim(); if (!name) { se('Enter the medicine name.'); return }
        const raw = (f.duration || '').trim(), days = raw === '' ? null : Number(raw);
        if (days !== null && (!Number.isInteger(days) || days < 1 || days > 3650)) { se('Duration must be a whole number of days from 1 to 3650, or blank.'); return }
        const durationChanged = days !== (m.duration_days ?? null), clean = v => (v || '').trim() || null;
        sb(true); se('');
        try {
            await api.updateMedicine(m.id, { name, strength: clean(f.strength), dose: clean(f.dose), frequency: clean(f.frequency), duration_days: days, start_date: m.start_date || null, end_date: durationChanged ? null : (m.end_date || null) }, andConfirm);
            if ((f.salt || '').trim() !== (m.salt_name || '')) await api.setSalt(m.id, clean(f.salt));
            setEditing(false); refresh(); notify(andConfirm ? 'Medicine confirmed.' : 'Medicine saved.')
        } catch (x) { se(x.message) } finally { sb(false) }
    };
    const remove = async () => { if (!confirm(`Remove ${m.name} from this prescription?`)) return; sb(true); try { await api.remove('medicines', m.id); refresh(); notify('Medicine removed.') } catch (x) { se(x.message); sb(false) } };
    const lookup = async () => { try { const r = await api.brand(f.name || m.name); su(r?.match || null); if (!r?.match) notify(r?.ambiguous_salts?.length ? 'Several products share this name (' + r.ambiguous_salts.join(' / ') + '). Enter the ingredient from your pack.' : 'Ingredient not verified. No brand match found, so enter the active ingredient by hand.') } catch (x) { notify(x.message, 'error') } };
    const confirmIngredient = async () => { try { await api.setSalt(m.id, m.salt_name); refresh(); notify('Active ingredient confirmed.') } catch (x) { notify(x.message, 'error') } };
    const useSuggestion = async () => { try { await api.setSalt(m.id, suggestion.salt); refresh(); notify('Active ingredient saved. Please check it is right for your pack.') } catch (x) { notify(x.message, 'error') } };

    const showWritten = m.written_text && m.written_text.trim().toLowerCase() !== (m.name || '').trim().toLowerCase();
    return <div className={`medicine-row ${m.unclear ? 'unclear' : ''}`}>
        <div className="record-mark"><Pill size={17} /></div>
        <div className="record-main">
            <strong>{m.name}{m.strength ? ` · ${m.strength}` : ''}</strong>
            {showWritten && <details className="ui-source-text"><summary>Original extracted text</summary><p>{m.written_text}</p></details>}
            <ExtractionFields medicine={m} />
            <span className="med-meta">Active ingredient: {m.salt_name ? <strong>{m.salt_name}</strong> : <span className="med-missing">Ingredient not verified. It will not be fully checked for interactions until an ingredient is added.</span>}</span>
            {m.salt_name && !['verified', 'patient_confirmed'].includes(m.ingredient_status) && <div className="soft-note">{m.ingredient_label}. <button className="text-link" onClick={confirmIngredient}>Ingredient is correct</button></div>}
            {!m.salt_name && suggestion && <div className="soft-note">Possible active ingredient: <strong>{suggestion.salt}</strong> ({suggestion.how === 'close' ? 'close spelling match, please check' : suggestion.verified ? 'from a verified manufacturer or official source' : 'from an unverified brand list, please check it against your pack'}) <button className="text-link" onClick={useSuggestion}>Use this</button></div>}
            {m.confirmed ? <span className="badge">Confirmed</span> : m.unclear ? <span className="badge caution">Needs review</span> : <span className="badge neutral">Waiting for your confirmation</span>}
            {m.problems?.map((p, i) => <span className="small" key={i}>{p}</span>)}
            {editing && <div className="salt-editor med-edit">
                <div className="field-grid">
                    <label>Medicine name<input value={f.name} onChange={set('name')} maxLength={200} /><small className="med-hint">Only the medicine name, for example “Dolo 650”. Put dose, frequency and duration in their own boxes.</small></label>
                    <label>Strength<input value={f.strength} onChange={set('strength')} /></label>
                    <label>Dose<input value={f.dose} onChange={set('dose')} /></label>
                    <label>Frequency<input value={f.frequency} onChange={set('frequency')} /></label>
                    <label>Duration (days)<input type="number" min="1" max="3650" step="1" value={f.duration} onChange={set('duration')} /><small className="med-hint">{m.duration_text ? `As written: “${m.duration_text}”. ` : ''}Leave blank if the prescription does not say.</small></label>
                    <label>Active ingredient (salt)<input value={f.salt} onChange={set('salt')} placeholder="Enter salt or combination" />{suggestion && suggestion.salt !== f.salt && <small className="med-hint">Suggested: {suggestion.salt} <button type="button" className="text-link" onClick={() => sf({ ...f, salt: suggestion.salt })}>Use suggestion</button></small>}</label>
                </div>
                <div className="med-edit-actions">
                    <button type="button" className="button secondary small-btn" disabled={busy} onClick={() => save(false)}>Save changes</button>
                    {!m.confirmed && <button type="button" className="button primary small-btn" disabled={busy} onClick={() => save(true)}>Save &amp; confirm</button>}
                    <button type="button" className="text-link" onClick={lookup}>Look up brand <Search size={14} /></button>
                    <button type="button" className="text-link danger-link" disabled={busy} onClick={remove}>Remove medicine</button>
                </div>
                {err && <InlineError text={err} />}
            </div>}
        </div>
        <button className="icon-button" onClick={() => editing ? setEditing(false) : startEdit()} aria-label={editing ? 'Close editor' : 'Edit medicine'}>{editing ? <X size={16} /> : <Pencil size={16} />}</button>
    </div>
}
function Medicines({ notify }) { return <MedicinesPage notify={notify} /> }
function Safety() { return <SafetyPage /> }
function IconBySeverity({ severity = '' }) { return /major|avoid|allergy/i.test(severity) ? <ShieldAlert size={19} /> : /moderate|caution|check|timing/i.test(severity) ? <AlertTriangle size={19} /> : <Info size={19} /> }
function pretty(s) { return s.replaceAll('_', ' ').replace(/^./, x => x.toUpperCase()) }
function Questions({ notify }) { const q = useLoad(api.questions), history = useLoad(api.answers); const [vals, sv] = useState({}), [err, se] = useState(''), [busy, sb] = useState(''); const submit = async item => { sb(item.key); se(''); let value = vals[item.key]; if (item.answer_type === 'number') value = Number(value); if (item.answer_type === 'yes_no') value = value === 'true'; const body = { key: item.key, value }; if (item.condition_id) body.condition_id = item.condition_id; try { const result = await api.answer(body); sv({}); q.reload(); history.reload(); notify(result.remaining?.length ? 'Answer saved. There is another question.' : 'Answer saved.') } catch (e) { se(e.message) } finally { sb('') } }; return <><PageIntro title="Follow-up questions" description="A few details can help your health check better reflect what you have shared." /><Card><SectionTitle>Questions to answer</SectionTitle>{q.loading ? <SkeletonRows /> : q.error ? <ErrorState text={q.error} retry={q.reload} /> : Array.isArray(q.data) && q.data.length ? q.data.map(item => <div className="question-card" key={`${item.key}-${item.condition_id}`}><div><strong>{item.text}</strong><p>{item.why}</p></div><div className="question-answer">{item.answer_type === 'yes_no' ? <select aria-label={item.text} value={vals[item.key] ?? ''} onChange={e => sv({ ...vals, [item.key]: e.target.value })}><option value="">Choose…</option><option value="true">Yes</option><option value="false">No</option></select> : <label><span>{item.unit || 'Value'}</span><input type="number" min={item.min_value} max={item.max_value} value={vals[item.key] ?? ''} onChange={e => sv({ ...vals, [item.key]: e.target.value })} /></label>}<button className="button primary small-btn" disabled={busy === item.key || vals[item.key] == null || vals[item.key] === ''} onClick={() => submit(item)}>{busy === item.key ? 'Saving…' : 'Save answer'}</button></div>{err && <InlineError text={err} />}</div>) : <Empty icon={CheckCircle2} title="No questions right now" body="If more information is needed, it will appear here." />}</Card><Card className="list-card"><SectionTitle>Answers you have shared</SectionTitle>{history.loading ? <SkeletonRows count={2} /> : history.error ? <ErrorState text={history.error} /> : Array.isArray(history.data) && history.data.length ? <div className="record-list">{history.data.map(a => <div className="record-row" key={a.id}><span className="record-mark"><UserRound size={17} /></span><div className="record-main"><strong>{pretty(a.key)}: {String(a.answer)}</strong><span>{a.answered_at} · Told by the patient</span></div><span className="badge neutral">Patient reported</span></div>)}</div> : <p className="muted small">Your saved answers will appear here.</p>}</Card></> }
function Today() { return <TodayPage /> }

function Timeline() { return <TimelinePage /> }
function SearchResults() { const loc = useLocation(), go = useNavigate(), term = new URLSearchParams(loc.search).get('q') || '', [searchTerm, setSearchTerm] = useState(term); useEffect(() => setSearchTerm(term), [term]); const { data, loading, error, reload } = useLoad(() => term.length >= 2 ? api.search(term) : Promise.resolve([]), [term]); return <><PageIntro title="Search your records" description={term ? `Results for “${term}”` : 'Enter at least two characters to find a saved record.'} /><Card><form className="ms-record-search" onSubmit={event => { event.preventDefault(); if (searchTerm.trim().length >= 2) go(`/search?q=${encodeURIComponent(searchTerm.trim())}`) }}><label htmlFor="ms-record-search-input">Search your health records</label><div><input id="ms-record-search-input" value={searchTerm} onChange={event => setSearchTerm(event.target.value)} required minLength={2} /><button className="button primary" type="submit"><Search size={17} />Search</button></div></form></Card>{term.length >= 2 && <Card>{loading ? <SkeletonRows /> : error ? <ErrorState text={error} retry={reload} /> : data?.length ? <div className="record-list">{data.map((x, i) => <Link className="record-row search-result" to={x.kind === 'medicine' ? `/prescriptions/${x.prescription_id}/check` : `/${({ prescription: 'prescriptions', doctor: 'doctors', condition: 'conditions', allergy: 'allergies', lab: 'labs' })[x.kind] || 'timeline'}`} key={x.id || i}><span className="record-mark"><Search size={17} /></span><div className="record-main"><strong>{x.title}</strong><span>{pretty(x.kind)} · {x.detail} {x.date && `· ${x.date}`}</span></div><ChevronRight size={17} /></Link>)}</div> : <Empty icon={Search} title="No matching records" body="Try another name or search term." />}</Card>}</> }
function Summary() { return <SummaryPage /> }
function Emergency({ notify }) { return <EmergencyPage notify={notify} /> }
function Vaccines({ notify }) { return <VaccinesPage notify={notify} /> }
function Privacy({ notify }) { return <PrivacyPage notify={notify} /> }
function Consent({ notify }) { const { data, loading, error, reload } = useLoad(api.consent); const [accepted, sa] = useState(false), [busy, sb] = useState(false), [err, se] = useState(''); const save = async () => { sb(true); se(''); try { await api.acceptConsent({ accept: true, version: data.version }); reload(); notify('Photo-reading consent saved.') } catch (e) { se(e.message) } finally { sb(false) } }; return <><PageIntro title="Photo-reading consent" description="You choose whether your prescription photo can be sent for AI reading." /><Card className="consent-page-card">{loading ? <Loader /> : error ? <ErrorState text={error} retry={reload} /> : <><div className="consent-hero"><span className="empty-icon"><ShieldCheck size={25} /></span><h3>Before we read a prescription photo</h3></div><ConsentText text={data?.text} /><div className="support-note">Your health checks and standard safety explanations still work if you do not give consent.</div>{data?.accepted ? <div className="soft-note"><CheckCircle2 size={17} />Consent is active. You can withdraw it anytime in Privacy & data.</div> : <><label className="check-line"><input type="checkbox" checked={accepted} onChange={e => sa(e.target.checked)} />I agree to send prescription photos for AI reading. I understand the photo is sent to Google AI and that I need to check the results.</label>{err && <InlineError text={err} />}<button className="button primary" disabled={!accepted || busy} onClick={save}>{busy ? 'Saving…' : 'I agree and continue'}</button></>}</>}</Card></> }
function Goodbye() { return <div className="auth-page"><div className="auth-panel"><div className="auth-form-wrap"><span className="empty-icon"><CheckCircle2 size={25} /></span><div className="eyebrow">ACCOUNT DELETED</div><h2>Your account has been removed.</h2><p className="muted">Your account and associated health information have been deleted.</p><Link className="button primary" to="/login">Return to sign in</Link></div></div></div> }
function NotFound() { return <div className="page-empty"><Empty icon={Search} title="We couldn’t find that page" body="The link may have changed or the page may have moved." action={<Link className="button primary small-btn" to="/">Go to your overview</Link>} /></div> }
function AuthPage({ notify, darkMode, toggleTheme }) { const { login, signup } = useAuth(), [tab, st] = useState('login'), [email, se] = useState(''), [pass, sp] = useState(''), [busy, sb] = useState(false), [err, serr] = useState(''); const submit = async e => { e.preventDefault(); serr(''); if (tab === 'signup' && (pass.length < 8 || pass.length > 72)) { serr('Use a password between 8 and 72 characters.'); return } sb(true); try { tab === 'login' ? await login(email, pass) : await signup(email, pass); notify('You’re signed in. Welcome to MedSafety.') } catch (x) { serr(x.message) } finally { sb(false) } }; return <div className="auth-page"><div className="auth-visual"><Brand /><div className="auth-promise"><div className="hero-orbit"><span className="orbit orbit-1" /><span className="orbit orbit-2" /><span className="orbit-core"><HeartPulse size={40} /></span><span className="float-chip chip-a"><ShieldCheck size={16} /> Private by design</span><span className="float-chip chip-b"><Pill size={16} /> Medicines, understood</span></div><p className="eyebrow">CARE THAT CONNECTS THE DOTS</p><h1>Your medicines.<br />Your story.<br /><em>One clear picture.</em></h1><p className="auth-copy">Bring your health information together and understand what to ask your care team.</p><div className="promise-points"><span><Check size={14} />Your own health record</span><span><Check size={14} />Clear, simple explanations</span><span><Check size={14} />You stay in control</span></div></div><div className="auth-disclaimer">A helpful companion to your care team <span>·</span> Never a replacement</div></div><div className="auth-panel"><div className="auth-mobile-logo"><Brand /></div><div className="auth-form-wrap"><div className="ms-auth-theme"><ThemeSwitch /></div><div className="eyebrow">WELCOME TO MEDSAFETY</div><h2>{tab === 'login' ? 'Good to see you again' : 'Let’s get you started'}</h2><p className="muted">{tab === 'login' ? 'Sign in to your personal health space.' : 'Create an account to begin your health record.'}</p><div className="auth-tabs"><button className={tab === 'login' ? 'selected' : ''} onClick={() => st('login')}>Sign in</button><button className={tab === 'signup' ? 'selected' : ''} onClick={() => st('signup')}>Create account</button></div><form className="form-stack" onSubmit={submit}><FloatingField label="Email address" type="email" name="email" autoComplete={tab === 'login' ? 'username' : 'email'} required value={email} onChange={e => se(e.target.value)} /><label>Password<input type="password" autoComplete={tab === 'login' ? 'current-password' : 'new-password'} required minLength={tab === 'signup' ? 8 : undefined} maxLength={tab === 'signup' ? 72 : undefined} value={pass} onChange={e => sp(e.target.value)} placeholder={tab === 'signup' ? 'At least 8 characters' : 'Your password'} /></label>{err && <InlineError text={err} />}<button className="button primary wide" disabled={busy}>{busy ? <><l-grid size="20" speed="1.5" color="currentColor" />Please wait…</> : tab === 'login' ? 'Sign in to your account' : 'Create my account'} <ArrowRight size={17} /></button></form><div className="auth-safe"><ShieldCheck size={16} />Your information is protected and only visible to you.</div><p className="auth-note">MedSafety provides decision support and does not replace medical advice.</p></div></div></div> }
export default App;
