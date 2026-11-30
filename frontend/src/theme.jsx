import React, { createContext, useContext, useEffect, useState } from 'react';

export const THEME_KEY = 'medsafety_theme';
export function readTheme(storage) {
  try { return storage?.getItem(THEME_KEY) === 'dark' ? 'dark' : 'light' } catch { return 'light' }
}
const ThemeContext = createContext(null);
export function ThemeProvider({ children }) {
  const [theme, setTheme] = useState(() => { try { return readTheme(typeof window === 'undefined' ? null : window.localStorage) } catch { return 'light' } });
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    // data-theme is the sole theme selector. Retire legacy hardcoded green overrides.
    document.body.classList.remove('theme-dark');
    try { window.localStorage.setItem(THEME_KEY, theme) } catch { /* Theme switching still works without storage. */ }
  }, [theme]);
  useEffect(() => {
    const sync = event => { if (event.key === THEME_KEY) setTheme(event.newValue === 'dark' ? 'dark' : 'light') };
    window.addEventListener('storage', sync); return () => window.removeEventListener('storage', sync);
  }, []);
  return <ThemeContext.Provider value={{ theme, dark: theme === 'dark', toggleTheme: () => setTheme(value => value === 'dark' ? 'light' : 'dark') }}>{children}</ThemeContext.Provider>;
}
export function useTheme() {
  const value = useContext(ThemeContext);
  if (!value) throw new Error('ThemeProvider is required');
  return value;
}
export function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    if (!window.matchMedia) return;
    const query = window.matchMedia('(prefers-reduced-motion: reduce)');
    const change = () => setReduced(query.matches); change();
    query.addEventListener?.('change', change); return () => query.removeEventListener?.('change', change);
  }, []);
  return reduced;
}
