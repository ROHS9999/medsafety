# MedSafety Project Log

Updated after every brick. Newest entry at the bottom of "Log".

## Status
- Bricks 1-27: done (212 tests pass: 209 + 3 new CORS tests)
- Next: Brick 28 (follow-up questions)
- Deadline: 18 Nov 2026 (assumed; 9 days from 9 Nov)
- Neo4j: postponed. Finish the project first with tables + CSV files. Decide later: build it, or write it as "future work" in the report.

## What we use now (simple)
- Database: SQLite (`medsafety.db`), moves to PostgreSQL in Brick 37. Relational = data in tables with rows.
- Interactions: `drug_interactions` table (160,235 DDInter pairs).
- Rules: 3 CSV files in `knowledge/` (allergy_families, illness_rules, half_lives).
- Gemini: reads prescription photos and rewords warnings in simple words.

## Bricks
| Brick | What | Status |
|---|---|---|
| 1-14 | Foundation (server, DB, login, profile, illnesses, allergies, labs, doctors, upload, medicines, privacy test) | Done |
| 15-21 | Reading (Gemini, checker, background reading, confirm/fix, count/date checks, scoring) | Done |
| 22-25 | Safety checks (interactions, same salt, allergies, illness rules, pregnancy, timing) | Done |
| 26 | Explanations in simple words | Done |
| 27 | API guide for teammates (+ CORS fix) | Done |
| 28 | Follow-up questions | Next |
| 29 | Brand to salt (needs friend's table) | Todo |
| 30 | Reading limit | Todo |
| 31 | Safer alternatives (needs friend's groups data) | Todo |
| 32 | Safety scorecard (needs friend's test cases) | Todo |
| 33 | Timeline, search, summary | Todo |
| 34 | Emergency card, reminders, vaccines | Todo |
| 35 | Privacy and security | Todo |
| 36 | Full journey test + demo patients | Todo |
| 37 | Deploy + PostgreSQL | Todo |

## Zip check (2026-11-09)
- Files, tables and endpoints match the summary.
- `medsafety.db` is NOT tracked in git (fixed earlier). Do not share the zip again: it holds the DB, Dataset/ and uploads/ photos.
- Brick 27 found: no CORS setting, so the teammates' React screens would be blocked by the browser. Fixed in `main.py`.
- Plain `pytest` crashes on `repeat_test.py` (a script). Use `pytest --ignore=repeat_test.py` or rename the file.
- A `.pyc` file is still tracked in git. `samples/` is in `.gitignore`, so teammates cannot get `answers.csv` or the sample images from git.
- `config.py` model default `gemini-3.1-flash-lite-image` has "image" in the name. Verify the right text/vision model (use `list_models.py`; also check `.env` for `GEMINI_MODEL`).
- `README.md` is one title line (UTF-16). Needs rewriting.
- Brick 26 does NOT cover "what each medicine is for / how to take it". Gap still open.
- "Support, not replace your doctor" is in the report text and closing line. Still needed in app screens, report and demo.
- Secret key default is `dev-only-change-me` (fix in Brick 35).

## Open problems
- Reader tested on printed text only, not handwriting.
- "3 of 5 medicines read" problem never traced.
- Only 4 sample prescriptions.

## Possible gaps (ask before adding)
- Lab normal-ranges table (~20 tests)
- Photo cleaning before reading
- Fallback for medicine pairs with no rule (RAG idea, or future work)
- 50-100 sample prescriptions
- Testing with 2-3 outside people

## Work that is not bricks
- Data friend: brand-to-salt table, verify the 3 starter tables, extend ALIASES, 30-50 safety test cases, more samples incl. handwriting.
- Teammates: screens (login/profile, medical data, upload + check screen, warnings + question pop-up, timeline/search/emergency card, phone layout).
- Everyone: report, diagrams, screenshots, scores, limitations, demo script (Meera), backup demo video.

## Honest limits for the report
- Reading tested on printed text only.
- Many Indian drugs missing from DDInter (e.g. cilnidipine).
- Half-lives are approximate; washout is a rough rule.
- Gemini free tier may use the data it sees (real patients need the paid tier).
- Decision support, not medical advice. Do not claim no other app checks interactions.

## "100% done" checklist
- [ ] Bricks 27-37 done, all tests pass
- [ ] Data tables checked by a person
- [ ] Reading score on real handwriting
- [ ] Safety scorecard number
- [ ] All screens work on a phone
- [ ] Deployed with fake demo patients
- [ ] Report finished, limits stated honestly
- [ ] Demo practised, backup video recorded

## Log
- 2026-11-09: Zip read, code matches summary, 209 tests pass. Neo4j postponed until project is finished. Project log file started.
- 2026-11-09: Brick 27 done. Wrote `API_GUIDE.md` (checked against a real sample run). Added CORS to `main.py` (allowed addresses: localhost:3000 and localhost:5173; more through `CORS_ORIGINS` in `.env`) and `test_cors.py` (3 tests). 212 tests pass.
