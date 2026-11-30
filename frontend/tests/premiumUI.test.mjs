import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test, after } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server.js';
import { createServer } from 'vite';
const server=await createServer({server:{middlewareMode:true,hmr:false},appType:'custom',logLevel:'error'});
after(()=>server.close());
const {DashboardView}=await server.ssrLoadModule('/src/Dashboard.jsx');
const {ThemeProvider,readTheme}=await server.ssrLoadModule('/src/theme.jsx');
const {ThemeSwitchView}=await server.ssrLoadModule('/src/ThemeSwitch.jsx');
const {default:FloatingField}=await server.ssrLoadModule('/src/FloatingField.jsx');
const {HelixMark}=await server.ssrLoadModule('/src/HelixBrand.jsx');
const {PremiumShell,PRIMARY_NAV,RECORD_NAV,FLOATING_NAV}=await server.ssrLoadModule('/src/PremiumShell.jsx');
const model=await server.ssrLoadModule('/src/overviewModel.mjs');
const render=(C,props)=>renderToStaticMarkup(React.createElement(StaticRouter,{location:'/'},React.createElement(C,props)));
const now=new Date(2026,10,22,14,0);
const state=data=>({data,loading:false,error:''});
const report={checked:[],not_checked:[],allergy_warnings:[],illness_warnings:[],duplicates:[],interactions:[],unrated:[],separated:[],still_in_body:[],conditions_counted:[],conditions_ignored:[],notes:[],questions:[]};
function data(){return {refresh:()=>{},profile:state({full_name:'Synthetic Patient',age:30,sex:'other'}),safety:state({...report,not_checked:[{medicine_id:1,name:'Synthetic A',reason:'Ingredient not recorded.'}]}),usage:state({used_today:1,remaining:4,limit_per_day:5}),medicines:state([{id:1,name:'Synthetic A',confirmed:true,status:'active',salt_name:null,ingredient_status:'not_verified'}]),exposure:state({active_medicine_count:1,status:'cannot_calculate',ingredients:[],unassessed_medicines:[{medicine_id:1}]}),doses:state({days:[{taken:0,pending:1,missed:0,doses:[{key:'1',medicine_id:1,name:'Synthetic A',status:'pending',time:'20:00',label:'20:00',scheduled_date:'2026-11-22'}]}],plan_items:[]}),vaccines:state({due:[],overdue:[],upcoming:[],unavailable:[]}),reminders:state([])}}
const view=d=>render(DashboardView,{data:d||data(),onQuestion:()=>{},now});

test('dashboard uses the reference six-card order and real patient/date data',()=>{
 const html=view();let previous=-1;
 for(const heading of ['Today’s Medicines','Safety Check','Daily Exposure','Prescription Review','Upcoming Reminders','Ask Your Records']){
  const match=html.indexOf('>'+heading+'<',previous+1);assert.ok(match>previous,heading);previous=match;
 }
 assert.match(html,/Good afternoon, Synthetic Patient/);assert.match(html,/dateTime="2026-11-22"/);assert.doesNotMatch(html,/Kunal|Sat, Nov 22/);
});
test('incomplete data never becomes all-clear or a fake safe-dose percentage',()=>{
 const html=view();assert.match(html,/Incomplete assessment/);assert.match(html,/1 medicine is incompletely checked/);
 assert.match(html,/Clinical dose-limit assessment unavailable/);assert.doesNotMatch(html,/All clear|within a safe range|>Low<|32%/);
});
test('unknown medicines produce a real review count and existing route action',()=>{
 const html=view();assert.match(html,/1 medicine needs review/);assert.match(html,/href="\/medicines"[^>]*>Review now/);
 assert.match(html,/href="\/medicines\?action=add"/);assert.match(html,/href="\/prescriptions\?action=upload"/);
});
test('dose badges and next time come from tracking, not screenshot sample values',()=>{
 const html=view();assert.match(html,/Taken \(0\)/);assert.match(html,/Pending \(1\)/);assert.match(html,/Next recorded dose: 20:00/);
 const d=data();d.doses.data.days[0].missed=2;assert.match(view(d),/Missed \(2\)/);
});
test('serious warnings remain visible with their count and a Safety route',()=>{
 const d=data();d.safety.data={...report,checked:[{medicine_id:1,name:'Synthetic A',salts:['DrugX']}],interactions:[{medicine_a:'Synthetic A',medicine_b:'Synthetic B',severity:'Major',message:'Synthetic major warning'}]};
 const html=view(d);assert.match(html,/Review warnings/);assert.match(html,/1 serious warning reported/);assert.match(html,/href="\/safety"/);
});
test('missing follow-up health information preserves incomplete status',()=>{
 const d=data();d.safety.data={...report,checked:[{medicine_id:1,name:'Synthetic A',salts:['DrugX']}],questions:[{text:'Synthetic follow-up'}]};
 assert.match(view(d),/Incomplete assessment/);assert.match(view(d),/1 follow-up detail still need review/);
});
test('an empty account does not receive sample medicines, vaccines or a fabricated name',()=>{
 const d=data();d.profile=state(null);d.medicines=state([]);d.safety=state(report);d.exposure=state({active_medicine_count:0,status:'cannot_calculate',ingredients:[],unassessed_medicines:[]});d.doses=state({days:[{taken:0,pending:0,missed:0,doses:[]}],plan_items:[]});
 const html=view(d);assert.match(html,/0 medicines/);assert.match(html,/Not assessed/);assert.match(html,/No upcoming reminders/);assert.doesNotMatch(html,/Kunal|Vaccine \(Flu\)|Dec 10|All clear/);
});
test('API errors remain errors and do not appear as zero/healthy results',()=>{
 const d=data();d.safety={data:null,loading:false,error:'Synthetic API unavailable'};d.exposure={data:null,loading:false,error:'Exposure unavailable'};
 const html=view(d);assert.match(html,/role="alert"/);assert.match(html,/Synthetic API unavailable/);assert.doesNotMatch(html,/No warnings reported|>Calculated</);
});
test('calculation progress measures coverage of whole medicines, not a clinical safe range',()=>{
 const r={active_medicine_count:2,unassessed_medicines:[{medicine_id:2}],ingredients:[{medicines:[{medicine_id:1,status:'calculated'},{medicine_id:2,status:'calculated'}]},{medicines:[{medicine_id:1,status:'calculated'}]}]};
 assert.deepEqual(model.calculationCoverage(r),{calculated:1,total:2,percent:50});
 const d=data();d.exposure=state({...r,status:'partial'});const html=view(d);
 assert.match(html,/aria-label="Medicine calculation coverage, not dose safety"/);assert.match(html,/1\/2 medicines \(50%\)/);
});
test('one incomplete contribution makes the whole medicine coverage incomplete',()=>{
 assert.deepEqual(model.calculationCoverage({active_medicine_count:1,unassessed_medicines:[],ingredients:[{medicines:[{medicine_id:1,status:'calculated'}]},{medicines:[{medicine_id:1,status:'cannot_calculate'}]}]}),{calculated:0,total:1,percent:0});
 assert.equal(model.calculationCoverage({active_medicine_count:0,unassessed_medicines:[],ingredients:[{medicines:[{medicine_id:1,status:'calculated'}]}]}),null);
});
test('active selection excludes drafts, stopped and future medicines',()=>{
 const records=[{id:1,confirmed:true,status:'active'},{id:2,confirmed:false},{id:3,confirmed:true,status:'stopped'},{id:4,confirmed:true,status:'active',start_date:'2099-01-01'}];
 assert.deepEqual(model.activeMedicines(records,'2026-11-22').map(m=>m.id),[1]);
});
test('reminder preview only uses recorded rows and valid existing destinations',()=>{
 assert.deepEqual(model.reminderPreview(null,null,[]),[]);
 const r=model.reminderPreview(data().doses.data,{due:[{code:'synthetic',vaccine:'Synthetic vaccine',dose:'Recorded',due_on:'2026-12-10'}]},[]);
 assert.equal(r.length,2);assert.equal(r[1].to,'/vaccines');assert.match(r[1].detail,/2026-12-10/);
});
test('bright is the initial theme and saved dark is respected without requiring storage',()=>{
 assert.equal(readTheme(null),'light');assert.equal(readTheme({getItem:()=>null}),'light');assert.equal(readTheme({getItem:()=> 'dark'}),'dark');
 assert.equal(readTheme({getItem:()=>{throw Error('blocked')}}),'light');
});
test('theme switch is controlled, keyboard-focusable, and its goo filter IDs are unique',()=>{
 const html=renderToStaticMarkup(React.createElement(React.Fragment,{},React.createElement(ThemeSwitchView,{checked:false,onChange:()=>{}}),React.createElement(ThemeSwitchView,{checked:true,onChange:()=>{}})));
 assert.equal((html.match(/role="switch"/g)||[]).length,2);assert.equal((html.match(/checked=""/g)||[]).length,1);
 const ids=[...html.matchAll(/filter id="([^"]+)"/g)].map(m=>m[1]);assert.equal(new Set(ids).size,2);
 assert.match(html,/Switch between dark and bright themes/);
});
test('floating email preserves real email validation and character delays',()=>{
 const html=render(FloatingField,{label:'Email address',type:'email',autoComplete:'username',required:true,value:'synthetic@example.com',onChange:()=>{}});
 assert.match(html,/type="email"/);assert.match(html,/autoComplete="username"/);assert.match(html,/transition-delay:50ms/);assert.match(html,/has-value/);
 assert.match(html,/for="ms-field-/);assert.doesNotMatch(html,/type="value"/);
});
test('chat floating field retains textarea, multiline and length validation',()=>{
 const html=render(FloatingField,{label:'Your question',multiline:true,rows:2,maxLength:800,minLength:2,required:true,value:'Synthetic question',onChange:()=>{}});
 assert.match(html,/<textarea/);assert.match(html,/rows="2"/);assert.match(html,/maxLength="800"/);assert.match(html,/Synthetic question/);
});
test('helix has a reduced-motion static representation and a compact real LDRS representation',()=>{
 assert.doesNotMatch(render(HelixMark,{reduced:true,ready:true}),/<l-helix/);
 const html=render(HelixMark,{reduced:false,ready:true});assert.match(html,/<l-helix size="25" speed="2.5"/);assert.equal((html.match(/<ellipse/g)||[]).length,3);
});
test('horizontal and floating navigation keep all original record destinations reachable',()=>{
 const known=new Set(['/','/medicines','/prescriptions','/safety','/today','/vaccines','/profile','/conditions','/allergies','/labs','/doctors','/timeline','/summary','/emergency','/questions','/privacy','/search','/chat']);
 for(const [, ,to] of [...PRIMARY_NAV,...FLOATING_NAV])assert.ok(known.has(to.split('?')[0]),to);
 for(const [,to] of RECORD_NAV)assert.ok(known.has(to),to);
 assert.equal(FLOATING_NAV.length,7);assert.deepEqual(FLOATING_NAV.map(r=>r[1]),['Overview','Upload','Add Medicine','Safety Check','Reminders','Chat','Emergency']);
 const html=renderToStaticMarkup(React.createElement(StaticRouter,{},React.createElement(ThemeProvider,{},React.createElement(PremiumShell,{user:{email:'synthetic@example.com'},logout:()=>{}},React.createElement('p',{},'Saved records')))));
 assert.match(html,/aria-label="Main navigation"/);assert.match(html,/aria-label="Quick actions"/);assert.match(html,/Skip to content/);assert.match(html,/Privacy &amp; Data/);
});
test('user supplied names and reminder text remain escaped',()=>{
 const d=data();d.profile.data.full_name='<script>unsafe</script>';d.doses.data.days[0].doses[0].name='<img onerror=bad()>';
 const html=view(d);assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>|<img onerror/);
});
test('credits and reduced-motion behaviour remain in the scoped visual system',()=>{
 const css=readFileSync(new URL('../src/PremiumUI.css',import.meta.url),'utf8');
 assert.match(css,/From Uiverse.io by liyaxu123/);assert.match(css,/From Uiverse.io by njesenberger/);assert.match(css,/prefers-reduced-motion:reduce/);
 assert.match(css,/grid-template-columns:repeat\(7/);assert.match(css,/padding-bottom:130px/);assert.match(css,/--ms-bg:#fff2e7/);assert.match(css,/--ms-bg:#101a29/);
});

const themeCSS=readFileSync(new URL('../src/PremiumUI.css',import.meta.url),'utf8');
const brightTokens=Object.fromEntries([...themeCSS.slice(0,themeCSS.indexOf("html[data-theme='dark']")).matchAll(/(--ms-[\w-]+):\s*(#[0-9a-f]{6})/gi)].map(m=>[m[1],m[2]]));
const darkBlock=themeCSS.match(/html\[data-theme='dark'\]\s*\{([^}]+)\}/)[1];
const darkTokens={...brightTokens,...Object.fromEntries([...darkBlock.matchAll(/(--ms-[\w-]+):\s*(#[0-9a-f]{6})/gi)].map(m=>[m[1],m[2]]))};
function luminance(hex){const rgb=hex.slice(1).match(/../g).map(n=>parseInt(n,16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4);return rgb[0]*.2126+rgb[1]*.7152+rgb[2]*.0722}
for(const [theme,tokens] of [['bright',brightTokens],['dark',darkTokens]])test(`${theme} core text and semantic token pairs meet WCAG AA normal-text contrast`,()=>{
 const pairs=[['ink','bg'],['ink','surface'],['muted','surface'],['muted','raised'],['dark-ink','dark-card'],['dark-muted','dark-card'],['accent-ink','surface'],['teal','success-bg'],['warning-ink','warning-bg'],['danger','danger-bg'],['nav-on','nav-active']];
 for(const [fg,bg] of pairs){const a=luminance(tokens['--ms-'+fg]),b=luminance(tokens['--ms-'+bg]);assert.ok((Math.max(a,b)+.05)/(Math.min(a,b)+.05)>=4.5,`${theme}: ${fg} on ${bg}`)}
});
test('central themes retire legacy green overrides and preserve explicit contrast on dark cards',()=>{
 const source=readFileSync(new URL('../src/theme.jsx',import.meta.url),'utf8');assert.match(source,/classList\.remove\('theme-dark'\)/);assert.doesNotMatch(source,/classList\.toggle/);
 assert.match(themeCSS,/\.ms-card-prescription \.ms-card-note \{color:var\(--ms-dark-muted\)/);
});
