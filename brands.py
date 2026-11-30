"""Brand to salt matching (Brick 29).

'Tab. Dolo 650' -> Paracetamol. The brand table is knowledge/brand_salts.csv (columns: brand, salt, source).
Your data friend can open it in Excel and add rows. For a combination use +, for example: Amoxicillin + Clavulanic acid.

Three kinds of match:
  brand    the name is in the brand table (after cleaning)             -> saved automatically
           A name written without a strength ('Pantocid') also counts, but ONLY when every strength of that
           brand in the table has the same salt. If the family disagrees, there is no match.
  generic  the name is already a known salt name, like 'Metformin 500' -> saved automatically
  close    a misspelling that is very near a known name                -> only SUGGESTED, never saved by us.
           A wrong salt would give a wrong safety result, so the patient must confirm a guess.

Every brand row has a source. A row is VERIFIED only when its source starts with 'verified' and names at least one
manufacturer or official page (OFFICIAL_DOMAINS). Retailer pages alone (1mg, PharmEasy, ...) leave a row as a DRAFT:
it is still offered, but the screen says it is unverified and the person must check it against the pack.
A brand name shared by products with different salts is AMBIGUOUS: it is never matched or guessed.
"""
import csv
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher, get_close_matches
from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from ingredient_state import BRAND_DRAFT, BRAND_VERIFIED, GENERIC
from knowledge import default_knowledge
from safety import clean, known_names, split_salts

BRAND_FILE = Path(__file__).parent / "knowledge" / "brand_salts.csv"

# Words that only say what form the medicine is in. They are not part of the brand.
FORM_WORDS = {
    "tab", "tabs", "tablet", "tablets", "cap", "caps", "capsule", "capsules", "syp", "syr", "syrup",
    "susp", "suspension", "inj", "injection", "drop", "drops", "oint", "ointment", "cream", "gel",
    "lotion", "sachet", "powder", "spray",
    "caplet", "caplets", "film", "coated", "chewable", "dispersible", "softgel", "ampoule", "vial",
}
# 'T.' and 'C.' are prescription shorthand for tablet and capsule, but ONLY with the dot. A bare 'T' or 'C' can be part
# of a brand ('T Bact' is mupirocin, not a product called 'Bact'), so it is never cut off.
DOTTED_FORM = re.compile(r"^\s*(?:t|c|tab|cap|inj|syp|syr)\s*\.\s*", re.IGNORECASE)

# Websites a verified row may cite: manufacturers and official regulators or labels. Shops and aggregators
# (1mg, PharmEasy, Netmeds, Practo, Apollo, MedPlus, ...) are NOT on this list.
OFFICIAL_DOMAINS = (
    "cdsco.gov.in", "nlm.nih.gov", "fda.gov", "ema.europa.eu", "medicines.org.uk", "who.int",
    "pfizer.com", "torrentpharma.com", "cipla.com", "sunpharma.com", "mankindpharma.com", "microlabsltd.com",
    "alkem.com", "zyduslife.com", "zyduslifesciences.com", "lupin.com", "drreddys.com", "glenmarkpharma.com",
    "abbott.com", "abbott.co.in", "gsk.com", "novartis.com", "sanofi.in", "sanofi.com", "intaspharma.com",
    "macleodspharma.com", "emcure.com", "eris.co.in", "unichemlabs.com", "ajantapharma.com", "wockhardt.com",
    "bayer.com", "msd.com", "astrazeneca.com", "boehringer-ingelheim.com",
)
URL = re.compile(r"https?://([^/\s;,]+)", re.IGNORECASE)


def is_official_source(source: str) -> bool:
    """True when the source says 'verified' and cites at least one manufacturer or official page."""
    if not (source or "").strip().lower().startswith("verified"):
        return False
    for host in URL.findall(source):
        host = host.lower().removeprefix("www.")
        if any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_DOMAINS):
            return True
    return False


CLOSE_CUTOFF = 0.85       # how alike two spellings must be (0 to 1). Design choice - raise it to be stricter.
MIN_CLOSE_LENGTH = 4      # very short names are never guessed


UNIT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:mg|mgs|mcg|μg|ug|gm|gms|g|ml|iu|units?|%)(?![a-z])")
PLUS_BETWEEN_NUMBERS = re.compile(r"(?<=\d)\s*\+\s*(?=\d)")             # '500 + 125' is two strengths, not a name


def normalize(name: str) -> str:
    """'Tab. Dolo-650 mg' -> 'dolo 650'. The number stays, because it can be part of the brand ('Dolo 650')."""
    text = unicodedata.normalize("NFKC", name).lower()                  # full-width letters, 'µg' and the like
    text = DOTTED_FORM.sub("", text)                                    # 'T. Dolo' -> 'Dolo', but 'T Bact' stays
    text = UNIT.sub(r"\1", text)                                        # '650 mg' -> '650'
    text = PLUS_BETWEEN_NUMBERS.sub(" ", text)                          # '500 mg + 125 mg' -> '500 125'
    text = re.sub(r"[^a-z0-9+]+", " ", text)                           # punctuation becomes a space
    text = re.sub(r"(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])", " ", text)      # 'dolo650' -> 'dolo 650'
    words = text.split()
    while words and words[0] in FORM_WORDS:
        words.pop(0)
    while words and words[-1] in FORM_WORDS:
        words.pop()
    return " ".join(words)


def stem_of(key: str) -> str:
    """'pantocid 40' -> 'pantocid'. Only trailing strength numbers go; 'pantocid dsr 40' -> 'pantocid dsr'."""
    words = key.split()
    while len(words) > 1 and words[-1].isdigit():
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
    stems: dict = field(default_factory=dict)         # brand without strength -> salt, only if all its strengths agree
    stem_brands: dict = field(default_factory=dict)   # the same stems -> one brand as written in the file
    ambiguous: set = field(default_factory=set)       # stems whose strengths disagree: never matched without a strength
    sources: dict = field(default_factory=dict)       # cleaned brand -> source text from the file
    official: dict = field(default_factory=dict)      # cleaned brand -> True when the source is a manufacturer/official page
    families: dict = field(default_factory=dict)      # stem -> the cleaned brands that share it
    stem_sources: dict = field(default_factory=dict)  # stem -> source text (of its first row)
    stem_official: dict = field(default_factory=dict) # stem -> True only when EVERY row of the family is verified


def load_brands(path=None) -> BrandTable:
    path = Path(path) if path else BRAND_FILE
    salts, brands, sources = {}, {}, {}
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
            source = (row.get("source") or "").strip()
            if key not in sources or (not is_official_source(sources[key]) and is_official_source(source)):
                sources[key] = source                              # a duplicate row never hides an official source
    official = {key: is_official_source(source) for key, source in sources.items()}
    families = {}
    for key in salts:
        families.setdefault(stem_of(key), []).append(key)
    stems, stem_brands, ambiguous, stem_sources, stem_official = {}, {}, set(), {}, {}
    for stem, keys in families.items():
        if len({frozenset(split_salts(salts[key])) for key in keys}) == 1:
            stems[stem], stem_brands[stem] = salts[keys[0]], brands[keys[0]]
            stem_sources[stem] = sources[keys[0]]
            stem_official[stem] = all(official[key] for key in keys)
        else:
            ambiguous.add(stem)
    return BrandTable(salts=salts, brands=brands, stems=stems, stem_brands=stem_brands, ambiguous=ambiguous,
                      sources=sources, official=official, families=families, stem_sources=stem_sources,
                      stem_official=stem_official)


@lru_cache(maxsize=1)
def default_brands() -> BrandTable:
    return load_brands()


class BrandMatch(BaseModel):
    salt: str              # what to save as the salt
    matched_as: str        # the brand or salt name we matched it to
    how: str               # 'brand', 'generic' or 'close'
    score: float           # 1.0 for brand and generic, less for close
    verified: bool = False             # True only for a manufacturer/official source, or a name that is itself an ingredient
    source: Optional[str] = None       # where the mapping comes from (the file's source column)
    salt_source: Optional[str] = None  # what to store in medicines.salt_source if this match is saved


class BrandLookup(BaseModel):
    name: str
    match: Optional[BrandMatch] = None
    ambiguous_salts: list[str] = []    # several products share this name with different salts: the person must choose
    product_evidence: Optional[dict] = None
    status: Optional[str] = None
    verification_category: Optional[str] = None


class Matcher:
    def __init__(self, table: BrandTable, generics: set):
        self.table, self.generics = table, generics

    def exact(self, name: str) -> Optional[BrandMatch]:
        for text in candidates(name):
            if text in self.table.salts:
                return self._brand(text, stem=False)
        for text in candidates(name):
            parts = [re.sub(r"\b\d+\b", " ", part) for part in split_salts(text)]       # drop strengths: 'ibuprofen 400'
            parts = [" ".join(part.split()) for part in parts if part.strip()]
            if parts and all(part in self.generics for part in parts):     # every part is a known salt name
                return BrandMatch(salt=" + ".join(part.capitalize() for part in parts), matched_as=text,
                                  how="generic", score=1.0, verified=True,
                                  source="The name on the prescription is itself an ingredient name", salt_source=GENERIC)
        stem = candidates(name)[-1]                                       # no strength, or a strength we do not list
        if stem in self.table.stems:
            return self._brand(stem, stem=True)
        return None

    def _brand(self, key: str, stem: bool) -> BrandMatch:
        table = self.table
        salt, matched = (table.stems[key], table.stem_brands[key]) if stem else (table.salts[key], table.brands[key])
        source = table.stem_sources[key] if stem else table.sources.get(key, "")
        verified = table.stem_official[key] if stem else table.official.get(key, False)
        return BrandMatch(salt=salt, matched_as=matched, how="brand", score=1.0, verified=verified,
                          source=source or None, salt_source=BRAND_VERIFIED if verified else BRAND_DRAFT)

    def ambiguous_salts(self, name: str) -> list:
        """The different salts behind a brand name that has several strengths or variants that disagree. [] if none.
        Such a name is never matched without a strength, and never guessed."""
        stem = candidates(name)[-1]
        if stem in self.table.ambiguous:
            keys = self.table.families.get(stem, [])
            return sorted({self.table.salts[key] for key in keys})
        return []

    def close(self, name: str) -> Optional[BrandMatch]:
        text = candidates(name)[-1]
        if len(text) < MIN_CLOSE_LENGTH:
            return None
        table = self.table
        pool = list(table.salts) + [s for s in table.stems if s not in table.salts]
        pool += [g for g in self.generics if g not in table.salts and g not in table.stems]
        for found in get_close_matches(text, pool, n=5, cutoff=CLOSE_CUTOFF):
            is_brand = found in table.salts or found in table.stems
            if is_brand and text != found and text.split()[0] == found.split()[0]:
                continue           # same brand name, different variant ('Zerodol SP' vs 'Zerodol P'): never guess
            score = round(SequenceMatcher(None, text, found).ratio(), 2)
            if found in table.salts:
                return BrandMatch(salt=table.salts[found], matched_as=table.brands[found], how="close", score=score)
            if found in table.stems:
                return BrandMatch(salt=table.stems[found], matched_as=table.stem_brands[found], how="close", score=score)
            return BrandMatch(salt=found.capitalize(), matched_as=found, how="close", score=score)
        return None

    def find(self, name: str) -> Optional[BrandMatch]:
        """The best match, including a 'close' guess. For suggestions only."""
        return self.exact(name) or self.close(name)

    def identify(self, name: Optional[str]) -> tuple:
        """(salt, salt_source) for a sure match, else (None, None). This is what gets saved automatically."""
        match = self.exact(name) if name else None
        return (match.salt, match.salt_source) if match else (None, None)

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
