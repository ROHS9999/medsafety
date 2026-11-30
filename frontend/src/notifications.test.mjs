// Run:  node --test src/notifications.test.mjs   (from the frontend folder). No browser and no packages needed.
import test from 'node:test';
import assert from 'node:assert/strict';
import * as n from './notifications.mjs';

const memory = () => { const m = new Map(); return { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), _m: m } };

function fakeEnv({ permission = 'default', answer = 'granted', throwOnShow = false } = {}) {
  const shown = [];
  let asked = 0;
  class Notification {
    constructor(title, options) { if (throwOnShow) throw new Error('blocked'); shown.push({ title, ...options }) }
    static get permission() { return permission }
    static async requestPermission() { asked += 1; permission = answer; return answer }
  }
  return { Notification, shown, asked: () => asked };
}

const at = (h, m) => new Date(2026, 10, 22, h, m);                      // 22 Nov 2026, local time
const dose = (extra = {}) => ({ key: '7|2026-11-22|08:00', medicine_id: 7, name: 'Metformin', dose: '500 mg', scheduled_date: '2026-11-22', slot: '08:00', time: '08:00', status: 'pending', ...extra });

test('nothing is asked on load: reading the state never opens the permission prompt', () => {
  const env = fakeEnv(), storage = memory();
  assert.equal(n.status(env, storage), 'off');
  assert.equal(n.permissionState(env), 'default');
  assert.equal(env.asked(), 0);
});

test('permission is requested only by enableNotifications, and a grant turns it on', async () => {
  const env = fakeEnv({ answer: 'granted' }), storage = memory();
  assert.equal(await n.enableNotifications(env, storage), 'on');
  assert.equal(env.asked(), 1);
  assert.equal(n.status(env, storage), 'on');
});

test('PERMISSION DENIED at the prompt: stays off, reports blocked, never throws', async () => {
  const env = fakeEnv({ answer: 'denied' }), storage = memory();
  assert.equal(await n.enableNotifications(env, storage), 'blocked');
  assert.equal(n.isEnabled(storage), false);
  assert.equal(n.status(env, storage), 'blocked');
  assert.deepEqual(n.notifyDue({ env, storage, doses: [dose()], now: at(8, 5) }), []);
  assert.equal(env.shown.length, 0);
});

test('PERMISSION ALREADY DENIED in the browser: no prompt is shown and nothing is sent', async () => {
  const env = fakeEnv({ permission: 'denied' }), storage = memory();
  assert.equal(await n.enableNotifications(env, storage), 'blocked');
  assert.equal(env.asked(), 0);
  assert.deepEqual(n.notifyDue({ env, storage, doses: [dose()], now: at(8, 5) }), []);
});

test('dismissing the prompt leaves notifications off, not blocked', async () => {
  const env = fakeEnv({ answer: 'default' }), storage = memory();
  assert.equal(await n.enableNotifications(env, storage), 'off');
  assert.equal(n.status(env, storage), 'off');
});

test('a browser without notifications is reported as unsupported and does not crash', async () => {
  const storage = memory();
  assert.equal(n.status({}, storage), 'unsupported');
  assert.equal(await n.enableNotifications({}, storage), 'unsupported');
  assert.deepEqual(n.notifyDue({ env: {}, storage, doses: [dose()], now: at(8, 5) }), []);
});

test('turning off stops notifications even though the browser still allows them', async () => {
  const env = fakeEnv(), storage = memory();
  await n.enableNotifications(env, storage);
  n.disableNotifications(storage);
  assert.equal(n.status(env, storage), 'off');
  assert.deepEqual(n.notifyDue({ env, storage, doses: [dose()], now: at(8, 5) }), []);
});

test('a due dose notifies once, then never again (also after a page reload)', async () => {
  const env = fakeEnv(), storage = memory();
  await n.enableNotifications(env, storage);
  assert.equal(n.notifyDue({ env, storage, doses: [dose()], now: at(8, 1) }).length, 1);
  assert.equal(n.notifyDue({ env, storage, doses: [dose()], now: at(8, 2) }).length, 0);
  assert.equal(n.notifyDue({ env, storage, doses: [dose()], now: at(8, 30) }).length, 0);
  assert.equal(env.shown.length, 1);
  assert.equal(env.shown[0].tag, '7|2026-11-22|08:00');
  assert.match(env.shown[0].body, /Metformin · 500 mg · scheduled 08:00/);
});

test('timing: not before the time, not after the grace period, not once taken or missed', async () => {
  const env = fakeEnv(), storage = memory();
  await n.enableNotifications(env, storage);
  assert.equal(n.notifyDue({ env, storage, doses: [dose()], now: at(7, 59) }).length, 0);
  assert.equal(n.notifyDue({ env, storage, doses: [dose({ status: 'taken' })], now: at(8, 10) }).length, 0);
  assert.equal(n.notifyDue({ env, storage, doses: [dose({ status: 'missed' })], now: at(8, 10) }).length, 0);
  assert.equal(n.notifyDue({ env, storage, doses: [dose()], now: at(10, 1) }).length, 0);       // 2h grace is over
  assert.equal(n.notifyDue({ env, storage, doses: [dose()], now: at(10, 0) }).length, 1);
});

test('a dose with only a time of day, or for another day, never notifies (no guessed time)', async () => {
  const env = fakeEnv(), storage = memory();
  await n.enableNotifications(env, storage);
  const morning = dose({ key: '7|2026-11-22|morning', slot: 'morning', time: null });
  const yesterday = dose({ key: '7|2026-11-21|08:00', scheduled_date: '2026-11-21' });
  assert.equal(n.notifyDue({ env, storage, doses: [morning, yesterday], now: at(9, 0) }).length, 0);
});

test('two doses due together each notify once', async () => {
  const env = fakeEnv(), storage = memory();
  await n.enableNotifications(env, storage);
  const doses = [dose(), dose({ key: '9|2026-11-22|08:00', medicine_id: 9, name: 'Ecosprin 75', dose: '75 mg' })];
  assert.equal(n.notifyDue({ env, storage, doses, now: at(8, 3) }).length, 2);
  assert.equal(n.notifyDue({ env, storage, doses, now: at(8, 4) }).length, 0);
});

test('old remembered keys are dropped so storage does not grow', () => {
  const storage = memory();
  n.saveSent(storage, new Set(['7|2026-11-10|08:00', '7|2026-11-21|08:00', '7|2026-11-22|08:00']));
  assert.deepEqual([...n.loadSent(storage, '2026-11-22')].sort(), ['7|2026-11-21|08:00', '7|2026-11-22|08:00']);
});

test('broken storage (private mode) or a browser that refuses to show do not crash the page', async () => {
  const env = fakeEnv(), broken = { getItem() { throw new Error('no') }, setItem() { throw new Error('no') } };
  assert.equal(await n.enableNotifications(env, broken), 'off'); // cannot remember the choice, so it is not turned on
  assert.equal(n.status(env, broken), 'off');
  const refuse = fakeEnv({ throwOnShow: true }), storage = memory();
  await n.enableNotifications(refuse, storage);
  assert.deepEqual(n.notifyDue({ env: refuse, storage, doses: [dose()], now: at(8, 5) }), []);
});

test('the explanation never promises background delivery', () => {
  assert.match(n.EXPLANATION, /only appear while MedSafety is open/);
  assert.match(n.EXPLANATION, /may not appear if the browser or app is closed/);
  assert.doesNotMatch(n.EXPLANATION, /always|guarantee|reliabl/i);
});
