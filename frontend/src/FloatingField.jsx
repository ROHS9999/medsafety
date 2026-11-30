// From Uiverse.io by liyaxu123 - https://uiverse.io/liyaxu123/warm-eel-62
// MIT License, Copyright (c) liyaxu123 (????). Adapted for controlled React fields and accessible labels.
import React, { useId } from 'react';

export default function FloatingField({ label, id, multiline = false, value = '', className = '', hint, ...props }) {
  const generated = useId();
  const fieldId = id || 'ms-field-' + generated.replaceAll(':', '');
  const Tag = multiline ? 'textarea' : 'input';
  const filled = value !== null && String(value).length > 0;
  return <div className={`ms-floating-field ${filled ? 'has-value' : ''} ${className}`}>
    <Tag {...props} id={fieldId} value={value ?? ''} aria-describedby={hint ? fieldId + '-hint' : props['aria-describedby']} />
    <label htmlFor={fieldId}><span className="ms-sr-only">{label}</span><span aria-hidden="true">{Array.from(label).map((character, index) =>
      <span className="ms-floating-character" key={index} style={{ transitionDelay: `${index * 50}ms` }}>{character === ' ' ? '\u00a0' : character}</span>)}</span></label>
    {hint && <small id={fieldId + '-hint'} className="ms-field-hint">{hint}</small>}
  </div>;
}
