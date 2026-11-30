import assert from 'node:assert/strict';
import { after, test } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server.js';
import { createServer } from 'vite';
const server = await createServer({ server: { middlewareMode: true, hmr: false }, appType: 'custom', logLevel: 'error' });
after(() => server.close());
const { SmartMedicineCard, ProductEvidence, LookupConsentView } = await server.ssrLoadModule('/src/SmartMedicineReview.jsx');
const { OngoingScheduleReview, OngoingStatus } = await server.ssrLoadModule('/src/OngoingScheduleReview.jsx');
const { ConfirmCard, TimesForm } = await server.ssrLoadModule('/src/TodayParts.jsx');
const { ExposureReport } = await server.ssrLoadModule('/src/DailyExposure.jsx');
const render = (C, props) => renderToStaticMarkup(React.createElement(StaticRouter, { location: '/' }, React.createElement(C, props)));
const m = { id:1, name:'Synthetic A', salt_name:'Synthetic', strength:'250 mg/tablet', dose:'1 tablet', frequency:'BD', duration_days:5, confirmed:false, ingredient_label:'Authoritative RxNorm product record', written_text:'T. Synthetic A 1 BD', autofill: { review_fields:[], route:'oral', field_sources:{ dose:'prescription' } } };

test('compact review exposes every essential field and explicit confirmation', () => {
 const html=render(SmartMedicineCard,{m});
 for(const text of ['Synthetic A','Synthetic','250 mg/tablet','1 tablet','BD','5 days','Confirm medicine','Edit details','View original prescription'])assert.ok(html.includes(text));
 assert.match(html, /<details/);assert.match(html, /<summary>Original text, dates and field sources/);assert.doesNotMatch(html,/<form/);
});
test('uncertain review blocks confirm and names affected field',()=>{
 const html=render(SmartMedicineCard,{m:{...m,unclear:true,autofill:{review_fields:['strength']}}});
 assert.match(html,/disabled=""[^>]*>Confirm medicine/);assert.match(html,/Review uncertain fields/);assert.match(html,/Review strength/);
});
test('missing dose and duration do not become instructions',()=>{
 const html=render(SmartMedicineCard,{m:{...m,dose:null,frequency:null,duration_days:null,salt_name:null}});
 assert.match(html,/Needs verification/);assert.match(html,/Not written/);assert.match(html,/Needs review/);
});
test('original text is escaped and hidden in native keyboard disclosure',()=>{
 const html=render(SmartMedicineCard,{m:{...m,written_text:'<script>secret</script>'}});
 assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>|<details open/);
});
test('product evidence uses real source links and no unsafe protocol',()=>{
 const e={product_name:'Synthetic',verification:'authoritative_terminology',source_url:'https://rxnav.nlm.nih.gov/REST/rxcui/123/historystatus.json',record_id:'123',ingredients:[{name:'Synthetic',strength:'250 mg/tablet'}]};
 assert.match(render(ProductEvidence,{evidence:e}),/href="https:\/\/rxnav.nlm.nih.gov/);
 assert.doesNotMatch(render(ProductEvidence,{evidence:{...e,source_url:'javascript:bad()'}}),/href="javascript/);
});
test('lookup consent has clear accept and withdraw controls',()=>{
 const state={text:'Only product name is sent. No history or image.',accepted:false};
 assert.match(render(LookupConsentView,{state}),/Allow product-name lookup/);
 assert.match(render(LookupConsentView,{state:{...state,accepted:true}}),/Withdraw product lookup consent/);
});
test('ongoing scheduling requires explicit checkbox and warns review is not duration',()=>{
 const html=render(OngoingScheduleReview,{item:{medicine_id:1,name:'Synthetic A'}});
 assert.match(html,/type="checkbox"/);assert.match(html,/disabled=""/);assert.match(html,/clinician&#x27;s instructions/);assert.match(html,/not a prescribed treatment duration/);
});
test('ongoing end-date notice appears once with review date',()=>{
 const html=render(OngoingStatus,{items:[{medicine_id:1,name:'Synthetic A',acknowledgement_review_on:'2026-11-29'}]});
 assert.equal((html.match(/End date not recorded/g)||[]).length,1);assert.match(html,/2026-11-29/);assert.match(html,/pause/);
});
test('clock times are empty until patient selects and slot count matches BD',()=>{
 const html=render(TimesForm,{item:{frequency:'Twice daily (BD)',times_per_day_needed:2}});
 assert.equal((html.match(/type="time"/g)||[]).length,2);assert.equal((html.match(/value=""/g)||[]).length,2);
 assert.match(html,/Choose reminder times — these are your selections/);
});
test('schedules needing review preserve missing information and ongoing action',()=>{
 const html=render(ConfirmCard,{items:[{medicine_id:1,name:'Synthetic A',dose:'1 tablet',frequency:'OD',schedule_issues:['Duration or end date needs confirmation.'],can_acknowledge_ongoing:true,end_date_note:'End date not recorded — please confirm treatment duration with your prescriber.'}]});
 assert.match(html,/Confirm ongoing schedule/);assert.match(html,/End date not recorded/);assert.match(html,/Review medicine details/);
});
