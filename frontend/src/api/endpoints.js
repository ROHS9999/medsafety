// One function per backend call, exactly as listed in Backend_API_Guide.docx.
import { request } from './client';

const resource = (base) => ({
  list: (params) => request(base, { params }),
  create: (json) => request(base, { method: 'POST', json }),
  update: (id, json) => request(`${base}/${id}`, { method: 'PUT', json }), // PUT replaces the whole object
  remove: (id) => request(`${base}/${id}`, { method: 'DELETE' }),
});

export const api = {
  // Account
  health: () => request('/health', { auth: false }),
  login: (email, password) =>
    request('/login', { method: 'POST', form: new URLSearchParams({ username: email, password }), auth: false }),
  signup: (email, password) => request('/signup', { method: 'POST', json: { email, password }, auth: false }),
  me: () => request('/me'),

  // Profile (GET gives 404 until it has been created)
  getProfile: () => request('/profile'),
  saveProfile: (json) => request('/profile', { method: 'PUT', json }),

  conditions: resource('/conditions'),
  allergies: resource('/allergies'),
  labs: { ...resource('/labs'), latest: () => request('/labs/latest') },
  doctors: resource('/doctors'),

  prescriptions: {
    list: (params) => request('/prescriptions', { params }),
    get: (id) => request(`/prescriptions/${id}`),
    create: (form) => request('/prescriptions', { method: 'POST', form }),
    remove: (id) => request(`/prescriptions/${id}`, { method: 'DELETE' }),
    confirm: (id) => request(`/prescriptions/${id}/confirm`, { method: 'POST', json: { nothing_is_missing: true } }),
    file: (id) => request(`/prescriptions/${id}/file`, {}, 'blob'),
    medicines: (id) => request(`/prescriptions/${id}/medicines`),
    addMedicine: (id, json) => request(`/prescriptions/${id}/medicines`, { method: 'POST', json }),
    reread: (id) => request(`/prescriptions/${id}/read`, { method: 'POST' }),
  },

  medicines: {
    current: () => request('/medicines/current'),
    update: (id, json, confirm = false) =>
      request(`/medicines/${id}`, { method: 'PUT', json, params: confirm ? { confirm: 'true' } : undefined }),
    remove: (id) => request(`/medicines/${id}`, { method: 'DELETE' }),
    confirm: (id) => request(`/medicines/${id}/confirm`, { method: 'POST' }),
    setSalt: (id, salt_name) => request(`/medicines/${id}/salt`, { method: 'PUT', json: { salt_name } }),
  },

  safety: {
    check: () => request('/safety/check'),
    explain: () => request('/safety/explain'), // can take up to a minute the first time
  },
};
