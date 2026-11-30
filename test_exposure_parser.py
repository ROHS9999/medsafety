"""Arithmetic only: synthetic instructions, no clinical thresholds or recommendations."""
from decimal import Decimal

import pytest

from exposure_parser import (ParseIssue, component_strengths, daily_amount, ingredient_key,
                             parse_dose, parse_exposure_frequency, parse_strength)


@pytest.mark.parametrize("strength,dose,frequency,expected", [
    ("250 mg/tablet", "1 tablet", "BD", "500"),
    ("500 mg", "2 tablets", "OD", "1000"),
    ("500 mg", "0.5 tablet", "Twice daily (BD)", "500"),
    ("1 g", "half tablet", "TDS", "1500"),
    ("250 mcg", "1 capsule", "QID", "1"),
    ("250 μg", "1 capsule", "Once daily", "0.25"),
    ("250 µg", "1 capsule", "Twice daily", "0.5"),
    ("250 ug", "1 capsule", "Three times daily", "0.75"),
    ("250 mcg/capsule", "1 capsule", "Four times daily", "1"),
    ("125 mg/5 mL", "5 mL", "BD", "250"),
    ("125 mg/5mL", "2.5 ml", "TDS", "187.5"),
    ("1 g/10 mL", "5 mL", "OD", "500"),
    ("0.1 mg/tablet", "0.5 tablet", "OD", "0.05"),
    ("250 mg/tablet", "1 tablet", "1-0-1", "500"),
    ("250 mg/tablet", "1 tablet", "1-1-1", "750"),
    ("250 mg/tablet", "2 tablets", "2-0-2", "1000"),
    ("250 mg/tablet", "2 tablets", "2 – 0 – 2", "1000"),
    ("250 mg/tablet", "2 tablets", "2-0-2 after food", "1000"),
    ("250 mg/tablet", "2 tablets", "2-0-2 with meals", "1000"),
    ("250 mg/tablet", "half tablet", "0.5-0-0.5", "250"),
    ("250 mg/tablet", "1 tablet", "08:00 and 20:00", "500"),
    ("250 mg/tablet", "1 tablet", "morning and night", "500"),
    ("250 mg/tablet", "1 tablet", "HS", "250"),
])
def test_reliable_daily_arithmetic(strength, dose, frequency, expected):
    result = daily_amount(parse_strength(strength), parse_dose(dose), parse_exposure_frequency(frequency))
    assert result == Decimal(expected)


@pytest.mark.parametrize("strength,dose,frequency", [
    ("500 mg/tablet", "1 capsule", "OD"),
    ("500 mg/capsule", "1 tablet", "OD"),
    ("125 mg/5 mL", "1 tablet", "OD"),
    ("500 mg", "5 mL", "OD"),
    ("250 mg/tablet", "1 tablet", "2-0-2"),
    ("250 mg/tablet", "1 tablet", "2-0-2 after food"),
    ("250 mg/tablet", "2 tablets", "1-0-1"),
    ("250 mg/tablet", "1 tablet", "1-0-2"),
    ("125 mg/5 mL", "5 mL", "1-0-1"),
])
def test_contradictions_are_never_multiplied(strength, dose, frequency):
    with pytest.raises(ParseIssue):
        daily_amount(parse_strength(strength), parse_dose(dose), parse_exposure_frequency(frequency))


@pytest.mark.parametrize("strength", [None, "", "500", "5%", "10 IU", "500 mg or 1 g", "500 mg + 125 mg",
                                          "1e3 mg", "-1 mg", "0 mg", "NaN mg", "999999999999999 mg", "250 mg/0 mL"])
def test_unsupported_strengths(strength):
    with pytest.raises(ParseIssue):
        parse_strength(strength)


@pytest.mark.parametrize("dose", [None, "", "1", "one tablet", "1/2 tablet", "2 puffs", "500 mg", "1 tablet or 2 tablets", "0 tablet", "-1 capsule", "NaN tablet"])
def test_unsupported_doses(dose):
    with pytest.raises(ParseIssue):
        parse_dose(dose)


@pytest.mark.parametrize("frequency", [None, "", "PRN", "SOS", "BD PRN", "as needed", "weekly", "every other day",
                                              "0-0-0", "as directed", "Twice daily (OD)", "1-0", "-1-0-1", "1 OD"])
def test_no_fixed_or_ambiguous_daily_frequency(frequency):
    with pytest.raises(ParseIssue):
        parse_exposure_frequency(frequency)


def test_pattern_keeps_quantities_not_just_administration_count():
    value = parse_exposure_frequency("2-0-2")
    assert value.administrations == 2
    assert value.quantities == (Decimal(2), Decimal(0), Decimal(2))


@pytest.mark.parametrize("left,right", [("frusemide", "furosemide"), ("paracetamol", "acetaminophen"),
                                               ("DrugX hydrochloride", "DrugX"), ("amoxycillin", "amoxicillin")])
def test_supported_equivalent_names(left, right):
    assert ingredient_key(left) == ingredient_key(right)


def test_explicit_combination_strengths_are_mapped_by_name_not_order():
    values, issues = component_strengths("DrugY: 125 mg/tablet + DrugX: 250 mg/tablet", ["drugx", "drugy"])
    assert not issues and values["drugx"].mg_per_unit == 250 and values["drugy"].mg_per_unit == 125


def test_partly_labelled_combination_can_preserve_a_calculable_component():
    values, issues = component_strengths("DrugX: 250 mg/tablet", ["drugx", "drugy"])
    assert set(values) == {"drugx"} and set(issues) == {"drugy"}


@pytest.mark.parametrize("strength", ["250 mg + 125 mg", "DrugX: 250 mg + DrugX: 125 mg", "Unknown: 125 mg + DrugX: 250 mg"])
def test_unlabelled_conflicting_or_unknown_combination_strengths(strength):
    values, issues = component_strengths(strength, ["drugx", "drugy"])
    assert "drugx" in issues and "drugx" not in values


def test_different_salt_form_label_is_not_assumed_to_have_same_mass():
    values, issues = component_strengths("DrugX: 250 mg + DrugY: 125 mg", ["drugx hydrochloride", "drugy"])
    assert "drugx" not in values and "mass basis" in issues["drugx"]
