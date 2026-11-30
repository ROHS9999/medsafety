export function consentParagraphs(text) {
  return typeof text === 'string' ? text.split(/\r?\n+|\s+(?=\d+\.\s)/).map(part => part.trim()).filter(Boolean) : [];
}

export function consentDate(value) {
  if (typeof value !== 'string' || !value.trim()) return null;
  const date = new Date(/[zZ]$|[+-]\d\d:\d\d$/.test(value) ? value : value + 'Z');
  if (Number.isNaN(date.getTime())) return null;
  return { iso: date.toISOString(), label: new Intl.DateTimeFormat('en-GB', {
    day: 'numeric', month: 'long', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short',
  }).format(date) };
}

export function emergencyValue(label, value) {
  if (value === null || value === undefined || value === '') {
    return label === 'Kidney notes' ? 'No kidney function result recorded' : 'Not recorded';
  }
  if (typeof value === 'boolean') return value ? 'Yes (as recorded)' : 'No (as recorded)';
  return String(value);
}

export function emergencyEmpty(kind) {
  return { allergies: 'No allergies recorded', conditions: 'No ongoing conditions recorded',
    medicines: 'No current confirmed medicines recorded', doctors: 'No doctors recorded',
    contacts: 'No emergency contacts recorded' }[kind] || 'No information recorded';
}

export function labHistoryCount(result, results) {
  if (!result || !Array.isArray(results)) return null;
  const normalise = value => String(value ?? '').trim().toLowerCase();
  return results.filter(row => normalise(row.test_name) === normalise(result.test_name) &&
    normalise(row.unit) === normalise(result.unit)).length;
}
