import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server.js';
import { createServer } from 'vite';

const server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' });
after(() => server.close());
const { ExposureReport, default: DailyExposure } = await server.ssrLoadModule('/src/DailyExposure.jsx');
const threshold = { message: 'Threshold assessment unavailable — no validated, applicable clinical reference.' };
const contribution = { medicine_id: 1, prescription_id: 2, medicine_name: 'Synthetic A', ingredient_as_recorded: 'drugx',
  ingredient_label: 'Entered or confirmed by you', ingredient_source: 'patient', scheduled_daily_mg: '500',
  recorded_strength: '250 mg/tablet', recorded_dose: '1 tablet', recorded_frequency: 'BD',
  strength_amount: '250', strength_unit: 'mg', strength_per_quantity: '1', strength_per_unit: 'tablet',
  dose_quantity: '1', dose_unit: 'tablet', administrations_per_day: 2, quantity_pattern: [], limitations: [], missing_information: [] };
function report(status = 'complete') {
  return { assessment_date: '2026-11-22', label: 'Scheduled daily ingredient exposure based on recorded medicine details.',
    status, threshold, limitations: [], unassessed_medicines: [],
    ingredients: [{ ingredient: 'drugx', status, duplicate_ingredient: true,
      total_mg_per_day: status === 'complete' ? '1000' : null, subtotal_mg_per_day: '500', threshold,
      medicines: [{ ...contribution }], limitations: [] }] };
}
const render = r => renderToStaticMarkup(React.createElement(StaticRouter, { location: '/safety' }, React.createElement(ExposureReport, { report: r })));

test('complete scheduled total is labelled without declaring safety or overdose', () => {
  const html = render(report());
  assert.match(html, /Complete calculation/);
  assert.match(html, /Calculated combined total/);
  assert.match(html, /1000 mg\/day/);
  assert.match(html, /Duplicate ingredients alone do not mean overdose/);
  assert.doesNotMatch(html, />Safe<|Overdose detected|actual consumed/i);
});

test('partial amount displays subtotal even if an erroneous total is present', () => {
  const r = report('partial');
  r.ingredients[0].total_mg_per_day = '999999';
  r.ingredients[0].medicines[0].missing_information = ['Dose quantity is missing.'];
  const html = render(r);
  assert.match(html, /Calculated subtotal \(incomplete\)/);
  assert.match(html, /500 mg\/day/);
  assert.match(html, /Do not treat this subtotal as the full daily amount/);
  assert.match(html, /Dose quantity is missing/);
  assert.doesNotMatch(html, /999999/);
});

test('cannot calculate does not display a zero exposure', () => {
  const r = report('cannot_calculate');
  r.ingredients[0].subtotal_mg_per_day = null;
  r.ingredients[0].medicines[0].scheduled_daily_mg = null;
  const html = render(r);
  assert.match(html, /Cannot calculate/);
  assert.match(html, /Not calculated/);
  assert.doesNotMatch(html, />0 mg\/day/);
});

test('unassessed medicines remain visible alongside otherwise complete ingredient amounts', () => {
  const r = report('partial');
  r.unassessed_medicines = [{ medicine_id: 9, medicine_name: 'Synthetic Unknown', reason: 'Active ingredient is missing.' }];
  const html = render(r);
  assert.match(html, /Synthetic Unknown/);
  assert.match(html, /may add to any ingredient below/);
  assert.match(html, /Coverage is incomplete/);
});

test('unverified provenance and missing clinical references remain explicit', () => {
  const r = report('cannot_calculate');
  r.ingredients[0].medicines[0].ingredient_label = 'Suggested from an unverified brand list. Please check it against the pack';
  r.ingredients[0].medicines[0].ingredient_source = 'brand_draft';
  const html = render(r);
  assert.match(html, /unverified brand list/);
  assert.match(html, /brand_draft/);
  assert.match(html, /Threshold assessment unavailable/);
  assert.doesNotMatch(html, /href="http/);
});

test('dash quantities are shown as absolute units', () => {
  const r = report();
  r.ingredients[0].medicines[0].quantity_pattern = ['2', '0', '2'];
  assert.match(render(r), /absolute quantities, not dose multipliers/);
});

test('patient-entered text is escaped', () => {
  const r = report();
  r.ingredients[0].medicines[0].medicine_name = '<script>synthetic()</script>';
  const html = render(r);
  assert.match(html, /&lt;script&gt;/);
  assert.doesNotMatch(html, /<script>/);
});

test('no active ingredients and initial loading state are explained', () => {
  const r = report('cannot_calculate');
  r.ingredients = [];
  assert.match(render(r), /No ingredient exposure could be calculated/);
  const html = renderToStaticMarkup(React.createElement(DailyExposure));
  assert.match(html, /role="status"/);
  assert.match(html, /Calculating recorded daily exposure/);
});
