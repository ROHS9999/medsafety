import React, { useEffect, useId, useRef } from 'react';

export default function PatientModal({ title, close, children, wide = false }) {
  const ref = useRef(null), onClose = useRef(close), titleId = useId();
  onClose.current = close;
  useEffect(() => {
    const previous = document.activeElement, overflow = document.body.style.overflow;
    document.body.style.overflow = 'hidden';
    const focusable = () => [...(ref.current?.querySelectorAll('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex="0"]') || [])].filter(el => el.getClientRects().length);
    (focusable()[0] || ref.current)?.focus();
    const key = event => {
      if (event.key === 'Escape') { event.preventDefault(); onClose.current(); return }
      if (event.key !== 'Tab') return;
      const list = focusable(), first = list[0], last = list.at(-1);
      if (!first) { event.preventDefault(); ref.current?.focus() }
      else if (event.shiftKey && (document.activeElement === first || !ref.current.contains(document.activeElement))) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && (document.activeElement === last || !ref.current.contains(document.activeElement))) { event.preventDefault(); first.focus() }
    };
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); document.body.style.overflow = overflow; if (previous?.isConnected) previous.focus() };
  }, []);
  return <div className="modal-backdrop" onMouseDown={event => { if (event.target === event.currentTarget) close() }}>
    <div className={`modal ${wide ? 'wide-modal' : ''}`} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1} ref={ref}>
      <div className="modal-header"><h3 id={titleId}>{title}</h3><button className="icon-button" aria-label="Close dialog" onClick={close}>×</button></div>{children}
    </div>
  </div>;
}
