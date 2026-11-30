import sys
import time
from pathlib import Path
from typing import Optional

from google import genai
from google.genai import errors, types
from pydantic import BaseModel

from config import GEMINI_API_KEY, GEMINI_MODEL

MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".pdf": "application/pdf",
}
MAX_BYTES = 10 * 1024 * 1024
TIMEOUT_SECONDS = 180          # how long we wait for Google's answer
MAX_TRIES = 3                  # if Google is busy or slow, try up to 3 times
RETRY_CODES = (429, 500, 503, 504)

PROMPT = """You are reading a photo of a medical prescription.
Copy ONLY what is written on the paper. Never add, correct, expand or guess anything.

Rules:
- Do not write generic or salt names unless they are written on the paper.
- Do not write any dose, strength or duration that is not written on the paper.
- For each medicine, written_text is the exact words of that line, as written.
- name, strength, dose, frequency and duration are copied exactly as written
  (for example "1 OD 9 AM" or "x 1 mth"). Use null for anything that is not written.
- List EVERY medicine line on the page, in order. Never skip a line and never stop early.
- First count the medicine lines on the page and put that number in medicine_lines_on_page.
  Then list exactly that many medicines.
- A pattern like 1-0-1 or 1-1-1 is the frequency. Put it in frequency, not in dose.
- If any part of a medicine line is hard to read, set unclear to true and use null
  for the part you cannot read. Do not guess.
- Copy the date digit by digit, with every slash and the full year. Never shorten it.
  If it could be read two ways, copy it as written and do not choose.
- Ignore the patient's name, age, vitals and complaints. Do not return them.
- Copy dosage_form, active_ingredients, route, start_date, end_date and instructions ONLY when explicitly written on THAT medicine line. Use null otherwise.
- Keep PO in route and the numeric quantity in dose: "1 PO OD" means dose "1", route "PO", frequency "OD". Do not add tablet unless written.
- Never use the page header date as a medicine start_date. Never copy dates or duration between medicine lines.
- Use uncertain_fields to name fields whose handwriting is unclear (name, strength, dose, frequency, duration, dosage_form, active_ingredients, route, start_date, end_date, instructions). Keep unclear true and null for unreadable fields.
- Do not convert months into a guessed number of days. Do not invent clock times for OD/BD/TDS/QID.
- If there are no medicines, return an empty list."""


# What the AI must return. No default values here, on purpose, so that
# Gemini always has to fill in every field (null when nothing is written).
class ReadMedicine(BaseModel):
    written_text: str
    name: str
    strength: Optional[str]
    dose: Optional[str]
    frequency: Optional[str]
    duration: Optional[str]
    unclear: bool
    dosage_form: Optional[str] = None
    active_ingredients: Optional[str] = None
    route: Optional[str] = None
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    instructions: Optional[str] = None
    uncertain_fields: list[str] = []


class PrescriptionRead(BaseModel):
    extraction_version: Optional[str] = None
    prescription_date: Optional[str]
    doctor_name: Optional[str]
    medicine_lines_on_page: Optional[int]
    medicines: list[ReadMedicine]


def ask_gemini(client, data: bytes, mime_type: str):
    """Ask Gemini. If Google is busy or slow, wait a little and try again."""
    for attempt in range(1, MAX_TRIES + 1):
        try:
            return client.models.generate_content(
                model=GEMINI_MODEL,
                contents=[types.Part.from_bytes(data=data, mime_type=mime_type), PROMPT],
                config=types.GenerateContentConfig(
                    temperature=0,
                    response_mime_type="application/json",
                    response_schema=PrescriptionRead,
                ),
            )
        except errors.APIError as error:
            if error.code not in RETRY_CODES or attempt == MAX_TRIES:
                raise
            wait = 5 * attempt
            print(f"Google said {error.code}. Trying again in {wait} seconds ({attempt}/{MAX_TRIES - 1})...")
            time.sleep(wait)


def read_prescription(image_path, client=None) -> PrescriptionRead:
    path = Path(image_path)
    if not path.is_file():
        raise ValueError(f"File not found: {path}")
    mime_type = MIME_TYPES.get(path.suffix.lower())
    if mime_type is None:
        raise ValueError("Use a JPG, PNG or PDF file")
    data = path.read_bytes()
    if len(data) > MAX_BYTES:
        raise ValueError("File is larger than 10 MB")

    if client is None:
        if not GEMINI_API_KEY:
            raise RuntimeError("No key found. Check the .env file.")
        client = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=types.HttpOptions(timeout=TIMEOUT_SECONDS * 1000),
        )

    response = ask_gemini(client, data, mime_type)
    if not response.text:
        raise RuntimeError("Gemini sent back nothing. Try again, or try a clearer photo.")
    result = PrescriptionRead.model_validate_json(response.text)
    result.extraction_version = "smart-v1"
    return result


def show(result: PrescriptionRead) -> None:
    print("Date (as written):", result.prescription_date or "-")
    print("Doctor:", result.doctor_name or "-")
    print("Medicine lines the AI counted on the page:", result.medicine_lines_on_page if result.medicine_lines_on_page is not None else "-")
    print()
    if not result.medicines:
        print("No medicines found.")
        return
    for number, med in enumerate(result.medicines, start=1):
        flag = "   <-- UNCLEAR, ask the person" if med.unclear else ""
        print(f"{number}. {med.name}{flag}")
        print(f"   written as : {med.written_text}")
        print(f"   strength   : {med.strength or '-'}")
        print(f"   dose       : {med.dose or '-'}")
        print(f"   frequency  : {med.frequency or '-'}")
        print(f"   duration   : {med.duration or '-'}")
        print()


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python reader.py samples\\your-photo.jpg")
    started = time.time()
    try:
        result = read_prescription(sys.argv[1])
    except Exception as error:
        raise SystemExit(f"Could not read the prescription: {error}")
    show(result)
    print(f"(Read in {time.time() - started:.1f} seconds)")


if __name__ == "__main__":
    main()
