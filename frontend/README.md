# MedSafety – Frontend

React + Tailwind CSS frontend for the MedSafety FastAPI backend (Medication Safety & Health History Assistant).
Every screen calls the real backend, exactly as described in `Backend_API_Guide.docx`. There is no mock data.

## Requirements
- Node.js 18 or newer
- The FastAPI backend running at `http://127.0.0.1:8000`

## Install and run
```bash
# 1. start the backend (in the backend folder, virtual environment on)
uvicorn main:app --reload

# 2. start the frontend (in this folder)
npm install
cp .env.example .env      # Windows: copy .env.example .env
npm run dev
```
Open **http://localhost:5173**.

The dev server is locked to port **5173** (`strictPort`) because the backend only accepts browser calls from
`http://localhost:3000` and `http://localhost:5173`. If you need another address, ask the backend owner to add it to
`FRONTEND_ORIGINS` in the backend `.env`, and change `server.port` in `vite.config.js`.

## Connect to the backend
Set the address in `.env` (no trailing slash):
```
VITE_API_URL=http://127.0.0.1:8000
```
Restart `npm run dev` after changing it. The login screen prints the address in use, and the backend's live test page is
`http://127.0.0.1:8000/docs`. If the screens say "Cannot reach the backend", check that uvicorn is running and the origin is allowed.

Build for production: `npm run build` (output in `dist/`). Serve it with any static host that falls back to `index.html`
for unknown paths (needed by React Router).

## Screens
| Screen | Route | Backend calls |
|---|---|---|
| Login / Sign up | `/login` | `POST /login` (form), `POST /signup`, `GET /me` |
| Dashboard | `/` | `/profile`, `/conditions`, `/allergies`, `/medicines/current`, `/prescriptions`, `/labs/latest` |
| Patient profile | `/profile` | `GET/PUT /profile` (404 = empty form) |
| Medical conditions | `/conditions` | `/conditions` (+ `?status=`), PUT to mark resolved |
| Allergies | `/allergies` | `/allergies` (409 on duplicate shown) |
| Lab results | `/labs` | `/labs` (+ `?test_name=`), `/labs/latest`, flag shown with colour |
| Doctors | `/doctors` | `/doctors` (+ `?q=`) |
| Upload prescription | `/prescriptions/new` | `POST /prescriptions` (form + file, 10 MB) |
| Reading and verification | `/prescriptions/:id` | `GET /prescriptions/{id}` (polled every 4 s, up to ~3 min), `/file` (blob), `/medicines`, `POST /read`, `POST /confirm`, `PUT /medicines/{id}?confirm=true`, `POST /medicines/{id}/confirm`, `DELETE`, `PUT /salt` |
| Prescription history | `/prescriptions` | `GET /prescriptions` (+ `?doctor_id=`), `DELETE` |
| My medicines | `/medicines` | `GET /medicines/current`, `PUT /medicines/{id}/salt` |
| Safety report | `/safety` | `GET /safety/check`, `GET /safety/explain` |

## Healthcare rules built in
- Nothing is ever called "safe"; every backend note is always shown; "Decision support, not medical advice. Ask a doctor or pharmacist." appears on safety screens and in the footer.
- Seriousness labels (Avoid, Caution, Major, Moderate, Minor) are always shown with a colour; Avoid and Major come first.
- The prescription photo sits beside the medicine list; `reading_note` is always shown.
- An unclear medicine has no "Confirm as read" button. It can only be fixed, after ticking that it was checked against the photo.
- "Every medicine is listed and correct" is enabled only when no medicine is unconfirmed or unclear.
- `not_checked` medicines are always listed. If `/safety/explain` fails, the standard report is shown.

## Not provided by the backend (so not in the app)
- No logout call: "Log out" only clears the token in the browser. Tokens last 60 minutes; a 401 returns you to the login screen.
- Automatic salt matching is not available yet, so the active ingredient (salt) is set by hand per medicine.
- No endpoint to edit a prescription's date, doctor or notes after upload, and none to read a single medicine, so the app does not offer these.
- The guide does not describe the fields of `CheckedItem`, so the report shows whatever fields it returns in plain words.

## Project structure
```
src/
  api/         client.js (fetch wrapper, token, errors), endpoints.js (one function per backend call)
  context/     AuthContext.jsx
  components/  ui.jsx (design system), Layout.jsx, CrudPage.jsx, MedicineForm.jsx, SaltEditor.jsx, PrescriptionFile.jsx
  pages/       one file per screen
  utils.js     date and sorting helpers
```
The token is kept in `sessionStorage` only and is never logged. Use fake patients only: the AI parts send data to Google.
