# MedSafety API Guide (for the screen team)

MedSafety is decision support. It never replaces a doctor or pharmacist. **Every screen that shows warnings must show this line:** "This is support, not a replacement for your doctor or pharmacist."

## 1. Start the server

```
uvicorn main:app --reload
```

- Address: `http://127.0.0.1:8000`
- Live test page (try every endpoint in the browser): `http://127.0.0.1:8000/docs`
- Test from a phone on the same Wi-Fi: `uvicorn main:app --host 0.0.0.0` and use `http://<your-computer-ip>:8000`
- The React app must run at an address the server allows. Allowed by default: `http://localhost:3000` and `http://localhost:5173`. For another address, add it in `.env`: `CORS_ORIGINS=http://localhost:3000,http://192.168.1.5:3000`, then restart the server.

## 2. Rules that apply everywhere

| Rule | Detail |
|---|---|
| Login | Send **form data** (not JSON): `username` = email, `password`. You get a token. |
| Token | Send `Authorization: Bearer <token>` on every call except `/health`, `/signup`, `/login`. The token lasts 60 minutes. On `401`, send the person to the login screen. |
| Privacy | Every person sees only their own data. Another person's id gives `404`, never their data. |
| Body type | JSON, except `/login` (form) and `POST /prescriptions` (multipart form, because of the file). |
| Dates | `YYYY-MM-DD`, for example `2026-11-08`. |
| Delete | Returns `204` with an empty body. |

### Errors
| Code | Meaning | What the screen does |
|---|---|---|
| 400 | Bad request (wrong file type, etc.) | Show `detail` |
| 401 | Not logged in, token expired, or wrong email/password | Go to login |
| 404 | Not found (or belongs to someone else) | Show "not found" |
| 409 | Conflict (duplicate allergy, already confirmed, still reading, flagged medicine) | Show `detail` |
| 413 | File larger than 10 MB | Show `detail` |
| 422 | A field is wrong | `detail` is a text **or a list**. For a list, show `loc` (which field) and `msg`. |

Example 422 (empty allergy name):
```json
{"detail": [{"type": "string_too_short", "loc": ["body", "substance"], "msg": "String should have at least 1 character"}]}
```

## 3. Accounts

| Call | Body | Reply |
|---|---|---|
| `GET /health` | none | `{"status": "running"}` |
| `POST /signup` | `{"email": "meera@example.com", "password": "Meera@12345"}` (password 8 to 72 characters) | `201` `{"id": 1, "email": "meera@example.com"}`. `409` if the email exists. |
| `POST /login` | form: `username`, `password` | `{"access_token": "...", "token_type": "bearer"}`. `401` if wrong. |
| `GET /me` | none | `{"id": 1, "email": "meera@example.com"}` |

## 4. Profile (one per person)

`PUT /profile` creates or replaces it. `GET /profile` returns it, or `404` if not created yet.

```json
{
  "full_name": "Meera Sharma",
  "age": 34,
  "sex": "female",
  "blood_group": "B+",
  "is_pregnant": false,
  "kidney_egfr": 90,
  "liver_note": null
}
```
Reply adds `"id"`. Only `full_name` is required.
Allowed values: `sex` = `female`, `male`, `other`. `blood_group` = `A+ A- B+ B- AB+ AB- O+ O-`. `age` 0 to 130. `kidney_egfr` 0 to 200.
These values are used by the safety check (pregnancy, kidney rules), so the profile screen should ask for them.

## 5. Illnesses (conditions)

| Call | Notes |
|---|---|
| `POST /conditions` | create, `201` |
| `GET /conditions` | list. Optional `?status=ongoing` or `?status=resolved` |
| `PUT /conditions/{id}` | replace |
| `DELETE /conditions/{id}` | `204` |

```json
{
  "name": "Hypertension",
  "severity": "moderate",
  "acuity_type": "chronic",
  "status": "ongoing",
  "diagnosed_date": "2020-03-01",
  "resolved_date": null
}
```
- `name` and `acuity_type` are required. `acuity_type` = `acute` (short-term) or `chronic` (long-term). `severity` = `mild`, `moderate`, `severe`. `status` = `ongoing` (default) or `resolved`.
- An `ongoing` illness cannot have `resolved_date`. `resolved_date` cannot be before `diagnosed_date`.
- Why it matters: finished short-term illnesses are ignored by the safety check; long-term ones always count.

## 6. Allergies

| Call | Notes |
|---|---|
| `POST /allergies` | `201`. `409` if the same substance is already added (not case-sensitive). |
| `GET /allergies` | list |
| `PUT /allergies/{id}` | replace |
| `DELETE /allergies/{id}` | `204` |

```json
{"substance": "Penicillin", "reaction": "Rash", "severity": "moderate"}
```
Only `substance` is required. `severity` = `mild`, `moderate`, `severe`.

## 7. Test results (labs)

| Call | Notes |
|---|---|
| `POST /labs` | `201` |
| `GET /labs` | all results, newest first. Optional `?test_name=Hemoglobin` |
| `GET /labs/latest` | only the newest result of each test |
| `PUT /labs/{id}` | replace |
| `DELETE /labs/{id}` | `204` |

```json
{
  "test_name": "Hemoglobin", "value": 11.2, "unit": "g/dL",
  "taken_on": "2026-10-01", "reference_low": 12, "reference_high": 15.5
}
```
Reply adds `"id"` and `"flag"`: `"low"`, `"normal"`, `"high"`, or `null` (no normal range given). Show `flag` as a colour or tag.
`test_name`, `value`, `taken_on` are required. `taken_on` cannot be in the future.

## 8. Doctors

| Call | Notes |
|---|---|
| `POST /doctors` | `201` |
| `GET /doctors` | list, A to Z. Optional `?q=rao` searches name, speciality and clinic |
| `PUT /doctors/{id}` | replace |
| `DELETE /doctors/{id}` | `204`. Their prescriptions stay, with no doctor. |

```json
{"name": "Dr. Rao", "speciality": "General physician", "clinic": "City Clinic", "phone": "+91 98765 43210"}
```
Only `name` is required. `phone` allows digits, `+`, `-`, spaces and brackets (7 to 20 characters).

## 9. Prescriptions and medicines

### 9.1 Upload
`POST /prescriptions` as **multipart form** (not JSON):

| Field | Required | Notes |
|---|---|---|
| `prescription_date` | yes | `YYYY-MM-DD`, not in the future |
| `doctor_id` | no | must be one of this person's doctors. `0` or empty means none. |
| `notes` | no | text |
| `file` | no | JPG, PNG or PDF, max 10 MB |

Reply (`201`):
```json
{
  "id": 1, "doctor_id": 1, "prescription_date": "2026-11-08", "notes": "Fever",
  "reading_status": "reading", "reading_error": null,
  "date_as_written": null, "doctor_as_written": null,
  "list_confirmed": false, "reading_note": null, "has_file": true
}
```

### 9.2 `reading_status` (the screen must handle all four)
| Value | Meaning | Screen |
|---|---|---|
| `none` | No file uploaded (manual entry) | Show "Add medicines" |
| `reading` | The app is reading the photo (takes some seconds) | Show a spinner. **Ask `GET /prescriptions/{id}` every 3 seconds** until it changes. |
| `ready` | Reading done | Open the "check what was read" screen |
| `failed` | Reading failed. See `reading_error`. | Show the error and a "Read again" button (`POST /prescriptions/{id}/read`) or let the person add medicines by hand |

`reading_note` may hold a short warning from the app's own checks (for example, the count of medicines may be wrong). Show it on the check screen.

### 9.3 Prescription calls
| Call | Notes |
|---|---|
| `GET /prescriptions` | list, newest first. Optional `?doctor_id=1` |
| `GET /prescriptions/{id}` | one prescription (use this for polling) |
| `GET /prescriptions/{id}/file` | the photo itself. **Needs the token**, so a plain `<img src>` will not work: fetch it with the header, then show it as a blob. |
| `POST /prescriptions/{id}/read` | read again. `202`. `400` if there is no file. |
| `POST /prescriptions/{id}/confirm` | body `{"nothing_is_missing": true}`. Confirms all medicines on the list at once. `400` if `false`. `409` if still reading, or if any medicine is flagged (the message lists their ids). |
| `DELETE /prescriptions/{id}` | `204`. Deletes the file and its medicines. |

### 9.4 Medicine calls
| Call | Notes |
|---|---|
| `GET /prescriptions/{id}/medicines` | everything on that prescription (confirmed or not) |
| `POST /prescriptions/{id}/medicines` | add one by hand (for a medicine the reader missed). It is saved as confirmed. `201` |
| `PUT /medicines/{id}` | edit. Add `?confirm=true` to edit and confirm in one step. Editing a flagged medicine clears its flag. |
| `POST /medicines/{id}/confirm` | confirm exactly as read. `409` if already confirmed, or if the medicine is flagged (`unclear`). For a flagged medicine use `PUT /medicines/{id}?confirm=true`. |
| `PUT /medicines/{id}/salt` | set the active salt by hand: `{"salt_name": "Paracetamol"}`. Send `null` or `""` to clear it. For a combination use `+`, for example `"Ibuprofen + Paracetamol"`. |
| `GET /medicines/current` | confirmed medicines that are not finished (no end date, or end date today or later) |
| `DELETE /medicines/{id}` | `204` |

Medicine body (`PUT` and `POST`):
```json
{
  "name": "Ecosprin 75", "strength": "75 mg", "dose": null, "frequency": "1-0-0",
  "duration_days": 30, "start_date": null, "end_date": null
}
```
Only `name` is required. `duration_days` 1 to 3650. If `start_date` is empty it becomes the prescription date. If `end_date` is empty and `duration_days` is given, the end date is calculated. `end_date` cannot be before `start_date`.

Medicine reply (`MedicineOut`):
```json
{
  "id": 1, "prescription_id": 1,
  "name": "Ecosprin 75", "strength": "75 mg", "dose": null, "frequency": "1-0-0",
  "duration_days": 30, "start_date": "2026-11-08", "end_date": "2026-12-07",
  "salt_name": "Aspirin", "half_life_hours": null,
  "confirmed": true, "unclear": false, "problems": [],
  "duration_text": null, "written_text": null, "suggested_duration_days": null
}
```
| Field | Use on the screen |
|---|---|
| `written_text` | What the photo said, word for word. Show it next to the photo so the person can compare. |
| `unclear` | `true` means the app is not sure. Highlight the row. The person must check and fix it. |
| `problems` | List of reasons it is flagged. Show them under the row. |
| `duration_text` | Duration as written (for example "1 week"). `suggested_duration_days` is the app's guess in days. |
| `confirmed` | `false` until the person confirms. Only confirmed medicines are used in the safety check. |
| `salt_name`, `half_life_hours` | The active salt and its half-life, when known. Can be `null`. |

### 9.5 The "check what was read" screen (recommended flow)
1. Upload, then poll until `reading_status` is `ready`.
2. Show the photo (`/file`) on one side and `GET /prescriptions/{id}/medicines` on the other.
3. Flagged rows (`unclear: true`): the person fixes them with `PUT /medicines/{id}?confirm=true`.
4. Missing medicine: add with `POST /prescriptions/{id}/medicines`. Wrong extra row: `DELETE /medicines/{id}`.
5. Person ticks "I checked the photo, nothing is missing" and the screen calls `POST /prescriptions/{id}/confirm` with `{"nothing_is_missing": true}`.
6. Go to the safety result screen.

## 10. Safety check

Both calls use the person's **confirmed, current** medicines, allergies, illnesses, profile and test results. They take no body.

### `GET /safety/check` (the full data, for building the screen)
| Field | Meaning |
|---|---|
| `checked` | Medicines that were checked (`medicine_id`, `name`, `salts`) |
| `not_checked` | Medicines that could not be fully checked, with a `reason` (for example no salt saved, or not in the interaction data). **Always show these.** No warning on a medicine that was not checked does not mean it is safe. |
| `allergy_warnings` | `medicine`, `salt`, `allergy`, `allergy_severity`, `match` (`same drug` or `same family`), `family`, `message` |
| `illness_warnings` | `level` (`Avoid` or `Caution`), `medicine`, `salt`, `illness`, `because_of`, `message`, `source` |
| `duplicates` | Same salt in more than one medicine: `salt`, `medicines`, `message` |
| `interactions` | Medicine with medicine, rated and overlapping in time: `severity` (`Major`, `Moderate`, `Minor`), `medicine_a`, `medicine_b`, `salt_a`, `salt_b`, `message`, `timing`, `source` |
| `unrated` | Listed in the data but with no severity given (same fields as `interactions`) |
| `separated` | Listed, but the medicines do not overlap in time (same fields) |
| `still_in_body` | Finished courses that may still be active (list of texts) |
| `conditions_counted` / `conditions_ignored` | Which illnesses were used and which were ignored (finished short-term ones) |
| `notes` | Extra lines. Show them, including the "No warning does not mean the medicines are safe" note. |

### `GET /safety/explain` (the same result in simple words, ready to show)
```json
{
  "summary": "We found 1 allergy warning(s), 1 medicine interaction(s). Please go through them with a doctor or pharmacist. 1 medicine(s) could not be fully checked.",
  "ai_status": "...",
  "findings": [
    {
      "kind": "interaction",
      "severity": "Major",
      "title": "Major interaction: Ecosprin 75 + Warf 5",
      "explanation": "Text for the person to read.",
      "explained_by_ai": false,
      "standard_message": "The app's own fixed message, same facts.",
      "source": "DDInter"
    }
  ],
  "notes": ["..."]
}
```
- `findings` are sorted, most important first. Show them in this order.
- `kind` is one of: `allergy`, `illness`, `interaction`, `duplicate`, `timing`, `not checked`.
- `severity` is text to show as a label. Values seen: `Major`, `Moderate`, `Minor`, `Not rated`, `Avoid`, `Caution`, `Check`, `Timing`, `Not checked`, and for allergies `Allergy (same drug)` or `Allergy (same family)`. Do not depend on a fixed list: show unknown values as plain text.
- `explanation` is what to show. `explained_by_ai` tells whether the AI reworded it. If the AI is not available or its text failed the app's checks, `explanation` is the same as `standard_message`. `ai_status` says what happened.
- Show `source` (for example "DDInter") under a finding when it is not `null`.
- Use `/safety/explain` for the results screen. Use `/safety/check` if you need the raw details.
- The AI explanation has a daily limit. When it is used up, you still get `findings` with the standard messages.

## 11. Suggested screen order
1. Sign up / log in
2. Profile (include pregnancy and kidney value)
3. Illnesses, allergies, test results, doctors
4. Upload a prescription, then the "check what was read" screen (section 9.5)
5. Safety result (`/safety/explain`), with the "support, not a replacement for your doctor" line
6. Current medicines (`/medicines/current`)

## 12. Coming later (not available yet)
Follow-up questions (Brick 28), brand-to-salt matching (29), safer alternatives (31), timeline and search (33), emergency card (34), delete-my-data (35). This guide will be updated as each is added.
