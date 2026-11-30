import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { getToken, setToken } from '../api/client.js'
import * as ep from '../api/endpoints.js'

const Auth = createContext(null), Theme = createContext(null), Toast = createContext(null)
export const useAuth = () => useContext(Auth)
export const useTheme = () => useContext(Theme)
export const useToast = () => useContext(Toast)

export function ThemeProvider({ children }) {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains('dark'))
  const toggle = () => setDark((d) => {
    document.documentElement.classList.toggle('dark', !d)
    try { localStorage.setItem('ms-theme', !d ? 'dark' : 'light') } catch { /* theme only, no health data */ }
    return !d
  })
  return <Theme.Provider value={{ dark, toggle }}>{children}</Theme.Provider>
}

export function ToastProvider({ children }) {
  const [items, setItems] = useState([])
  const push = useCallback((text, kind = 'ok') => {
    const id = Math.random()
    setItems((a) => [...a, { id, text, kind }])
    setTimeout(() => setItems((a) => a.filter((x) => x.id !== id)), 4500)
  }, [])
  return (
    <Toast.Provider value={push}>{children}
      <div aria-live="polite" role="status" className="fixed bottom-24 md:bottom-6 right-4 left-4 md:left-auto z-50 flex flex-col gap-2 md:w-96">
        {items.map((t) => (
          <div key={t.id} className={`rise rounded-ctl px-4 py-3 shadow-card border font-medium ${t.kind === 'err' ? 'bg-dangerbg text-danger border-danger' : 'bg-surface text-ink border-primary'}`}>
            {t.kind === 'err' ? 'Problem: ' : 'Done: '}{t.text}</div>))}
      </div>
    </Toast.Provider>)
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(!getToken())
  const navigate = useNavigate()
  useEffect(() => { if (getToken()) ep.me().then(setUser).catch(() => {}).finally(() => setReady(true)) }, [])
  useEffect(() => {
    const h = () => { setUser(null); navigate('/login') }
    window.addEventListener('ms-401', h); return () => window.removeEventListener('ms-401', h)
  }, [navigate])
  const signIn = async (email, password) => { const r = await ep.login(email, password); setToken(r.access_token); setUser(await ep.me()) }
  const signOut = () => { setToken(null); setUser(null); navigate('/login') }
  return <Auth.Provider value={{ user, ready, signIn, signOut }}>{children}</Auth.Provider>
}
