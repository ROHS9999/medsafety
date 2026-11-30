const listFields = ['checked', 'not_checked', 'allergy_warnings', 'illness_warnings', 'duplicates',
  'interactions', 'unrated', 'separated', 'still_in_body', 'conditions_counted', 'conditions_ignored', 'notes'];

export function safetySummary(report) {
  const valid = report && listFields.every(key => Array.isArray(report[key])) &&
    [...report.checked, ...report.not_checked].every(m => Number.isInteger(m.medicine_id) && typeof m.name === 'string');
  const result = { valid: Boolean(valid), status: 'Unable to fully assess',
    description: 'A complete safety report is unavailable.', warnings: [], medicines: [], total: 0 };
  if (!valid) return result;

  const records = new Map();
  for (const item of [...report.checked, ...report.not_checked]) {
    if (!records.has(item.medicine_id)) records.set(item.medicine_id,
      { id: item.medicine_id, name: item.name, salts: [], reasons: [], attention: false });
    const record = records.get(item.medicine_id);
    record.salts = [...new Set([...record.salts, ...(item.salts || [])])];
    if (item.reason) record.reasons = [...new Set([...record.reasons, item.reason])];
    // Missing reasons must still preserve an incomplete status.
    if (report.not_checked.includes(item) && !item.reason) record.reasons.push('The backend could not fully check this medicine.');
  }
  let unresolvedNames = false;
  const warnings = [];
  const add = (kind, item, title, severity, names, urgent = false) => {
    warnings.push({ key: kind + '-' + warnings.length, title, severity, message: item.message || 'See the original report for details.', original: item, urgent });
    for (const name of names) {
      const matching = [...records.values()].filter(record => record.name === name);
      if (matching.length !== 1) unresolvedNames = true;
      matching.forEach(record => { record.attention = true });
    }
  };
  report.allergy_warnings.forEach(w => add('allergy', w, 'Allergy warning · ' + w.medicine, w.allergy_severity || 'Allergy', [w.medicine], true));
  report.illness_warnings.forEach(w => add('illness', w, w.medicine + ' · ' + (w.because_of || w.illness), w.level, [w.medicine], /avoid/i.test(w.level)));
  report.interactions.forEach(w => add('interaction', w, w.medicine_a + ' + ' + w.medicine_b, w.severity, [w.medicine_a, w.medicine_b], /major|contraindicated|severe/i.test(w.severity)));
  report.unrated.forEach(w => add('unrated', w, w.medicine_a + ' + ' + w.medicine_b, 'Severity not rated', [w.medicine_a, w.medicine_b]));
  report.duplicates.forEach(w => add('duplicate', w, 'Repeated ingredient · ' + w.salt, 'Review', w.medicines || []));
  const medicines = [...records.values()];
  const incomplete = medicines.filter(m => m.reasons.length).length;
  const total = medicines.length;
  const attention = unresolvedNames ? null : medicines.filter(m => m.attention).length;
  let status = 'Unable to fully assess';
  let description = 'Review the check limitations and missing health information.';
  if (warnings.some(w => w.urgent)) {
    status = 'Serious warnings reported';
    description = 'Allergy, serious interaction or avoid warnings require clinical review.';
  } else if (warnings.length) {
    status = 'Warnings require attention';
    description = 'Review the reported warnings with your doctor or pharmacist.';
  } else if (!total) {
    description = 'No medicines were included in this report. Add and confirm your medicines first.';
  } else if (!incomplete && !(report.questions || []).length) {
    // Notes can contain unsupported conditions, missing interaction data and washout assumptions.
    // The backend provides these as free text, so it cannot certify a complete assessment.
    description = 'No warnings were reported in available checks. Review the limitations before drawing conclusions.';
  }
  if (incomplete) description += ' ' + incomplete + ' medicine(s) could not be fully checked.';
  return { valid: true, status, description, warnings, medicines, total, incomplete,
    checked: medicines.filter(m => !m.reasons.length).length, attention };
}
