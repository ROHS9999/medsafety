"""Step 4: text that belongs in another box is moved out of a medicine name.

Gemini sometimes puts everything in the name: 'Tab Dolo 650 mg 1-0-1 x 5 days'. Here the strength, dose, frequency
and duration are cut out of the name and put in their own boxes.

Rules (nothing is invented):
- Only text that is already inside the name is moved. Nothing is added, guessed or expanded.
- Each piece must also be in the written line (the caller checks this with `verify`).
- A box that already has a different value is never overwritten. The text then stays in the name.
- A bare number stays in the name ('Dolo 650'), because it can be part of the brand.
- If the name would be empty, or have no letters, the original name is kept.
"""
import re
from dataclasses import dataclass, field
from typing import Callable

FIELDS = ("strength", "dose", "frequency", "duration")

NUM = r"\d+(?:\.\d+)?"
FOOD = r"(?:\(?\s*(?:after|before|with)\s+(?:food|meals?)\s*\)?|at\s+(?:night|bedtime)|empty\s+stomach)"
FREQUENCY_CORE = (
    r"(?:(?<![0-9-])\d\s*-\s*\d\s*-\s*\d(?:\s*-\s*\d)?(?![0-9-])"                              # 1-0-1, 1-1-1-1
    r"|(?<![a-z0-9])\d+\s*(?:od|bd|tds|tid|qid|hs)(?![a-z0-9])"                                # 1 OD, 2 BD
    r"|(?<![a-z0-9])(?:od|bd|bid|tds|tid|qid|qds|hs|sos|prn|stat)(?![a-z0-9])"                 # OD, BD, SOS
    r"|(?<![a-z0-9])(?:once|twice|thrice)\s+(?:a\s+)?(?:daily|day)(?![a-z0-9]))"               # twice daily
)
PATTERNS = {
    "duration": re.compile(
        r"(?<![a-z0-9])(?:x|for)\s*\d+\s*(?:days?|d|weeks?|wks?|wk|months?|mths?|mth)(?![a-z0-9])"   # x 5 days, x5d, for 5 days
        r"|(?<![a-z0-9.])\d+\s*(?:days?|weeks?|wks?|wk|months?|mths?|mth)(?![a-z0-9])", re.I),         # 5 days
    "frequency": re.compile(r"(?:" + FREQUENCY_CORE + r"(?:\s*" + FOOD + r")?|" + FOOD + r")", re.I),
    "dose": re.compile(
        r"(?<![a-z0-9.])(?:" + NUM + r"|\d+\s*/\s*\d+)\s*(?:tab(?:let)?s?|cap(?:sule)?s?|puffs?|drops?|tsp|spoons?)(?![a-z])", re.I),
    "strength": re.compile(
        r"(?<![a-z0-9.])" + NUM + r"(?:\s*/\s*" + NUM + r")?\s*(?:mg|mcg|µg|ug|g|iu|%|ml)"
        r"(?:\s*/\s*" + NUM + r"\s*(?:mg|ml|g))?(?![a-z0-9])", re.I),
}
LEADING_NUMBER = re.compile(r"^\s*\d{1,2}\s*[.)]\s+(?=[A-Za-z])")


@dataclass
class Split:
    name: str
    values: dict
    moved: list = field(default_factory=list)       # the fields that were filled from the name


def same(a: str, b: str) -> bool:
    return re.sub(r"\s+", "", a).lower() == re.sub(r"\s+", "", b).lower()


def tidy(text: str) -> str:
    text = re.sub(r"\(\s*\)", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip(" \t-\u2013\u2014,;:/()")


def split_name(name: str, current: dict, verify: Callable[[str], bool] = lambda value: True) -> Split:
    """name: what Gemini put in the name. current: the four boxes as read (None when empty).
    verify: True when a piece of text is really in the written line."""
    original = name
    text = LEADING_NUMBER.sub("", name)
    values = {key: current.get(key) for key in FIELDS}
    moved = []
    for key in ("duration", "frequency", "dose", "strength"):
        for match in PATTERNS[key].finditer(text):
            if key == "frequency" and match.start() == 0:
                continue                                  # a name never starts with its own frequency
            found = " ".join(match.group(0).split()).strip("() ")
            if not found or not verify(found):
                continue
            existing = values[key]
            if existing is not None and not same(existing, found):
                continue                                  # a different value is already there: leave it alone
            if existing is None:
                values[key] = found
                moved.append(key)
            text = text[:match.start()] + " " + text[match.end():]
            break
    cleaned = tidy(text)
    if not cleaned or not re.search(r"[A-Za-z]", cleaned):
        return Split(name=original, values={key: current.get(key) for key in FIELDS})
    return Split(name=cleaned, values=values, moved=moved)
