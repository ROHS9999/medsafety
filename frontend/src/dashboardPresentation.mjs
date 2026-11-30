export function profileCompletion(profile) {
  const name = typeof profile?.full_name === 'string' ? profile.full_name.trim().replace(/\s+/g, ' ') : '';
  const fields = [
    ['Name', Boolean(name)],
    ['Age', Number.isInteger(profile?.age) && profile.age >= 0 && profile.age <= 130],
    ['Sex', ['female', 'male', 'other'].includes(profile?.sex)],
  ];
  const filled = fields.filter(([, present]) => present).length;
  return { name, filled, total: fields.length, percent: Math.round(100 * filled / fields.length),
    complete: filled === fields.length, missing: fields.filter(([, present]) => !present).map(([label]) => label) };
}

export function readingUsage(data) {
  if (!data || !['used_today', 'remaining', 'limit_per_day'].every(key => Number.isInteger(data[key]) && data[key] >= 0) ||
      data.remaining > Math.max(0, data.limit_per_day - data.used_today)) return null;
  const raw = data.resets_at;
  const reset = typeof raw === 'string' ? new Date(/[zZ]$|[+-]\d\d:\d\d$/.test(raw) ? raw : raw + 'Z') : null;
  return { ...data, reset: reset && !Number.isNaN(reset.getTime()) ? reset : null,
    sharedLimit: data.remaining < Math.max(0, data.limit_per_day - data.used_today) };
}
