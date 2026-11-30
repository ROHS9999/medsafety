export function activeMedicines(records, day) {
  if (!Array.isArray(records)) return null;
  return records.filter(m => m.confirmed && (m.status || 'active') === 'active' && (!m.start_date || m.start_date <= day));
}
export function medicinesNeedingReview(records, day) {
  if (!Array.isArray(records)) return null;
  return records.filter(m => !m.confirmed || ((m.status || 'active') === 'active' && (!m.start_date || m.start_date <= day) &&
    (m.unclear || !m.salt_name || !['verified', 'patient_confirmed'].includes(m.ingredient_status))));
}
export function calculationCoverage(report) {
  if (!report || !Number.isInteger(report.active_medicine_count) || report.active_medicine_count < 0 || !Array.isArray(report.ingredients) || !Array.isArray(report.unassessed_medicines)) return null;
  const missing = new Set(report.unassessed_medicines.map(m => m.medicine_id));
  const records = new Map();
  for (const ingredient of report.ingredients) for (const contribution of ingredient.medicines || []) {
    const ok = contribution.status === 'calculated' && !missing.has(contribution.medicine_id);
    records.set(contribution.medicine_id, (records.get(contribution.medicine_id) ?? true) && ok);
  }
  const calculated = [...records.values()].filter(Boolean).length, total = report.active_medicine_count;
  if (calculated > total) return null;
  return { calculated, total, percent: total ? Math.round(100 * calculated / total) : 0 };
}
export function nextRecordedDose(report, at) {
  const pending = (report?.days?.[0]?.doses || []).filter(d => d.status === 'pending');
  return pending.find(d => d.time && d.time >= at) || pending[0] || null;
}
export function reminderPreview(doseReport, vaccines, reminders) {
  const out = [];
  const dose = (doseReport?.days?.[0]?.doses || []).find(d => d.status === 'pending');
  if (dose) out.push({ key: 'dose-' + dose.key, title: dose.name, detail: `${dose.scheduled_date} · ${dose.label}`, to: '/today', kind: 'medicine' });
  const vaccine = [...(vaccines?.overdue || []), ...(vaccines?.due || []), ...(vaccines?.upcoming || [])][0];
  if (vaccine) out.push({ key: 'vaccine-' + vaccine.code, title: `${vaccine.vaccine}${vaccine.dose ? ' · ' + vaccine.dose : ''}`, detail: vaccine.due_on || vaccine.when_text || 'Review recorded schedule', to: '/vaccines', kind: 'vaccine' });
  const review = (doseReport?.plan_items || []).find(item => item.acknowledgement_review_on || item.schedule_status === 'needs_confirmation');
  if (review) out.push({ key: 'review-' + review.medicine_id, title: review.acknowledgement_review_on ? 'Review reminder acknowledgement' : 'Medicine schedule needs review', detail: `${review.name}${review.acknowledgement_review_on ? ' · ' + review.acknowledgement_review_on : ''}`, to: '/today', kind: 'review' });
  for (const item of Array.isArray(reminders) ? reminders : []) {
    if (out.length >= 3) break;
    if (!['course_ending', 'questions', 'not_confirmed'].includes(item.kind)) continue;
    out.push({ key: item.kind + '-' + (item.ref_id ?? out.length), title: item.title, detail: item.date || 'From your saved records', to: item.kind === 'questions' ? '/questions' : item.kind === 'not_confirmed' ? '/medicines' : '/today', kind: 'review' });
  }
  return out.slice(0, 3);
}
