"""Conservative arithmetic parser for recorded schedules; no clinical limits or brand inference.

Dash patterns contain ABSOLUTE dosage-unit quantities, never multipliers of dose.
A separately recorded dose must agree with every nonzero pattern entry.
"""
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from reminders import parse_frequency
from safety import ALIASES, SALT_WORDS, clean, spellings

NUMBER = r"(?:\d+(?:\.\d+)?|\.\d+)"
MASS = r"(?:mg|mcg|ug|μg|µg|g)"
UNIT = r"(?:tablets?|tabs?|capsules?|caps?|ml)"
MASS_TO_MG = {"mg": Decimal(1), "g": Decimal(1000), "mcg": Decimal("0.001"),
              "ug": Decimal("0.001"), "μg": Decimal("0.001"), "µg": Decimal("0.001")}


class ParseIssue(ValueError):
    """A patient-readable missing, unsupported or conflicting detail."""


def number(text):
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise ParseIssue("A recorded number could not be read.") from None
    # Technical bounds only, never medical limits.
    if not value.is_finite() or value <= 0 or value > Decimal("1e12"):
        raise ParseIssue("A recorded quantity is outside the supported numeric format.")
    return value


def unit_name(text):
    text = text.lower()
    return "tablet" if text.startswith("tab") else "capsule" if text.startswith("cap") else "mL"


def ingredient_key(text):
    """Reuse Part 3 spelling/salt handling, close its supported alias links both ways.

    Name equivalence is for grouping only. It does not convert salt mass to active-moiety mass.
    """
    forms = spellings(text)
    while True:
        previous = set(forms)
        for source, targets in ALIASES.items():
            family = {source, *targets}
            if forms & family:
                forms |= family
        if forms == previous:
            break
    for preferred in ("paracetamol", "furosemide"):
        if preferred in forms:
            return preferred
    return min(forms) if forms else clean(text)


def mass_basis(text):
    """Keep explicit chemical salt forms separate for arithmetic (no molecular-weight inference)."""
    forms = set(re.findall(r"[a-z]+", text.lower())) & SALT_WORDS
    return tuple(sorted({"hydrochloride" if x == "hcl" else "sulfate" if x == "sulphate" else x for x in forms}))


@dataclass(frozen=True)
class Strength:
    amount: Decimal
    unit: str
    denominator: Decimal
    denominator_unit: str  # tablet / capsule / mL / dosage_unit

    @property
    def mg_per_unit(self):
        return self.amount * MASS_TO_MG[self.unit] / self.denominator


def parse_strength(text):
    if not (text or "").strip():
        raise ParseIssue("Strength is missing. Copy it from the medicine label.")
    match = re.fullmatch(rf"\s*({NUMBER})\s*({MASS})(?:\s*/\s*({NUMBER})?\s*({UNIT}))?\s*", text, re.I)
    if not match:
        raise ParseIssue("Strength is unsupported or ambiguous. Use a mass such as 250 mg/tablet or 125 mg/5 mL.")
    amount, mass, denominator, unit = match.groups()
    return Strength(number(amount), mass.lower(), number(denominator) if denominator else Decimal(1),
                    unit_name(unit) if unit else "dosage_unit")


def parse_dose(text):
    if not (text or "").strip():
        raise ParseIssue("Dose quantity is missing; one tablet is never assumed.")
    normal = re.sub(r"^\s*half\b", "0.5", text, flags=re.I)
    match = re.fullmatch(rf"\s*({NUMBER})\s*({UNIT})\s*", normal, re.I)
    if not match:
        raise ParseIssue("Dose is unsupported or ambiguous. Record a quantity and unit, such as 1 tablet or 5 mL.")
    return number(match[1]), unit_name(match[2])


@dataclass(frozen=True)
class Frequency:
    administrations: int
    quantities: tuple = ()


def parse_exposure_frequency(text):
    value = " ".join((text or "").lower().translate(str.maketrans("–—−", "---")).split())
    if not value:
        raise ParseIssue("Frequency is missing.")
    if re.search(r"\b(?:sos|prn|as needed|if needed|when required|when needed)\b", value):
        raise ParseIssue("As-needed (PRN/SOS) medicine has no fixed scheduled daily amount.")
    # Match the reminder parser's supported meal suffix BEFORE parsing quantities.
    # Otherwise '2-0-2 after food' could fall through to its administration-only count.
    value = re.sub(r"\s+(?:after|before|with)\s+(?:food|meals?|breakfast|dinner)$", "", value)
    pattern = re.fullmatch(r"(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)-(\d+(?:\.\d+)?)(?:-(\d+(?:\.\d+)?))?", re.sub(r"\s*-\s*", "-", value))
    if pattern:
        quantities = tuple(Decimal(x) for x in pattern.groups() if x is not None)
        if not any(quantities) or any(x > Decimal("1e12") for x in quantities):
            raise ParseIssue("The quantity pattern is empty or outside the supported numeric format.")
        return Frequency(sum(x > 0 for x in quantities), quantities)
    # Explicit agreement between the words and abbreviation is required.
    dual = re.fullmatch(r"(once daily|twice daily|three times daily|four times daily)\s*\((od|bd|tds|qid)\)", value)
    if dual:
        left, right = parse_frequency(dual[1]), parse_frequency(dual[2])
        if left.times_per_day != right.times_per_day:
            raise ParseIssue("Frequency words and abbreviation contradict each other.")
        return Frequency(left.times_per_day)
    if re.match(r"\d+\s+", value):
        raise ParseIssue("A quantity embedded in frequency is ambiguous. Record dose quantity and frequency separately.")
    info = parse_frequency(value)
    if not info.understood or not info.times_per_day or info.as_needed:
        raise ParseIssue("Frequency is unsupported or ambiguous; no daily count was guessed.")
    return Frequency(info.times_per_day)


def daily_amount(strength, dose, frequency):
    quantity, unit = dose
    if strength.denominator_unit == "dosage_unit":
        if unit == "mL":
            raise ParseIssue("Liquid strength needs an explicit concentration, such as 125 mg/5 mL.")
    elif strength.denominator_unit != unit:
        raise ParseIssue("Strength and dose units conflict (for example tablet versus capsule or mL).")
    if frequency.quantities:
        if unit == "mL":
            raise ParseIssue("A dash quantity pattern for a liquid is ambiguous; record an explicit daily frequency.")
        if any(x and x != quantity for x in frequency.quantities):
            raise ParseIssue("Dose quantity and dash-pattern quantities disagree. Clarify the recorded instructions.")
        daily_units = sum(frequency.quantities)
    else:
        daily_units = quantity * frequency.administrations
    return strength.mg_per_unit * daily_units


def component_strengths(text, ingredients):
    """Single ingredient: bare strength. Combination: explicit labelled strengths only.

    Supported: 'DrugX: 250 mg/tablet + DrugY: 125 mg/tablet'. Unlabelled positional
    strengths are never assigned by list order. Return issues per ingredient.
    """
    keys = {ingredient_key(name) for name in ingredients}
    if len(keys) == 1 and len(ingredients) == 1:
        try:
            return {ingredient_key(ingredients[0]): parse_strength(text)}, {}
        except ParseIssue as issue:
            return {}, {ingredient_key(ingredients[0]): str(issue)}
    found, issues = {}, {}
    for segment in re.split(r"\s*[+;]\s*", text or ""):
        match = re.fullmatch(r"\s*([^:]+?)\s*:\s*(.+)\s*", segment)
        if not match or ingredient_key(match[1]) not in keys:
            message = "Combination strength needs an explicit ingredient label for every amount (Ingredient: strength)."
            return {}, {key: message for key in keys}
        key = ingredient_key(match[1])
        original = next(name for name in ingredients if ingredient_key(name) == key)
        if mass_basis(original) != mass_basis(match[1]):
            issues[key] = "Ingredient strength label and saved ingredient use different chemical salt forms. Clarify the mass basis."
        elif key in found or key in issues:
            issues[key] = "More than one strength was recorded for this ingredient. Clarify the combination label."
            found.pop(key, None)
        else:
            try:
                found[key] = parse_strength(match[2])
            except ParseIssue as issue:
                issues[key] = str(issue)
    for key in keys - found.keys() - issues.keys():
        issues[key] = "This combination ingredient has no explicitly labelled strength."
    return found, issues
