# MedSafety

MedSafety is a B.Tech capstone that helps people turn a prescription into a medicine list they can review, track, and bring to a conversation with their doctor or pharmacist.

Prescriptions can be hard to read, especially when someone is already taking medicines from another prescription. MedSafety brings those records together and shows which combinations or ingredients need a closer look.

## What you can do

- **Review a prescription.** Upload a photo or PDF, compare the extracted medicine names and instructions with the original, and correct anything unclear before confirming. You can also add medicines by hand.
- **Check medicines together.** See known drug interactions, repeated active ingredients, and matches against recorded allergies or selected health conditions. The report shows which medicines it could only partially check and why.
- **Manage what you take.** View current medicines, set reminder times, and record doses. Keep related information such as lab results and emergency contacts in one place.
- **Ask about saved records.** Use the built-in record lookup or opt in to Groq to help organize relevant facts from your records.

## How it works

The frontend uses **React and Vite**. The **FastAPI** backend uses **SQLAlchemy**, with **SQLite** for local development and a **PostgreSQL** configuration for deployment.

**Gemini** transcribes the prescription into a draft. The app checks extracted fields against the transcribed line, marks uncertainty, and lets the user confirm the result. Ingredient lookup uses local brand mappings and, where available, product evidence from RxNorm and selected Indian sources.

Safety warnings come from **DDInter** and explicit rules in the backend. The engine checks confirmed medicines together and considers their dates, including an estimated period during which a recently stopped medicine may still matter. Optional Groq chat selects from facts the server has already retrieved. It has a separate consent step.

## Run locally

From the project root in PowerShell, start the API:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload
```

In a second terminal, start the frontend:

```powershell
cd frontend
npm ci
npm run dev
```

Open the URL Vite prints. The API documentation is available at [localhost:8000/docs](http://localhost:8000/docs).

For a fresh local database, load the interaction reference data from the project root with `python load_interactions.py "Dataset/clean/DDIndex"`. See [env.example](env.example) for backend settings. Live prescription reading uses `GEMINI_API_KEY` and `GEMINI_MODEL`. Manual entry and the rule based checks can be used without an AI key.

## Demo and evaluation

The project includes a [synthetic prescription](demo_assets/synthetic_prescription.png), backend and frontend tests, and a [50-case safety scorecard](scorecard/safety_score.md). The recorded run matched 46 of 50 expected outcomes. The cases were written for the project and have not been independently reviewed.

The checks depend on the medicines, ingredients, and health details available. An empty warning list cannot establish that a combination is safe. MedSafety is a student project for exploring medication decision support. Use fictional records in a public demo.

See the [deployment guide](DEPLOY.md) for the hosted demo setup.
