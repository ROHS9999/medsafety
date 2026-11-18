import { Navigate, Route, Routes } from 'react-router-dom';
import Layout from './components/Layout';
import Login from './pages/Login';
import Dashboard from './pages/Dashboard';
import Profile from './pages/Profile';
import Conditions from './pages/Conditions';
import Allergies from './pages/Allergies';
import LabResults from './pages/LabResults';
import Doctors from './pages/Doctors';
import PrescriptionUpload from './pages/PrescriptionUpload';
import PrescriptionReview from './pages/PrescriptionReview';
import PrescriptionHistory from './pages/PrescriptionHistory';
import MyMedicines from './pages/MyMedicines';
import SafetyReport from './pages/SafetyReport';

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Layout />}>
        <Route path="/" element={<Dashboard />} />
        <Route path="/profile" element={<Profile />} />
        <Route path="/conditions" element={<Conditions />} />
        <Route path="/allergies" element={<Allergies />} />
        <Route path="/labs" element={<LabResults />} />
        <Route path="/doctors" element={<Doctors />} />
        <Route path="/prescriptions" element={<PrescriptionHistory />} />
        <Route path="/prescriptions/new" element={<PrescriptionUpload />} />
        <Route path="/prescriptions/:id" element={<PrescriptionReview />} />
        <Route path="/medicines" element={<MyMedicines />} />
        <Route path="/safety" element={<SafetyReport />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
