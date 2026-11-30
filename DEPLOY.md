# Putting MedSafety online (Render free + Neon free)

This is for the DEMO with the 4 fake patients. Do not put real patient data on a free plan.

## What runs where
- Render (free web service): the API. It sleeps after 15 minutes without traffic and wakes in about a minute.
- Neon (free PostgreSQL): all data and the prescription photos. It also sleeps after 5 minutes and wakes in a moment.
- Your computer: only for loading the data once.

## Settings the server needs (Render dashboard > Environment)
| Name | Value |
|---|---|
| APP_ENV | production (the server refuses to start with unsafe settings) |
| DATABASE_URL | the Neon connection string (postgresql://...?sslmode=require) |
| SECRET_KEY | made by Render (generateValue). 32+ characters |
| CORS_ORIGINS | the address of the teammates' screens, for example https://medsafety.vercel.app (several: separate with commas) |
| PHOTO_STORAGE | db (photos kept in the database, because Render's free disk is wiped) |
| CLIENT_IP_HEADER | cf-connecting-ip (so the rate limits see the real visitor, not Render's proxy) |
| GEMINI_API_KEY | your key. Use a PAID key for real patients: the free tier may use the data |
| GEMINI_MODEL | the text/vision model you tested (run list_models.py). Do not keep the default in config.py |
| CONSENT_REQUIRED | do NOT set it. It must stay on |

## Steps
1. On your computer: replace requirements.txt with the new one, then `pip install -r requirements.txt` and run `pytest --ignore=repeat_test.py` (expect 365 passed).
2. Check .gitignore keeps out .env, venv/, medsafety.db, uploads/. Push the project (with render.yaml) to GitHub.
3. Neon: create a project, copy the connection string.
4. Load the data into Neon from your computer. In PowerShell, in the project folder (this setting lives only in this window):
   ```
   $env:DATABASE_URL = "paste the Neon string here"
   python load_interactions.py "Dataset\clean\DDIndex"
   python demo_data.py
   python demo_data.py verify
   ```
   Expect: 160235 pairs loaded, and 10 lines with [OK]. Close the window afterwards.
5. Render: New > Blueprint > choose the GitHub project > fill DATABASE_URL, CORS_ORIGINS, GEMINI_API_KEY, GEMINI_MODEL > Apply.
6. Wait for "Live". Read the log: lines starting with [production] warning tell you what is still missing.

## Check it works
- Open https://YOUR-NAME.onrender.com/health (wakes the app), then /health/db: expect "database": "postgresql".
- Open /docs. Log in as meera.demo@example.com (password Demo@12345). GET /safety/check shows the penicillin and warfarin warnings.
- POST /consent, upload a small photo, GET /prescriptions/{id}/file shows the same photo back.
- From your phone make 6 wrong logins for one email: the 6th is refused. Then log in from your laptop: it still works.
  (If the laptop is blocked too, the real-address header is not working: tell me.)

## Before every demo
Open /health about 2 minutes before. Render and Neon both wake on the first request.

## Limits to write in the report
- Free web service: sleeps after 15 minutes, first request is slow. Free Render database is not used because it expires after 30 days.
- Photos live in the database: Neon free has a 1 GB cap, so use small photos.
- Rate-limit counts and the AI explanation cache are in memory: they restart with the server.
- The access log still shows the visitor address.
- Real patients need: a paid host without sleep, a paid Gemini key, backups, and a privacy review.
