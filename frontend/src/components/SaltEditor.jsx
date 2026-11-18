import { useState } from 'react';
import { Button, Input, useToast } from './ui';
import { api } from '../api/endpoints';

// Sets the active ingredient (salt) by hand. Empty text clears it.
export default function SaltEditor({ medicine, onSaved }) {
  const toast = useToast();
  const [value, setValue] = useState(medicine.salt_name || '');
  const [saving, setSaving] = useState(false);
  const changed = value.trim() !== (medicine.salt_name || '');

  const save = async () => {
    setSaving(true);
    try {
      const updated = await api.medicines.setSalt(medicine.id, value.trim() || null);
      toast.success(updated.salt_name ? `Salt set to ${updated.salt_name}.` : 'Salt cleared.');
      onSaved?.(updated);
    } catch (e) {
      toast.error(e.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        className="max-w-xs"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Active ingredient, e.g. Paracetamol"
        aria-label={`Active ingredient of ${medicine.name}`}
      />
      <Button size="sm" variant="secondary" onClick={save} loading={saving} disabled={!changed}>Save salt</Button>
    </div>
  );
}
