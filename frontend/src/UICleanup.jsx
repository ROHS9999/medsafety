import React from 'react';
import { consentParagraphs, consentDate, labHistoryCount } from './uiPresentation.mjs';
import './UICleanup.css';

export function ConsentText({ text }) {
  const paragraphs = consentParagraphs(text);
  return <div className="ui-consent-text">{paragraphs.length ? paragraphs.map((paragraph, index) =>
    <p key={index}>{paragraph}</p>) : <p>Consent explanation is unavailable. Please reload to view it.</p>}</div>;
}

export function ConsentAccepted({ accepted, timestamp }) {
  if (!accepted) return <span>You have not accepted photo-reading consent.</span>;
  const date = consentDate(timestamp);
  return <span>Consent accepted{date ? <> on <time dateTime={date.iso}>{date.label}</time>.</> : '. Acceptance time is not recorded.'}</span>;
}

export function LabHistoryNote({ result, results }) {
  const count = labHistoryCount(result, results);
  return <p className="ui-medical-note">{!count ? 'Result history unavailable.' :
    count === 1 ? 'Only one result recorded. A trend needs multiple results.' :
      count + ' results recorded. See All results for the history.'}</p>;
}

export function ExtractionFields({ medicine }) {
  const duration = medicine.duration_days ? medicine.duration_days + ' days' : medicine.duration_text;
  return <dl className="ui-extraction-fields">
    {[['Medicine name', medicine.name], ['Strength', medicine.strength], ['Dose', medicine.dose],
      ['Frequency', medicine.frequency], ['Duration', duration]].map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value || 'Not specified'}</dd></div>)}
  </dl>;
}
