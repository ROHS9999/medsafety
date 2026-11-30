/** Synthetic React DOM unit checks, not visual/browser QA. Optional test tooling stays outside app dependencies. */
import assert from 'node:assert/strict';
import React, { act } from 'react';
import { createServer } from 'vite';
const {JSDOM}=await import(process.env.MEDSAFETY_JSDOM_MODULE);
const dom=new JSDOM('<!doctype html><div id="root"></div>',{url:'http://medsafety.test/',pretendToBeVisual:true});
for(const k of ['window','document','HTMLElement','HTMLInputElement','HTMLTextAreaElement','Node','Event','MouseEvent','KeyboardEvent','customElements','sessionStorage','localStorage'])globalThis[k]=k==='window'?dom.window:dom.window[k];
const { createRoot } = await import('react-dom/client');
globalThis.IS_REACT_ACT_ENVIRONMENT=true;window.scrollTo=()=>{};window.HTMLElement.prototype.scrollIntoView=()=>{};
window.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
const calls=[],errors=[],oldError=console.error;console.error=(...args)=>errors.push(args.map(String).join(' '));
const safety={checked:[],not_checked:[],allergy_warnings:[],illness_warnings:[],duplicates:[],interactions:[],unrated:[],separated:[],still_in_body:[],conditions_counted:[],conditions_ignored:[],notes:[],questions:[]};
const fixtures={
 '/me':{id:1,email:'synthetic-ui@example.com'},'/health':{status:'ok'},'/profile':{full_name:'Synthetic UI Patient',age:35,sex:'other'},
 '/reading/usage':{used_today:0,remaining:5,limit_per_day:5},'/safety/check':safety,
 '/safety/daily-exposure':{active_medicine_count:0,status:'cannot_calculate',ingredients:[],unassessed_medicines:[],threshold:{status:'unavailable',message:'Threshold assessment unavailable.'},limitations:[]},
 '/doses':{date:'2026-11-22',days:[{date:'2026-11-22',doses:[],taken:0,pending:0,missed:0}],plan_items:[],grace_minutes:120},
 '/vaccines/reminders':{due:[],overdue:[],upcoming:[],unavailable:[],notes:[],recorded_count:0,custom_records:[],schedule_available:false},
 '/chat/consent':{accepted:false,existing_ai_permission:false,configured:false,version:'synthetic',text:'Synthetic consent.'},
 '/chat':{answer:'Synthetic saved answer.',facts:[{id:'R1',text:'No current confirmed medicines are recorded.',source_path:'/medicines',source_label:'My medicines'}],provider:'local',notice:'Saved-record mode.',service_status:'local'},
 '/consent':{accepted:false,text:'Synthetic photo permission.',version:'synthetic'},'/medicine-lookup/consent':{accepted:false,text:'Synthetic product permission.',version:'synthetic'},
 '/search':[],'/medicines':[],'/prescriptions':[],'/doctors':[],'/reminders':[]
};
globalThis.fetch=async(input,options={})=>{
 const path=new URL(input).pathname,method=options.method||'GET';
 if(path==='/login'){assert.match(options.body.get('username'),/^synthetic/);assert.match(options.body.get('password'),/^Synthetic/)}
 calls.push({path,method,body:options.body});
 let value=path==='/login'?{access_token:'synthetic-dom-token'}:path==='/signup'?{id:1,email:JSON.parse(options.body).email}:fixtures[path];
 if(value===undefined)throw Error('Unmocked endpoint '+path);
 return {ok:true,status:200,headers:new Headers({'content-type':'application/json'}),json:async()=>value};
};
const server=await createServer({server:{middlewareMode:true,hmr:false},appType:'custom',logLevel:'error'});
const {BrowserRouter}=await import('react-router-dom');
const {ThemeProvider}=await server.ssrLoadModule('/src/theme.jsx');
const {AuthProvider}=await server.ssrLoadModule('/src/auth.jsx');
const {default:App}=await server.ssrLoadModule('/src/App.jsx');
const pause=()=>new Promise(r=>setTimeout(r,30));let root;
async function settle(){await act(pause);await act(pause)}
async function mount(){await act(async()=>{root=createRoot(document.getElementById('root'));root.render(React.createElement(React.StrictMode,{},React.createElement(BrowserRouter,{},React.createElement(ThemeProvider,{},React.createElement(AuthProvider,{},React.createElement(App))))));await pause()});await settle()}
async function click(e){assert.ok(e,'Expected control');await act(async()=>{e.dispatchEvent(new window.MouseEvent('click',{bubbles:true}));await pause()});await settle()}
async function fill(e,value){assert.ok(e);await act(async()=>{const proto=e.tagName==='TEXTAREA'?window.HTMLTextAreaElement.prototype:window.HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(e,value);e.dispatchEvent(new window.Event('input',{bubbles:true}));e.dispatchEvent(new window.Event('change',{bubbles:true}));await pause()})}
async function submit(form){assert.ok(form);await act(async()=>{form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await pause()});await settle()}
const link=selector=>document.querySelector(selector);
try{
 await mount();assert.equal(document.documentElement.dataset.theme,'light');assert.ok(link('input[type=email]'));assert.ok(link('.ms-floating-character'));
 await click(link('[role=switch]'));assert.equal(document.documentElement.dataset.theme,'dark');assert.equal(localStorage.getItem('medsafety_theme'),'dark');assert.equal(document.body.classList.contains('theme-dark'),false);
 await act(async()=>root.unmount());await mount();assert.equal(document.documentElement.dataset.theme,'dark');
 console.log('PASS bright default, instant theme switch, saved dark remount and floating email');
 await fill(link('input[type=email]'),'synthetic-ui@example.com');await fill(link('input[type=password]'),'Synthetic-only-password42');await submit(link('form.form-stack'));
 assert.ok(sessionStorage.getItem('medsafety_token'));assert.ok(link('.ms-floating-nav'));assert.ok(document.body.textContent.includes('Synthetic UI Patient'));
 console.log('PASS existing login contract and authenticated shell in synthetic React DOM');
 await click(link('a[href="/search"]'));await fill(link('#ms-record-search-input'),'Synthetic record');await submit(link('.ms-record-search'));assert.equal(new URLSearchParams(window.location.search).get('q'),'Synthetic record');assert.ok(calls.some(c=>c.path==='/search'));assert.ok(document.body.textContent.includes('No matching records'));
 console.log('PASS Records search retains an accessible input and submits to the existing search API');
 await click(link('a[href="/medicines?action=add"]'));assert.equal(window.location.pathname,'/medicines');assert.ok(link('.manual-medicine-form'));assert.equal(window.location.search,'');
 await click(link('.ms-floating-nav a[href="/prescriptions?action=upload"]'));assert.equal(window.location.pathname,'/prescriptions');assert.ok(link('[role=dialog]'));assert.ok(link('input[type=file]'));
 await act(async()=>{document.dispatchEvent(new window.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));await pause()});assert.equal(link('[role=dialog]'),null);
 console.log('PASS Add Medicine, Upload route actions and keyboard Escape close use existing workflows');
 await click(link('.ms-floating-nav a[href="/"]'));await fill(link('.ms-chat-quick textarea'),'What medicines are recorded?');await submit(link('.ms-chat-quick'));
 assert.equal(window.location.pathname,'/chat');assert.equal(window.location.search,'');assert.ok(document.body.textContent.includes('No current confirmed medicines'));
 const chats=calls.filter(c=>c.path==='/chat');assert.equal(chats.length,1);assert.equal(JSON.parse(chats[0].body).use_ai,false);assert.ok(link('.chat-form textarea'));
 console.log('PASS dashboard question sends exactly once under Strict Mode, stays out of URL, retains textarea and defaults to local mode');
 await click(link('.ms-account-menu summary'));await click(link('.ms-account-menu button'));assert.equal(sessionStorage.getItem('medsafety_token'),null);
 await click([...document.querySelectorAll('.auth-tabs button')].find(b=>b.textContent==='Create account'));
 await fill(link('input[type=email]'),'synthetic-new-ui@example.com');await fill(link('input[type=password]'),'Synthetic-new-password42');await submit(link('.form-stack'));
 assert.ok(calls.some(c=>c.path==='/signup'&&JSON.parse(c.body).email==='synthetic-new-ui@example.com'));assert.ok(link('.ms-header'));
 console.log('PASS signup floating email preserves the original signup/login flow');
 const unexpected=errors.filter(e=>!e.includes('React Router Future Flag'));
 assert.deepEqual(unexpected,[],'Unexpected React console errors');console.log('PASS no React console warnings/errors in exercised synthetic interactions');
}finally{if(root)await act(async()=>root.unmount());await server.close();dom.window.close();console.error=oldError}
