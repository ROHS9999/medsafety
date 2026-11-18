import { Stethoscope } from 'lucide-react';
import CrudPage from '../components/CrudPage';
import { api } from '../api/endpoints';

const fields = [
  { name: 'name', label: 'Name', required: true, full: true, placeholder: 'e.g. Dr. A. Sharma' },
  { name: 'speciality', label: 'Speciality' },
  { name: 'clinic', label: 'Clinic' },
  { name: 'phone', label: 'Phone', type: 'tel' },
];

const columns = [
  { key: 'name', label: 'Name', render: (d) => <span className="font-medium text-slate-900">{d.name}</span> },
  { key: 'speciality', label: 'Speciality' },
  { key: 'clinic', label: 'Clinic' },
  { key: 'phone', label: 'Phone' },
];

export default function Doctors() {
  return (
    <CrudPage
      title="Doctors"
      subtitle="Doctors you can link to prescriptions. Deleting a doctor keeps their prescriptions."
      icon={Stethoscope}
      noun="Doctor"
      resource={api.doctors}
      fields={fields}
      columns={columns}
      emptyText="Add the doctors who prescribe your medicines."
      filters={[{ name: 'q', param: 'q', label: 'Search', type: 'text', placeholder: 'Name, speciality or clinic' }]}
    />
  );
}
