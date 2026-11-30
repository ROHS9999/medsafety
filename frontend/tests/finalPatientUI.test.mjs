import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server.js';
import { createServer } from 'vite';

const server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' });
after(() => server.close());
const { ChatThread, suggestions } = await server.ssrLoadModule('/src/Chat.jsx');
const { ChatConsentView } = await server.ssrLoadModule('/src/ChatPrivacy.jsx');
const { SummaryView, EmergencyView, TimelineView } = await server.ssrLoadModule('/src/PatientPages.jsx');
const { MedicineCard, medicineState } = await server.ssrLoadModule('/src/Medicines.jsx');
const { DoseRow, VaccineCard, NotificationsCard, TimesForm } = await server.ssrLoadModule('/src/TodayParts.jsx');
const { LoadState, Disclosure, dayText } = await server.ssrLoadModule('/src/PatientShared.jsx');
const { default: Modal } = await server.ssrLoadModule('/src/PatientModal.jsx');
const { default: PlanContent } = await server.ssrLoadModule('/src/PlanContent.jsx');
const render = (component, props) => renderToStaticMarkup(React.createElement(StaticRouter, { location: '/chat' }, React.createElement(component, props)));
const reply = { answer: 'Saved answer', notice: 'Saved-record mode: nothing was sent to Groq.', facts: [
  { id: 'F1', text: 'Synthetic A — 1 tablet BD.', source_path: '/medicines', source_label: 'Medicine record', important: true },
] };

test('chat shows grounded facts and source links without duplicating raw answer', () => {
  const html = render(ChatThread, { messages: [{ role: 'user', text: 'My medicines?' }, { role: 'assistant', reply }] });
  assert.match(html, /role="log"/);assert.match(html, /aria-live="polite"/);
  assert.match(html, /Synthetic A/);assert.match(html, /href="\/medicines"/);assert.doesNotMatch(html, /Saved answer/);
});

test('chat escapes both question and record text and ignores unsafe source paths', () => {
  const malicious = { ...reply, facts: [{ id: 'F1', text: '<script>bad()</script>', source_path: 'javascript:bad()', source_label: 'unsafe' }] };
  const html = render(ChatThread, { messages: [{ role: 'user', text: '<img onerror=bad()>' }, { role: 'assistant', reply: malicious }] });
  assert.match(html, /&lt;script&gt;/);assert.match(html, /&lt;img/);assert.doesNotMatch(html, /href="javascript|<script>/);
});

test('chat renders boundary and fallback answers with no facts', () => {
  const html = render(ChatThread, { messages: [{ role: 'assistant', reply: { answer: 'I cannot prescribe.', facts: [], notice: 'No external request.' } }] });
  assert.match(html, /I cannot prescribe/);assert.match(html, /No external request/);
});

test('suggested questions cover saved records and avoid treatment instructions', () => {
  assert.ok(suggestions.some(question => /allergies/.test(question)));
  assert.ok(suggestions.some(question => /kidney/.test(question)));
  assert.ok(suggestions.every(question => !/should I stop|safe dose/i.test(question)));
});

const consent = { text: 'Full synthetic consent explanation.', accepted: false, existing_ai_permission: false, configured: false };
test('Groq consent explains external medical processing and keeps approval explicit', () => {
  const html = render(ChatConsentView, { data: consent, checked: false });
  assert.match(html, /relevant medical facts go to Groq/);assert.match(html, /Earlier|earlier messages/);
  assert.match(html, /https:\/\/console.groq.com\/docs\/your-data/);
  assert.match(html, /Existing AI permission is off/);assert.match(html, /disabled=""/);
});

test('accepted Groq consent has a clear withdrawal control and readable date', () => {
  const html = render(ChatConsentView, { data: { ...consent, accepted: true, configured: true, existing_ai_permission: true, accepted_at: '2026-11-22T12:00:00' } });
  assert.match(html, /Withdraw Groq consent/);assert.match(html, /22 November 2026/);assert.doesNotMatch(html, />2026-11-22T/);
});

test('essential medicine fields and unknown identity remain outside optional details', () => {
  const html = render(MedicineCard, { medicine: { id: 1, name: 'Synthetic A', confirmed: true, status: 'active', dose: '1 tablet', frequency: 'BD' }, reload() {}, notify() {} });
  const essential = html.split('<details')[0];
  assert.match(essential, /1 tablet/);assert.match(essential, /BD/);assert.match(essential, /Ingredient unknown/);assert.match(essential, /Edit medicine/);
});

test('draft ingredient is never presented as medically verified', () => {
  const html = render(MedicineCard, { medicine: { id: 1, name: 'Synthetic A', confirmed: true, salt_name: 'DrugX', ingredient_status: 'suggested', ingredient_label: 'Unverified brand-list suggestion' }, reload() {}, notify() {} });
  assert.match(html, /Unverified brand-list suggestion/);assert.doesNotMatch(html, /medically verified|dose is safe/i);
});

test('future medicines get a separate not-started presentation', () => {
  assert.equal(medicineState({ confirmed: true, status: 'active', start_date: '2099-01-01' }), 'not_started');
});

test('health summary preserves missing records and optional historical details', () => {
  const html = render(SummaryView, { report: { generated_on: '2026-11-22', sections: [{ title: 'Medicines now', lines: ['None.'] }, { title: 'Past medicines', lines: ['Synthetic old'] }] } });
  assert.match(html, /None recorded/);assert.match(html, /<details/);assert.match(html, /Synthetic old/);
});

test('emergency card preserves false, zero, missing data and visible allergies', () => {
  const html = render(EmergencyView, { card: { name: 'Synthetic Person', made_on: '2026-11-22', age: 0, pregnant: false, allergies: ['Synthetic allergy'], conditions: [], medicines: [], doctors: [], contacts: [], missing: ['Blood group'], disclaimer: 'Support only.' } });
  assert.match(html, />0</);assert.match(html, /No \(as recorded\)/);assert.match(html, /Synthetic allergy/);assert.match(html, /Missing information/);
});

test('timeline exposes chronology and keeps record details expandable', () => {
  const html = render(TimelineView, { items: [{ title: 'Synthetic result', date: '2026-11-22', detail: 'Synthetic history note' }] });
  assert.match(html, /<time/);assert.match(html, /22 Nov 2026/);assert.match(html, /<details/);assert.match(html, /Synthetic history note/);
});

test('dose row preserves Mark as Taken and Undo controls', () => {
  const dose = { name: 'Synthetic A', label: '08:00', dose: '1 tablet', status: 'pending', medicine_state: 'active' };
  assert.match(render(DoseRow, { dose }), /Mark as taken/);
  assert.match(render(DoseRow, { dose: { ...dose, status: 'taken', taken_at: '2026-11-22T08:00:00' } }), /Undo/);
});

test('time selection preserves the recorded administration count and user-choice label', () => {
  const html = render(TimesForm, { item: { medicine_id: 1, frequency: 'BD', times_per_day_needed: 2 } });
  assert.equal((html.match(/type="time"/g) || []).length, 2);assert.match(html, /Choose reminder times — these are your selections, not your doctor&#x27;s instructions/);
});

test('adult vaccine limitations stay visible while source notes are expandable', () => {
  const html = render(VaccineCard, { state: { data: { due: [], overdue: [], upcoming: [], unavailable: ['Adult schedule unavailable.'], notes: ['Unverified source.'], recorded_count: 0, custom_records: [], schedule_available: false, disclaimer: 'Support only.' } } });
  assert.match(html.split('<details')[0], /Adult schedule unavailable/);assert.match(html, /Source schedule needs clinical verification/);
});

test('notification controls preserve opt-in and explain that the Today page must stay open', () => {
  const html = render(NotificationsCard, { state: 'off' });
  assert.match(html, /Turn on notifications/);assert.match(html, /Keep this Today page open/);
});

test('dashboard schedule keeps missing ingredients visible and course dates optional', () => {
  const html = render(PlanContent, { data: { date: '2026-11-22', items: [{ medicine_id: 1, name: 'Synthetic A', dose: '1 tablet', frequency: 'BD', slots: [], schedule_status: 'needs_confirmation', schedule_issues: ['Timing missing.'] }], disclaimer: 'Support only.' } });
  assert.match(html, /Active ingredient not recorded/);assert.match(html, /Timing missing/);assert.match(html, /Course details/);
});

test('loading, retry and optional detail controls are labelled', () => {
  assert.match(render(LoadState, { state: { loading: true } }), /role="status"/);
  assert.match(render(LoadState, { state: { error: 'Synthetic offline' } }), /Try again/);
  assert.match(render(Disclosure, { title: 'Clinical details', children: 'Source text' }), /<summary>Clinical details<\/summary>/);
});

test('modal has an accessible heading, modal role and close button', () => {
  const html = render(Modal, { title: 'Synthetic form', close() {}, children: 'Form fields' });
  assert.match(html, /role="dialog"/);assert.match(html, /aria-modal="true"/);assert.match(html, /aria-labelledby=/);assert.match(html, /aria-label="Close dialog"/);
});

test('dates are rendered without inventing missing values', () => {
  assert.equal(dayText(null), 'Not recorded');assert.equal(dayText('2026-11-22'), '22 Nov 2026');
});
