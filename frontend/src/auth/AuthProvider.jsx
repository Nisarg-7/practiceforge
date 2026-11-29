import { useCallback, useEffect, useMemo, useState } from "react";

import {
  api,
  clearSession,
  getRefreshToken,
  rawApi,
  refreshSession,
  setAccessToken,
  setRefreshToken,
  setSessionExpiredHandler,
} from "../api/client";
import { AuthContext } from "./context";

export default function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  // We only need to "restore" a session if a refresh token exists.
  const [loading, setLoading] = useState(() => Boolean(getRefreshToken()));

  useEffect(() => {
    setSessionExpiredHandler(() => setUser(null));
    let cancelled = false;

    async function restoreSession() {
      if (!getRefreshToken()) return;
      try {
        await refreshSession();
        const { data } = await api.get("/users/me");
        if (!cancelled) setUser(data);
      } catch {
        clearSession();
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    restoreSession();

    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (email, password) => {
    const { data } = await rawApi.post("/auth/login", { email, password });
    setAccessToken(data.access_token);
    setRefreshToken(data.refresh_token);
    const me = await api.get("/users/me");
    setUser(me.data);
  }, []);

  const register = useCallback(
    async (email, password) => {
      await rawApi.post("/auth/register", { email, password });
      await login(email, password);
    },
    [login],
  );

  const logout = useCallback(async () => {
    const token = getRefreshToken();
    try {
      if (token) await rawApi.post("/auth/logout", { refresh_token: token });
    } catch {
      // Logout is idempotent on the server; the local session is cleared either way.
    }
    clearSession();
    setUser(null);
  }, []);

  const value = useMemo(
    () => ({ user, loading, login, register, logout }),
    [user, loading, login, register, logout],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}