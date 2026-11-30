import { useCallback, useEffect, useRef, useState } from 'react';
import { request } from './api';
import { localDay, localClock } from './notifications.mjs';
const names=['profile','safety','usage','medicines','exposure','doses','vaccines','reminders'];
const initial=()=>Object.fromEntries(names.map(name=>[name,{data:null,loading:true,error:''}]));
export default function useOverviewData() {
  const [data,setData]=useState(initial),[version,bump]=useState(0), current=useRef(0);
  const refresh=useCallback(()=>bump(v=>v+1),[]);
  useEffect(()=>{
    const sequence=++current.current,controller=new AbortController(),options={signal:controller.signal}, day=localDay(),at=localClock();
    const loads={profile:()=>request('/profile',options),safety:()=>request('/safety/check',options),usage:()=>request('/reading/usage',options),medicines:()=>request('/medicines',options),
      exposure:()=>request('/safety/daily-exposure?on_date='+day,options),doses:()=>request(`/doses?on_date=${day}&at=${at}&days_back=0`,options),vaccines:()=>request('/vaccines/reminders?on_date='+day,options),reminders:()=>request('/reminders?on_date='+day,options)};
    setData(initial());
    Object.entries(loads).forEach(([name,load])=>load().then(value=>{
      if(controller.signal.aborted||sequence!==current.current)return;
      if(['medicines','reminders'].includes(name)&&!Array.isArray(value))throw new Error('These records could not be read.');
      setData(previous=>({...previous,[name]:{data:value,loading:false,error:''}}));
    }).catch(error=>{
      if(controller.signal.aborted||sequence!==current.current)return;
      setData(previous=>({...previous,[name]:{data:null,loading:false,error:name==='profile'&&error.status===404?'':error.message}}));
    }));
    return()=>controller.abort();
  },[version]);
  useEffect(()=>{
    const show=()=>{if(document.visibilityState==='visible')refresh()};
    const interval=setInterval(show,60000);window.addEventListener('focus',show);document.addEventListener('visibilitychange',show);
    return()=>{clearInterval(interval);window.removeEventListener('focus',show);document.removeEventListener('visibilitychange',show)};
  },[refresh]);
  return {...data,refresh};
}
