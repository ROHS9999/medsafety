// LDRS Helix by UI Ball / Griffin Johnston, MIT. https://uiball.com/ldrs/
import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { useReducedMotion } from './theme';

export function HelixMark({ reduced = false, ready = false }) {
  return <span className="ms-helix-mark" aria-hidden="true">
    <svg viewBox="0 0 48 48" className="ms-helix-orbits"><ellipse cx="24" cy="24" rx="18" ry="8" /><ellipse cx="24" cy="24" rx="18" ry="8" transform="rotate(60 24 24)" /><ellipse cx="24" cy="24" rx="18" ry="8" transform="rotate(120 24 24)" /></svg>
    {!reduced && ready ? <l-helix size="25" speed="2.5" color="var(--ms-brand-accent)" /> : <svg viewBox="0 0 20 28" className="ms-helix-static">{[5,11,17,23].map((y,i)=><g key={y}><circle cx={i%2?6:14} cy={y} r="2" /><circle cx={i%2?14:6} cy={y} r="2" /></g>)}</svg>}
  </span>;
}
export default function HelixBrand() {
  const reduced = useReducedMotion(), [ready, setReady] = useState(false);
  useEffect(() => { let live=true; import('ldrs/helix').then(() => { if(live)setReady(true) }).catch(() => {}); return () => {live=false} }, []);
  return <Link className="ms-wordmark" to="/" aria-label="MedSafety home"><HelixMark reduced={reduced} ready={ready} /><span>MedSafety</span></Link>;
}
