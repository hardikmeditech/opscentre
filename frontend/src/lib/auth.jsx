import React, { createContext, useContext, useEffect, useState, useCallback } from "react";
import api, { formatApiError } from "@/lib/api";
import { devWarn } from "@/lib/logger";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [modulesAccess, setModulesAccess] = useState([]);
  const [loading, setLoading] = useState(true);

  // `api` is a stable module import; setters are stable per React contract, so
  // this callback has no reactive dependencies.
  const fetchMe = useCallback(async () => {
    try {
      const { data } = await api.get("/auth/me");
      setUser(data.user);
      setModulesAccess(data.modules_access || []);
    } catch (err) {
      devWarn("Auth me failed", err?.response?.status);
      setUser(null);
      setModulesAccess([]);
      localStorage.removeItem("hm_access_token");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchMe();
  }, [fetchMe]);

  const login = async (email, password) => {
    try {
      const { data } = await api.post("/auth/login", { email, password });
      if (data.access_token) localStorage.setItem("hm_access_token", data.access_token);
      setUser(data.user);
      // fetch modules access
      const me = await api.get("/auth/me");
      setModulesAccess(me.data.modules_access || []);
      return { ok: true };
    } catch (e) {
      return { ok: false, error: formatApiError(e.response?.data?.detail) || e.message };
    }
  };

  const logout = async () => {
    try { await api.post("/auth/logout"); } catch (err) { devWarn("Logout call failed", err); }
    localStorage.removeItem("hm_access_token");
    setUser(null);
    setModulesAccess([]);
  };

  return (
    <AuthContext.Provider value={{ user, modulesAccess, loading, login, logout, refresh: fetchMe }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
