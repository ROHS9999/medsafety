import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import { api } from '../api/endpoints';
import { clearToken, getToken, setToken, setUnauthorizedHandler } from '../api/client';

const AuthCtx = createContext(null);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }) {
  const [token, setTokenState] = useState(getToken());
  const [user, setUser] = useState(null);
  const [expired, setExpired] = useState(false);

  const logout = useCallback(() => {
    clearToken();
    setTokenState(null);
    setUser(null);
  }, []);

  // Any 401 on a protected call sends the person back to the login screen.
  useEffect(() => {
    setUnauthorizedHandler(() => {
      setExpired(true);
      logout();
    });
  }, [logout]);

  // Check that a stored token still works and learn who is logged in.
  useEffect(() => {
    if (!token) return;
    let stop = false;
    api.me().then((u) => !stop && setUser(u)).catch(() => {});
    return () => { stop = true; };
  }, [token]);

  const login = useCallback(async (email, password) => {
    const data = await api.login(email, password);
    setToken(data.access_token);
    setExpired(false);
    setTokenState(data.access_token);
  }, []);

  const signup = useCallback(async (email, password) => {
    await api.signup(email, password);
    await login(email, password);
  }, [login]);

  const value = useMemo(
    () => ({ token, user, expired, login, signup, logout }),
    [token, user, expired, login, signup, logout],
  );
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}
