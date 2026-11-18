// Small fetch wrapper: base address, bearer token, JSON/form bodies and error text.
export const API_BASE = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '');
const TOKEN_KEY = 'medsafety_token';

// Token lives in sessionStorage only (cleared when the tab closes). Never logged.
export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (t) => sessionStorage.setItem(TOKEN_KEY, t);
export const clearToken = () => sessionStorage.removeItem(TOKEN_KEY);

let onUnauthorized = () => {};
export const setUnauthorizedHandler = (fn) => { onUnauthorized = fn; };

export class ApiError extends Error {
  constructor(status, message, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

const STATUS_TEXT = {
  0: 'Cannot reach the backend. Check that it is running and that this address is allowed (FRONTEND_ORIGINS).',
  401: 'You are not logged in, or your session has ended.',
  404: 'Not found.',
  413: 'The file is larger than 10 MB. Please choose a smaller file.',
};

// FastAPI errors: {"detail": "text"} or, for 422, {"detail": [{loc, msg}, ...]}
function detailToText(detail, status) {
  if (typeof detail === 'string' && detail) return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d) => {
        const field = Array.isArray(d.loc) ? d.loc.filter((p) => !['body', 'query', 'form'].includes(p)).join('.') : '';
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join('; ');
  }
  return STATUS_TEXT[status] || `Request failed (${status}).`;
}

export async function request(path, opts = {}, parse = 'json') {
  const { method = 'GET', json, form, params, auth = true } = opts;
  const url = new URL(API_BASE + path, window.location.origin);
  if (params) {
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, v);
    });
  }
  const headers = {};
  const init = { method, headers };
  const token = getToken();
  if (auth && token) headers.Authorization = `Bearer ${token}`;
  if (json !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(json);
  } else if (form) {
    init.body = form; // FormData / URLSearchParams: the browser sets Content-Type itself
  }

  let res;
  try {
    res = await fetch(url, init);
  } catch {
    throw new ApiError(0, STATUS_TEXT[0]);
  }
  if (!res.ok) {
    let data = null;
    try { data = await res.json(); } catch { /* no JSON body */ }
    if (res.status === 401 && auth) onUnauthorized();
    throw new ApiError(res.status, detailToText(data?.detail, res.status), data?.detail);
  }
  if (res.status === 204) return null;
  return parse === 'blob' ? res.blob() : res.json();
}
