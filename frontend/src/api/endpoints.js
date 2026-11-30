import { api } from './client.js'
const crud = (p) => ({
  list: (query) => api(p, { query }), create: (json) => api(p, { method: 'POST', json }),
  update: (id, json) => api(`${p}/${id}`, { method: 'PUT', json }), remove: (id) => api(`${p}/${id}`, { method: 'DELETE' }),
})
export const health = () => api('/health', { auth: false })
export const signup = (email, password) => api('/signup', { method: 'POST', json: { email, password }, auth: false })
export const login = (email, password) => api('/login', { method: 'POST', form: new URLSearchParams({ username: email, password }), auth: false })
export const me = () => api('/me')
export const profile = { get: () => api('/profile'), put: (json) => api('/profile', { method: 'PUT', json }) }
export const conditions = crud('/conditions')
export const allergies = crud('/allergies')
export const labs = { ...crud('/labs'), latest: () => api('/labs/latest') }
export const doctors = crud('/doctors')
export const prescriptions = {
  list: (query) => api('/prescriptions', { query }), get: (id) => api(`/prescriptions/${id}`),
  create: (form) => api('/prescriptions', { method: 'POST', form }), remove: (id) => api(`/prescriptions/${id}`, { method: 'DELETE' }),
  file: (id) => api(`/prescriptions/${id}/file`, { blob: true }), read: (id) => api(`/prescriptions/${id}/read`, { method: 'POST' }),
  confirm: (id) => api(`/prescriptions/${id}/confirm`, { method: 'POST', json: { nothing_is_missing: true } }),
}
export const medicines = {
  ofPrescription: (id) => api(`/prescriptions/${id}/medicines`), add: (id, json) => api(`/prescriptions/${id}/medicines`, { method: 'POST', json }),
  update: (id, json, confirm) => api(`/medicines/${id}`, { method: 'PUT', json, query: confirm ? { confirm: 'true' } : undefined }),
  confirm: (id) => api(`/medicines/${id}/confirm`, { method: 'POST' }), salt: (id, salt_name) => api(`/medicines/${id}/salt`, { method: 'PUT', json: { salt_name } }),
  current: () => api('/medicines/current'), remove: (id) => api(`/medicines/${id}`, { method: 'DELETE' }),
}
export const brandLookup = (name) => api('/brands/lookup', { query: { name } })
export const readingUsage = () => api('/reading/usage')
export const safety = { explain: () => api('/safety/explain'), check: () => api('/safety/check'), alternatives: () => api('/safety/alternatives') }
export const questions = { list: () => api('/questions'), answer: (json) => api('/questions/answer', { method: 'POST', json }), history: () => api('/answers') }
export const timeline = (query) => api('/timeline', { query })
export const search = (q, limit) => api('/search', { query: { q, limit } })
export const summary = () => api('/summary')
export const contacts = { list: () => api('/emergency-contacts'), create: (json) => api('/emergency-contacts', { method: 'POST', json }), remove: (id) => api(`/emergency-contacts/${id}`, { method: 'DELETE' }) }
export const emergencyCard = () => api('/emergency-card')
export const reminders = { all: () => api('/reminders'), today: () => api('/reminders/today') }
export const vaccines = {
  schedule: () => api('/vaccines/schedule', { auth: false }), status: () => api('/vaccines'),
  give: (json) => api('/vaccinations', { method: 'POST', json }), given: () => api('/vaccinations'), remove: (id) => api(`/vaccinations/${id}`, { method: 'DELETE' }),
}
export const consent = {
  get: () => api('/consent'), accept: (version) => api('/consent', { method: 'POST', json: { accept: true, version } }), withdraw: () => api('/consent', { method: 'DELETE' }),
}
export const deleteMe = (password) => api('/me/delete', { method: 'POST', json: { password } })
