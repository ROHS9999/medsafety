"""Scheduled daily ingredient arithmetic, separate from washout and reported Taken events.

No threshold rules are shipped. A complete calculation is never a safety verdict.
"""
from datetime import date
from decimal import Decimal
from typing import Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import ingredient_state
import medstate
import models
from exposure_parser import (ParseIssue, component_strengths, daily_amount, ingredient_key,
                             mass_basis, parse_dose, parse_exposure_frequency)
from safety import split_salts

LABEL = "Scheduled daily ingredient exposure based on recorded medicine details."
THRESHOLD_MESSAGE = "Threshold assessment unavailable — no validated, applicable clinical reference."
STATUS = Literal["complete", "partial", "cannot_calculate"]


class ThresholdAssessment(BaseModel):
    status: Literal["unavailable"] = "unavailable"
    message: str = THRESHOLD_MESSAGE
    clinical_references: list[str] = Field(default_factory=list)


class Contribution(BaseModel):
    medicine_id: int
    prescription_id: Optional[int]
    medicine_name: str
    ingredient_as_recorded: str
    ingredient_source: Optional[str]
    ingredient_status: str
    ingredient_label: str
    manual_entry: bool
    recorded_strength: Optional[str]
    recorded_dose: Optional[str]
    recorded_frequency: Optional[str]
    strength_amount: Optional[Decimal] = None
    strength_unit: Optional[str] = None
    strength_per_quantity: Optional[Decimal] = None
    strength_per_unit: Optional[str] = None
    dose_quantity: Optional[Decimal] = None
    dose_unit: Optional[str] = None
    administrations_per_day: Optional[int] = None
    quantity_pattern: list[Decimal] = Field(default_factory=list)
    scheduled_daily_mg: Optional[Decimal] = None
    status: Literal["calculated", "cannot_calculate"] = "cannot_calculate"
    missing_information: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class IngredientExposure(BaseModel):
    ingredient: str
    recorded_names: list[str]
    duplicate_ingredient: bool
    medicines: list[Contribution]
    status: STATUS
    # subtotal is the sum of calculable contributions. total is populated only when complete.
    subtotal_mg_per_day: Optional[Decimal]
    total_mg_per_day: Optional[Decimal]
    calculated_medicines: int
    uncalculated_medicine_ids: list[int]
    missing_information: list[str]
    limitations: list[str]
    threshold: ThresholdAssessment = Field(default_factory=ThresholdAssessment)


class UnassessedMedicine(BaseModel):
    medicine_id: int
    prescription_id: Optional[int]
    medicine_name: str
    reason: str


class DailyExposureReport(BaseModel):
    assessment_date: date
    label: str = LABEL
    status: STATUS
    active_medicine_count: int
    ingredients: list[IngredientExposure]
    unassessed_medicines: list[UnassessedMedicine]
    threshold: ThresholdAssessment = Field(default_factory=ThresholdAssessment)
    limitations: list[str]


def _contribution(medicine, name, strength, strength_issue):
    code, label = ingredient_state.status_of(medicine.salt_name, medicine.salt_source)
    item = Contribution(medicine_id=medicine.id, prescription_id=medicine.prescription_id,
                        medicine_name=medicine.name, ingredient_as_recorded=name,
                        ingredient_source=medicine.salt_source, ingredient_status=code, ingredient_label=label,
                        manual_entry=bool(medicine.manual_entry), recorded_strength=medicine.strength,
                        recorded_dose=medicine.dose, recorded_frequency=medicine.frequency)
    if code not in {"verified", "patient_confirmed"}:
        item.missing_information.append("Confirm the ingredient against the pack. Its identity is unverified; no amount was assigned to it.")
    if medicine.unclear:
        item.missing_information.append("The medicine details are still marked unclear. Review them first.")
    if medicine.start_date and medicine.end_date and medicine.duration_days and not medicine.stopped_on:
        if (medicine.end_date - medicine.start_date).days + 1 != medicine.duration_days:
            item.missing_information.append("Duration and course dates disagree. Confirm the intended course.")
    if strength_issue:
        item.missing_information.append(strength_issue)
    if strength:
        item.strength_amount, item.strength_unit = strength.amount, strength.unit
        item.strength_per_quantity, item.strength_per_unit = strength.denominator, strength.denominator_unit
    dose = frequency = None
    try:
        dose = parse_dose(medicine.dose)
        item.dose_quantity, item.dose_unit = dose
    except ParseIssue as issue:
        item.missing_information.append(str(issue))
    try:
        frequency = parse_exposure_frequency(medicine.frequency)
        item.administrations_per_day = frequency.administrations
        item.quantity_pattern = list(frequency.quantities)
    except ParseIssue as issue:
        item.missing_information.append(str(issue))
    if strength and dose and frequency:
        try:
            amount = daily_amount(strength, dose, frequency)
            if not item.missing_information:
                item.scheduled_daily_mg, item.status = amount, "calculated"
        except ParseIssue as issue:
            item.missing_information.append(str(issue))
    if strength and strength.denominator_unit == "dosage_unit":
        item.limitations.append("The recorded mass strength is interpreted per explicitly recorded tablet/capsule; this product strength has not been independently verified.")
    if not medicine.start_date:
        item.limitations.append("No start date is recorded. Included under the existing active-medicine state rules.")
    item.limitations.append("Calculated from recorded instructions, not proof of the amount swallowed.")
    return item


def build_daily_exposure(db: Session, user_id: int, on_date: Optional[date] = None) -> DailyExposureReport:
    day = on_date or date.today()
    rows = db.query(models.Medicine).filter_by(user_id=user_id, confirmed=True).order_by(models.Medicine.id).all()
    medicines = [m for m in rows if medstate.is_active(m, day) and (m.start_date is None or m.start_date <= day)]
    groups, unassessed = {}, []
    for m in medicines:
        names = split_salts(m.salt_name or "")
        if not names:
            unassessed.append(UnassessedMedicine(medicine_id=m.id, prescription_id=m.prescription_id,
                                                 medicine_name=m.name, reason="Active ingredient is missing; this medicine is unassessed."))
            continue
        from product_lookup import exposure_strength
        strengths, problems = component_strengths(exposure_strength(m), names)
        keys = [ingredient_key(name) for name in names]
        for key in set(keys):
            if keys.count(key) > 1:
                strengths.pop(key, None)
                problems[key] = "The same ingredient appears more than once within this product. Clarify its composition."
        for name in dict.fromkeys(names):
            key = ingredient_key(name)
            # A single contribution per medicine/normalised ingredient.
            group = groups.setdefault(key, [])
            if any(c.medicine_id == m.id for c in group):
                continue
            group.append(_contribution(m, name, strengths.get(key), problems.get(key)))
    ingredients = []
    for key, contributions in sorted(groups.items()):
        # Name grouping does not establish equivalent chemical mass. Do not sum unconverted salts.
        bases = {mass_basis(c.ingredient_as_recorded) for c in contributions}
        if len(bases) > 1:
            for c in contributions:
                c.scheduled_daily_mg, c.status = None, "cannot_calculate"
                c.missing_information.append("Recorded chemical salt forms differ. A common active-ingredient mass basis is not established; no cross-form total was calculated.")
        calculated = [c for c in contributions if c.status == "calculated"]
        subtotal = sum((c.scheduled_daily_mg for c in calculated), Decimal(0)) if calculated else None
        status = "complete" if len(calculated) == len(contributions) else "partial" if calculated else "cannot_calculate"
        limitations = ["Duplicate ingredient detection does not establish overdose or toxicity."]
        if status != "complete":
            limitations.append("Any subtotal excludes uncalculated contributions and is not the complete daily exposure.")
        if any(mass_basis(c.ingredient_as_recorded) for c in contributions):
            limitations.append("Mass is on the explicitly recorded chemical salt basis; no conversion to active-moiety mass was made.")
        ingredients.append(IngredientExposure(ingredient=key, recorded_names=sorted({c.ingredient_as_recorded for c in contributions}),
                            duplicate_ingredient=len(contributions) > 1, medicines=contributions, status=status,
                            subtotal_mg_per_day=subtotal, total_mg_per_day=subtotal if status == "complete" else None,
                            calculated_medicines=len(calculated),
                            uncalculated_medicine_ids=[c.medicine_id for c in contributions if c.status != "calculated"],
                            missing_information=list(dict.fromkeys(f"{c.medicine_name}: {issue}" for c in contributions for issue in c.missing_information)),
                            limitations=limitations))
    all_complete = bool(ingredients) and all(i.status == "complete" for i in ingredients) and not unassessed
    any_calculated = any(i.calculated_medicines for i in ingredients)
    status = "complete" if all_complete else "partial" if any_calculated else "cannot_calculate"
    limits = ["Scheduled amounts only. Taken logs are not used to calculate consumed exposure.",
              "Unknown ingredients may add unrecognised exposure to any listed ingredient.",
              "No validated applicable clinical threshold is installed. A calculated amount is not a safety judgement.",
              "Do not change treatment based on this calculation; discuss recorded details with your doctor or pharmacist."]
    if not medicines:
        limits.insert(0, "No confirmed medicines are active on the assessment date. No daily exposure was calculated.")
    return DailyExposureReport(assessment_date=day, status=status, active_medicine_count=len(medicines),
                               ingredients=ingredients, unassessed_medicines=unassessed, limitations=limits)
