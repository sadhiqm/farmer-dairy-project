import React, { createContext, useCallback, useContext, useState, useEffect, useRef } from 'react';
import { api, UNAUTHORIZED_EVENT } from '../services/api';
import { PASSWORD_WARNING_KEY } from '../lib/accountRules';

const AuthContext = createContext(null);

// Page reload used when another tab signs in as a different user (an object so tests can spy on it).
export const tabSync = { reload: () => window.location.reload() };

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => {
    try {
      const saved = localStorage.getItem('dairysathi_user');
      return saved ? JSON.parse(saved) : null;
    } catch (e) {
      return null;
    }
  });

  const [language, setLanguageState] = useState(() => {
    return localStorage.getItem('dairysathi_lang') || 'en';
  });

  const [loading, setLoading] = useState(true);

  // Clears local UI state only (also used when the server already rejected the session).
  const clearSession = useCallback(() => {
    localStorage.removeItem('dairysathi_user');
    setUser(null);
  }, []);

  // Explicit logout also asks the server to expire the httpOnly session cookie.
  const logout = useCallback(async () => {
    try {
      await api.logout();
    } catch (e) { /* cookie may already be gone; still clear local state */ }
    clearSession();
  }, [clearSession]);

  // api.js dispatches this when the server rejects the session (expired / deactivated account).
  useEffect(() => {
    window.addEventListener(UNAUTHORIZED_EVENT, clearSession);
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, clearSession);
  }, [clearSession]);

  // All tabs share one session cookie. When another tab logs out, or logs in as someone else, follow it:
  // logged out -> this tab drops to the login page; different person -> reload so no page keeps showing
  // the previous user's data; same person (profile refreshed) -> just take the fresh profile.
  const userRef = useRef(user);
  useEffect(() => { userRef.current = user; }, [user]);
  useEffect(() => {
    const onStorage = (e) => {
      if (e.storageArea && e.storageArea !== window.localStorage) return;
      if (e.key === 'dairysathi_lang') {
        if (e.newValue) setLanguageState(e.newValue);
        return;
      }
      if (e.key !== 'dairysathi_user' && e.key !== null) return; // key null = localStorage.clear()
      let next = null;
      try {
        const raw = localStorage.getItem('dairysathi_user');
        next = raw ? JSON.parse(raw) : null;
      } catch (err) {
        next = null;
      }
      const current = userRef.current;
      if (!next) {
        setUser(null);
      } else if (current && (current.role !== next.role || current.id !== next.id)) {
        tabSync.reload();
      } else {
        setUser(next);
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, []);

  useEffect(() => {
    async function initAuth() {
      // The cached profile is only a hint that a session may exist; the cookie is the credential.
      if (localStorage.getItem('dairysathi_user')) {
        try {
          const profile = await api.getMe();
          setUser(profile);
          localStorage.setItem('dairysathi_user', JSON.stringify(profile));
          if (profile.language) {
            setLanguageState(profile.language);
            localStorage.setItem('dairysathi_lang', profile.language);
          }
        } catch (err) {
          // Only drop the session when the server rejected it; keep it on transient network errors.
          if (err.status === 401 || err.status === 403) {
            console.warn("Session expired or invalid, logging out:", err.message);
            clearSession();
          }
        }
      }
      setLoading(false);
    }
    initAuth();
  }, [clearSession]);

  const loginAdmin = async (credentials) => {
    const res = await api.loginAdmin(credentials);
    const profile = {
      role: 'admin',
      admin_role: res.admin_role || 'admin', // 'admin' manages staff; 'supervisor' does daily work
      id: res.user_id,
      name: res.name,
      cooperative: {
        id: res.cooperative_id,
        name: res.cooperative_name,
        code: res.cooperative_code
      }
    };
    setUser(profile);
    localStorage.setItem('dairysathi_user', JSON.stringify(profile));
    // Logged in with a default/weak password: keep reminding until it is changed (survives reloads).
    try {
      if (res.password_change_recommended) localStorage.setItem(PASSWORD_WARNING_KEY, '1');
      else localStorage.removeItem(PASSWORD_WARNING_KEY);
    } catch { /* storage unavailable: the reminder is only a convenience */ }
    return profile;
  };

  const loginFarmer = async (credentials) => {
    const res = await api.loginFarmer(credentials);
    const profile = {
      role: 'farmer',
      id: res.user_id,
      name: res.name,
      farmer_uid: res.farmer_uid,
      language: res.language || 'en',
      cooperative: {
        id: res.cooperative_id,
        name: res.cooperative_name,
        code: res.cooperative_code
      }
    };
    setUser(profile);
    localStorage.setItem('dairysathi_user', JSON.stringify(profile));
    if (res.language) {
      setLanguageState(res.language);
      localStorage.setItem('dairysathi_lang', res.language);
    }
    return profile;
  };

  const setLanguage = async (newLang) => {
    setLanguageState(newLang);
    localStorage.setItem('dairysathi_lang', newLang);
    if (user && user.role === 'farmer') {
      try {
        await api.setLanguage(newLang);
      } catch (e) {}
    }
  };

  return (
    <AuthContext.Provider value={{
      user,
      role: user?.role,
      isAuthenticated: !!user,
      loading,
      language,
      setLanguage,
      loginAdmin,
      loginFarmer,
      logout
    }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
