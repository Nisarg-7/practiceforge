import axios from "axios";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000/api/v1";
const REFRESH_KEY = "pf_refresh_token";

// Security: the access token lives only in memory (gone on reload, never in storage).
let accessToken = null;
let refreshPromise = null;
let onSessionExpired = () => {};

export function setAccessToken(token) {
  accessToken = token;
}

export function getRefreshToken() {
  try {
    return localStorage.getItem(REFRESH_KEY);
  } catch {
    return null;
  }
}

export function setRefreshToken(token) {
  try {
    if (token) localStorage.setItem(REFRESH_KEY, token);
    else localStorage.removeItem(REFRESH_KEY);
  } catch {
    // Storage can be blocked (private mode); the user simply logs in again next time.
  }
}

export function clearSession() {
  accessToken = null;
  setRefreshToken(null);
}

export function setSessionExpiredHandler(handler) {
  onSessionExpired = handler;
}

// Plain client for /auth calls: no interceptors, so a failed login can never trigger a refresh loop.
export const rawApi = axios.create({ baseURL: API_URL, timeout: 15000 });

// Main client: adds the token and retries once after a 401.
export const api = axios.create({ baseURL: API_URL, timeout: 15000 });

api.interceptors.request.use((config) => {
  if (accessToken) config.headers.Authorization = `Bearer ${accessToken}`;
  return config;
});

/**
 * Exchange the refresh token for a new pair. Single-flight: concurrent callers share
 * ONE request, because the server rotates tokens and treats reuse as theft.
 */
export function refreshSession() {
  if (refreshPromise) return refreshPromise;
  const token = getRefreshToken();
  if (!token) return Promise.reject(new Error("No refresh token"));

  refreshPromise = rawApi
    .post("/auth/refresh", { refresh_token: token })
    .then(({ data }) => {
      setAccessToken(data.access_token);
      setRefreshToken(data.refresh_token);
      return data;
    })
    .catch((error) => {
      clearSession();
      throw error;
    })
    .finally(() => {
      refreshPromise = null;
    });
  return refreshPromise;
}

api.interceptors.response.use(
  (response) => response,
  async (error) => {
    const original = error.config;
    if (error.response?.status === 401 && original && !original._retried) {
      original._retried = true; // retry only once, so there can be no infinite loop
      try {
        await refreshSession();
        original.headers.Authorization = `Bearer ${accessToken}`;
        return api(original);
      } catch {
        onSessionExpired();
      }
    }
    return Promise.reject(error);
  },
);

/** Turn any API/network error into a short message that is safe to show. */
export function getErrorMessage(error) {
  const data = error?.response?.data;
  if (data?.error?.message) return data.error.message;
  if (Array.isArray(data?.detail)) return data.detail.map((d) => d.msg).join("; ");
  if (error?.code === "ERR_NETWORK") return "Cannot reach the server. Is the API running?";
  return "Something went wrong. Please try again.";
}