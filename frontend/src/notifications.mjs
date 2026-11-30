// Part 5: optional browser notifications for medicine doses.
//
// Honest limits (also shown to the person, see EXPLANATION):
//  - A notification can only be shown while MedSafety is OPEN in a browser tab or window. There is no service worker,
//    no push server and no background delivery, so nothing arrives when the browser or the app is closed.
//  - Permission is asked ONLY when the person presses the button (enableNotifications). Never on page load.
//  - Only doses with a real clock time (saved in the prescription or chosen by the person) can notify. We never guess a time.
//  - Each dose notifies once: the keys are remembered in localStorage, and the notification carries a tag.
//
// Everything that touches the browser takes `env` (window-like) and `storage`, so it can be tested without a browser.

export const KEYS = { enabled: 'medsafety_dose_notifications', sent: 'medsafety_dose_notified' };
export const GRACE_MINUTES = 120;      // keep in step with doses.GRACE_MINUTES on the server

export const EXPLANATION = 'Notifications only appear while MedSafety is open in your browser, and only if your browser allows them. ' +
  'They may not appear if the browser or app is closed, your phone is locked, or the tab is asleep. ' +
  'Do not rely on them alone. The list on this page is the full schedule.';

const CLOCK = /^([01]\d|2[0-3]):([0-5]\d)$/;

export const minutesOf = clock => { const m = CLOCK.exec(clock || ''); return m ? Number(m[1]) * 60 + Number(m[2]) : null };

export function localDay(now = new Date()) {
  return [now.getFullYear(), String(now.getMonth() + 1).padStart(2, '0'), String(now.getDate()).padStart(2, '0')].join('-');
}
export function localClock(now = new Date()) {
  return String(now.getHours()).padStart(2, '0') + ':' + String(now.getMinutes()).padStart(2, '0');
}

/** 'unsupported' | 'default' (not asked yet) | 'granted' | 'denied' */
export function permissionState(env = globalThis) {
  const N = env && env.Notification;
  if (!N || typeof N.requestPermission !== 'function') return 'unsupported';
  return N.permission || 'default';
}

function read(storage, key, fallback) {
  try { const raw = storage.getItem(key); return raw == null ? fallback : JSON.parse(raw) } catch { return fallback }
}
function write(storage, key, value) {
  try { storage.setItem(key, JSON.stringify(value)); return true } catch { return false }
}

export const isEnabled = storage => read(storage, KEYS.enabled, false) === true;

/** What the person sees: off / on / blocked / unsupported / needs-permission. */
export function status(env, storage) {
  const permission = permissionState(env);
  if (permission === 'unsupported') return 'unsupported';
  if (permission === 'denied') return 'blocked';
  if (permission === 'granted') return isEnabled(storage) ? 'on' : 'off';
  return 'off';                                      // 'default': nothing asked yet
}

/**
 * Called ONLY from a button press. Returns the new status: 'on' | 'blocked' | 'unsupported' | 'off' (the person dismissed the prompt).
 * Permission 'denied' never throws and never turns anything on.
 */
export async function enableNotifications(env, storage) {
  const permission = permissionState(env);
  if (permission === 'unsupported') return 'unsupported';
  if (permission === 'denied') { write(storage, KEYS.enabled, false); return 'blocked' }
  let result = permission;
  if (permission !== 'granted') {
    try { result = await env.Notification.requestPermission() } catch { result = 'default' }
  }
  if (result === 'denied') { write(storage, KEYS.enabled, false); return 'blocked' }
  if (result !== 'granted') { write(storage, KEYS.enabled, false); return 'off' }
  return write(storage, KEYS.enabled, true) ? 'on' : 'off';      // if the choice cannot be remembered, it is not on
}

/** Turning off only stops MedSafety's own notifications. A browser permission can only be changed in the browser settings. */
export function disableNotifications(storage) { write(storage, KEYS.enabled, false) }

// ---------------------------------------------------------------- no duplicates

/** Remembered keys, minus anything older than yesterday (keys look like '12|2026-11-22|08:00'). */
export function loadSent(storage, today) {
  const keep = read(storage, KEYS.sent, []).filter(k => typeof k === 'string' && (k.split('|')[1] || '') >= shiftDay(today, -1));
  return new Set(keep);
}
export function saveSent(storage, set) { write(storage, KEYS.sent, [...set]) }

export function shiftDay(day, delta) {
  const [y, m, d] = day.split('-').map(Number);
  return localDay(new Date(y, m - 1, d + delta));
}

/**
 * Which doses should notify right now. A dose qualifies when ALL are true:
 * it is for today, still pending (not taken), has a clock time, that time has come, the grace period has not passed,
 * and it has not been notified before.
 */
export function dueNow({ doses, today, nowMinutes, sent }) {
  return (doses || []).filter(d => {
    if (d.scheduled_date !== today || d.status !== 'pending' || !d.time || sent.has(d.key)) return false;
    const at = minutesOf(d.time);
    return at !== null && nowMinutes >= at && nowMinutes <= at + GRACE_MINUTES;
  });
}

export function messageFor(dose) {
  return {
    title: 'MedSafety · medicine reminder',
    body: `${dose.name}${dose.dose ? ' · ' + dose.dose : ''} · scheduled ${dose.time}. Open MedSafety to mark it as taken.`,
  };
}

/** Shows what is due and remembers it. Returns the doses that were shown. Does nothing unless the person turned it on AND the browser allows it. */
export function notifyDue({ env, storage, doses, now = new Date() }) {
  if (status(env, storage) !== 'on') return [];
  const today = localDay(now), sent = loadSent(storage, today);
  const due = dueNow({ doses, today, nowMinutes: now.getHours() * 60 + now.getMinutes(), sent });
  const shown = [];
  for (const dose of due) {
    const { title, body } = messageFor(dose);
    try { new env.Notification(title, { body, tag: dose.key }); shown.push(dose); sent.add(dose.key) } catch { /* the browser refused: do not keep trying */ sent.add(dose.key) }
  }
  if (due.length) saveSent(storage, sent);
  return shown;
}

export function sendTest(env) {
  try { new env.Notification('MedSafety · test', { body: 'Notifications are working while MedSafety is open.', tag: 'medsafety-test' }); return true } catch { return false }
}
