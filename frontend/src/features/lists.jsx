import CrudPage from './CrudPage.jsx'
import { allergies, conditions, doctors } from '../api/endpoints.js'
const sev = ['mild', 'moderate', 'severe']
export const Allergies = () => <CrudPage title="Allergies" noun="allergy" intro="Tell us what you react to. Every new medicine is checked against this list." api={allergies} primary="substance" secondary={['reaction']}
  fields={[{ name: 'substance', label: 'Substance', required: true }, { name: 'reaction', label: 'Reaction' }, { name: 'severity', label: 'Severity', options: sev }]} />
export const Illnesses = () => <CrudPage title="Illnesses" noun="illness" intro="Finished short-term illnesses are ignored by the check. Long-term illnesses always count." api={conditions} primary="name" secondary={['acuity_type', 'status']}
  fields={[{ name: 'name', label: 'Illness', required: true }, { name: 'acuity_type', label: 'Short-term (acute) or long-term (chronic)', options: ['acute', 'chronic'], required: true }, { name: 'severity', label: 'Severity', options: sev },
    { name: 'status', label: 'Status', options: ['ongoing', 'resolved'], default: 'ongoing' }, { name: 'diagnosed_date', label: 'Diagnosed on', type: 'date' }, { name: 'resolved_date', label: 'Resolved on', type: 'date' }]} />
export const Doctors = () => <CrudPage title="Doctors" noun="doctor" intro="Keep your doctors here to link them to prescriptions." api={doctors} primary="name" secondary={['speciality', 'clinic', 'phone']}
  fields={[{ name: 'name', label: 'Name', required: true }, { name: 'speciality', label: 'Speciality' }, { name: 'clinic', label: 'Clinic' }, { name: 'phone', label: 'Phone', type: 'tel' }]} />
