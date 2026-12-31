import axios from "axios";

const BACKEND_URL = (process.env.REACT_APP_BACKEND_URL || "").replace(/\/+$/, "");
export const API = `${BACKEND_URL}/api`;

export function getApiErrorMessage(err, fallback = "Something went wrong") {
  if (err?.code === "ECONNABORTED") {
    return "The server is waking up or taking too long to respond. Please wait a moment and try again.";
  }
  if (!err?.response) {
    return "Cannot reach the server right now. It may be starting up or temporarily unavailable.";
  }
  const status = err.response.status;
  if (status === 502 || status === 503 || status === 504) {
    return "The server is currently starting up or unavailable (HTTP " + status + "). Please try again shortly.";
  }
  return err?.response?.data?.detail || fallback;
}

const api = axios.create({ baseURL: API, timeout: 25000 });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("yfa_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (err) => {
    if (err?.response?.status === 401) {
      localStorage.removeItem("yfa_token");
      const p = window.location.pathname;
      if (
        !p.startsWith("/login") &&
        !p.startsWith("/signup") &&
        !p.startsWith("/track") &&
        !p.startsWith("/share") &&
        p !== "/"
      ) {
        window.location.href = "/login";
      }
    }
    return Promise.reject(err);
  }
);

export default api;
