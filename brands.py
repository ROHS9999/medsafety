"""Brand to salt matching (Brick 29).

'Tab. Dolo 650' -> Paracetamol. The brand table is knowledge/brand_salts.csv (columns: brand, salt, source).
Your data friend can open it in Excel and add rows. For a combination use +, for example: Amoxicillin + Clavulanic acid.

Three kinds of match:
  brand    the name is in the brand table (after cleaning)             -> saved automatically
  generic  the name is already a known salt name, like 'Metformin 500' -> saved automatically
  close    a misspelling that is very near a known name                -> only SUGGESTED, never saved by us.
           A wrong salt would give a wrong safety result, so the patient must confirm a guess.
"""
import csv
import re
from dataclasses import dataclass
from difflib import SequenceMatcher, get_close_matches
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from knowledge import default_knowledge
from safety import clean, known_names, split_salts

BRAND_FILE = Path(__file__).parent / "knowledge" / "brand_salts.csv"

# Words that only say what form the medicine is in. They are not part of the brand.
FORM_WORDS = {
    "tab", "tabs", "tablet", "tablets", "cap", "caps", "capsule", "capsules", "syp", "syr", "syrup",
    "susp", "suspension", "inj", "injection", "drop", "drops", "oint", "ointment", "cream", "gel",
    "lotion", "sachet", "powder", "spray", "t", "c",
}
CLOSE_CUTOFF = 0.85       # how alike two spellings must be (0 to 1). Design choice - raise it to be stricter.
MIN_CLOSE_LENGTH = 4      # very short names are never guessed


UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:mg|mcg|g|ml|iu|%)(?![a-z])")


def normalize(name: str) -> str:
    """'Tab. Dolo-650 mg' -> 'dolo 650'. The number stays, because it can be part of the brand ('Dolo 650')."""
    text = UNIT.sub(r"\1", name.lower())                                # '650 mg' -> '650'
    text = re.sub(r"[^a-z0-9+]+", " ", text)                           # punctuation becomes a space
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)      # 'dolo650' -> 'dolo 650'
    words = text.split()
    while words and words[0] in FORM_WORDS:
        words.pop(0)
    while words and words[-1] in FORM_WORDS:
        words.pop()
    return " ".join(words)


def candidates(name: str) -> list:
    """The cleaned name, then the same without a trailing strength number ('dolo 650' -> 'dolo')."""
    full = normalize(name)
    words = full.split()
    while words and words[-1].isdigit():
        words.pop()
    short = " ".join(words)
    return [full] + ([short] if short and short != full else [])


@dataclass
class BrandTable:
    salts: dict            # cleaned brand -> salt text, exactly as written in the file
    brands: dict           # cleaned brand -> brand as written in the file


def load_brands(path=None) -> BrandTable:
    path = Path(path) if path else BRAND_FILE
    salts, brands = {}, {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            brand = (row.get("brand") or "").strip()
            salt = (row.get("salt") or "").strip()
            key = normalize(brand)
            if not key or not split_salts(salt):
                raise ValueError(f"brand_salts.csv row {number}: needs a brand and a salt")
            if key in salts and clean(salts[key]) != clean(salt):
                raise ValueError(f"brand_salts.csv row {number}: '{brand}' already has a different salt ('{salts[key]}')")
            salts.setdefault(key, salt)
            brands.setdefault(key, brand)
    return BrandTable(salts=salts, brands=brands)


@lru_cache(maxsize=1)
def default_brands() -> BrandTable:
    return load_brands()


class BrandMatch(BaseModel):
    salt: str              # what to save as the salt
    matched_as: str        # the brand or salt name we matched it to
    how: str               # 'brand', 'generic' or 'close'
    score: float           # 1.0 for brand and generic, less for close


class BrandLookup(BaseModel):
    name: str
    match: Optional[BrandMatch] = None


class Matcher:
    def __init__(self, table: BrandTable, generics: set):
        self.table, self.generics = table, generics

    def exact(self, name: str) -> Optional[BrandMatch]:
        for text in candidates(name):
            if text in self.table.salts:
                return BrandMatch(salt=self.table.salts[text], matched_as=self.table.brands[text], how="brand", score=1.0)
        for text in candidates(name):
            parts = [re.sub(r"\b\d+\b", " ", part) for part in split_salts(text)]       # drop strengths: 'ibuprofen 400'
            parts = [" ".join(part.split()) for part in parts if part.strip()]
            if parts and all(part in self.generics for part in parts):     # every part is a known salt name
                return BrandMatch(salt=" + ".join(part.capitalize() for part in parts), matched_as=text,
                                  how="generic", score=1.0)
        return None

    def close(self, name: str) -> Optional[BrandMatch]:
        text = candidates(name)[-1]
        if len(text) < MIN_CLOSE_LENGTH:
            return None
        pool = list(self.table.salts) + [g for g in self.generics if g not in self.table.salts]
        best = get_close_matches(text, pool, n=1, cutoff=CLOSE_CUTOFF)
        if not best:
            return None
        found = best[0]
        score = round(SequenceMatcher(None, text, found).ratio(), 2)
        if found in self.table.salts:
            return BrandMatch(salt=self.table.salts[found], matched_as=self.table.brands[found], how="close", score=score)
        return BrandMatch(salt=found.capitalize(), matched_as=found, how="close", score=score)

    def find(self, name: str) -> Optional[BrandMatch]:
        """The best match, including a 'close' guess. For suggestions only."""
        return self.exact(name) or self.close(name)

    def exact_salt(self, name: str) -> Optional[str]:
        """The salt we are allowed to save without asking: only brand and generic matches."""
        match = self.exact(name)
        return match.salt if match else None


def generic_names(db: Session) -> set:
    """Every salt name we know of: the interaction data, the rule tables and the brand table."""
    knowledge = default_knowledge()
    names = set(known_names(db))
    names |= set(knowledge.half_lives)
    for family in knowledge.allergy_families:
        names |= set(family["members"]) | set(family["aliases"]) | {family["name"]}
    for rule in knowledge.illness_rules:
        names |= set(rule["drugs"])
    for salt in default_brands().salts.values():
        names |= set(split_salts(salt))
    return {name for name in names if name}


def matcher_for(db: Session) -> Matcher:
    return Matcher(default_brands(), generic_names(db))
