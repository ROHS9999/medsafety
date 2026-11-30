import { Link } from 'react-router-dom'
import BlisterHero from '../components/art/BlisterHero.jsx'
const Page = ({ title, text }) => (
  <div className="min-h-screen grid place-items-center p-6 text-center"><div><BlisterHero className="w-56 mx-auto" /><h1 className="text-4xl my-3">{title}</h1><p className="text-muted mb-4">{text}</p>
    <Link to="/" className="inline-block bg-primary text-onprimary rounded-ctl px-5 py-3 font-semibold">Back to start</Link></div></div>)
export const NotFound = () => <Page title="Page not found" text="That page is not here." />
export const Goodbye = () => <Page title="Your data is deleted" text="Your account and all records were removed." />
