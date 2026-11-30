// One place for every network call: base URL, bearer token, error text, 401 handling.
const BASE = (import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000').replace(/\/$/, '')
const KEY = 'ms-token'
export const getToken = () => sessionStorage.getItem(KEY)
export const setToken = (t) => (t ? sessionStorage.setItem(KEY, t) : sessionStorage.removeItem(KEY))
const emit = (name, detail) => window.dispatchEvent(new CustomEvent(name, { detail }))

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status }
}
function detailText(d, status) {
  if (typeof d === 'string') return d
  if (Array.isArray(d)) return d.map((e) => `${(e.loc || []).filter((x) => x !== 'body').join(' ')}: ${e.msg}`).join('; ')
  const fallback = { 401: 'Please log in again.', 404: 'Not found.', 413: 'File is too large (max 10 MB).', 429: 'Too many tries. Please wait.' }
  return fallback[status] || 'Something went wrong.'
}
export async function api(path, { method = 'GET', json, form, query, blob = false, auth = true } = {}) {
  const url = new URL(BASE + path)
  if (query) Object.entries(query).forEach(([k, v]) => v !== '' && v != null && url.searchParams.set(k, v))
  const headers = {}
  let body
  if (auth && getToken()) headers.Authorization = `Bearer ${getToken()}`
  if (json !== undefined) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(json) }
  if (form) body = form // URLSearchParams or FormData; the browser sets the type
  let res
  try { res = await fetch(url, { method, headers, body }) }
  catch { emit('ms-net', 'down'); throw new ApiError(0, 'Cannot reach the server') }
  emit('ms-net', 'up')
  if (res.status === 204) return null
  if (!res.ok) {
    let d; try { d = (await res.json()).detail } catch { d = null }
    if (res.status === 401 && auth) { setToken(null); emit('ms-401') }
    throw new ApiError(res.status, detailText(d, res.status))
  }
  return blob ? res.blob() : res.json()
}
