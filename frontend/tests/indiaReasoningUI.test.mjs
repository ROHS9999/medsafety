import assert from 'node:assert/strict';
import { test, after } from 'node:test';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { StaticRouter } from 'react-router-dom/server.js';
import { createServer } from 'vite';
const server=await createServer({server:{middlewareMode:true,hmr:false},appType:'custom',logLevel:'error'});
after(()=>server.close());
const {ChatThread}=await server.ssrLoadModule('/src/Chat.jsx');
const render=reply=>renderToStaticMarkup(React.createElement(StaticRouter,{},React.createElement(ChatThread,{messages:[{role:'assistant',reply}]})));
const reply={facts:[{id:'R1',text:'7 medicines still need ingredient verification.',source_label:'Medicine review',source_path:'/medicines',important:true}],details:[{id:'D1',text:'Synthetic Unknown: ingredient not established.',source_label:'Coverage details',source_path:'/safety'}],notice:'Groq reply could not be validated; showing saved facts.'};
test('complex fallback shows count once and native expandable record details',()=>{
 const html=render(reply);assert.equal((html.match(/7 medicines still need/g)||[]).length,1);
 assert.match(html,/<details[^>]*><summary>Medicine verification, evidence and record details/);
 assert.doesNotMatch(html,/<details[^>]*open/);assert.match(html,/href="\/medicines"/);assert.match(html,/href="\/safety"/);
});
test('expanded facts remain escaped and cannot insert external or script links',()=>{
 const html=render({...reply,details:[{id:'D1',text:'<script>unsafe</script>',source_label:'Unsafe',source_path:'https://bad.example'},{id:'D2',text:'Other',source_label:'Unsafe',source_path:'javascript:bad()'}]});
 assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/href="https:|href="javascript:|<script>/);
});
test('serious server finding stays visible before the details disclosure',()=>{
 const html=render({...reply,facts:[{id:'R1',text:'MAJOR synthetic engine warning',source_label:'Existing engine',source_path:'/safety',important:true}]});
 assert.ok(html.indexOf('MAJOR')<html.indexOf('<details'));assert.match(html,/chat-important/);
});

test('additional serious findings cannot disappear inside a collapsed disclosure without a visible alert',()=>{
 const html=render({...reply,details:[{id:'D9',text:'Additional MAJOR synthetic warning',important:true,source_path:'/safety',source_label:'Safety'}]});
 assert.match(html,/role="alert"/);assert.match(html,/1 additional serious findings need review/);assert.ok(html.indexOf('additional serious findings')<html.indexOf('<details'));
});
