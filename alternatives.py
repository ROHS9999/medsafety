"""Brick 31: safer alternatives.

When a medicine causes a warning (allergy, illness or a Major/Moderate interaction), we look for other medicines
in the SAME GROUP (knowledge/drug_groups.csv) and offer only those that would pass every one of our checks for this person.
We do this by really running the safety check again with the other medicine in place of the first.

This is never advice to switch. The text always says: ask your doctor or pharmacist.
A medicine is offered only if it is fully checked, so one that is missing from the interaction data is never offered.
"""
import csv
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from types import SimpleNamespace
from typing import Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session

from knowledge import Knowledge, default_knowledge
from safety import (SafetyReport, active_entries, clean, half_life_lookup, known_names, load_person, run_safety_check,
                    spellings, split_salts, washout_for)

GROUPS_FILE = Path(__file__).parent / "knowledge" / "drug_groups.csv"
MAX_OPTIONS = 3                                  # at most this many options per medicine
CONFLICT_SEVERITIES = ("Major", "Moderate")      # a Minor or unrated interaction does not start a search


@dataclass
class Group:
    name: str
    members: list
    note: str


def load_groups(path=None) -> list:
    path = Path(path) if path else GROUPS_FILE
    groups, seen = [], {}
    with open(path, encoding="utf-8-sig", newline="") as handle:
        for number, row in enumerate(csv.DictReader(handle), start=2):
            name = (row.get("group") or "").strip()
            members = list(dict.fromkeys(clean(m) for m in (row.get("members") or "").split(";") if clean(m)))
            if not name or len(members) < 2:
                raise ValueError(f"drug_groups.csv row {number}: needs a group name and at least two different medicines")
            for member in members:
                if member in seen:
                    raise ValueError(f"drug_groups.csv row {number}: '{member}' is already in '{seen[member]}'")
                seen[member] = name
            groups.append(Group(name=name, members=members, note=(row.get("note") or "").strip()))
    return groups


@lru_cache(maxsize=1)
def default_groups() -> list:
    return load_groups()


def group_of(salt: str, groups: list) -> Optional[Group]:
    forms = spellings(salt)
    for group in groups:
        if any(forms & spellings(member) for member in group.members):
            return group
    return None


class AlternativeItem(BaseModel):
    medicine_id: int
    medicine: str
    salt: Optional[str] = None
    problems: list[str]            # allergy, illness, interaction
    group: Optional[str] = None
    options: list[str]             # medicines from the same group that pass every check for this person
    message: str


def conflicts_in(report: SafetyReport) -> dict:
    """{medicine name: [kinds of problem]} for the medicines that have a warning worth a second look."""
    found = {}

    def add(name, kind):
        kinds = found.setdefault(name, [])
        if kind not in kinds:
            kinds.append(kind)

    for w in report.allergy_warnings:
        add(w.medicine, "allergy")
    for w in report.illness_warnings:
        add(w.medicine, "illness")
    for i in report.interactions:
        if i.severity in CONFLICT_SEVERITIES:
            add(i.medicine_a, "interaction")
            add(i.medicine_b, "interaction")
    return found


def swapped_in(original, salt: str, lookup: dict):
    """A pretend copy of the medicine's entry, with the other salt in its place and the same dates."""
    medicine = SimpleNamespace(id=-1, name=salt.capitalize(), salt_name=salt, half_life_hours=None)
    days, known = washout_for(medicine, [salt], lookup)
    return SimpleNamespace(
        medicine=medicine, components=[salt], washout_days=days, washout_known=known, start=original.start,
        end=original.end, until=original.end + timedelta(days=days) if original.end else None, finished=original.finished)


def passes_every_check(report: SafetyReport, name: str) -> bool:
    """True only if the other medicine was fully checked and nothing at all was found about it."""
    fully_checked = any(c.name == name for c in report.checked) and not any(n.name == name for n in report.not_checked)
    nothing_found = not (
        any(w.medicine == name for w in report.allergy_warnings)
        or any(w.medicine == name for w in report.illness_warnings)
        or any(name in (i.medicine_a, i.medicine_b) for i in report.interactions + report.unrated)
        or any(name in d.medicines for d in report.duplicates))
    return fully_checked and nothing_found


def alternatives_for_user(db: Session, user_id: int, today: Optional[date] = None,
                          knowledge: Optional[Knowledge] = None, groups: Optional[list] = None) -> list:
    knowledge = knowledge or default_knowledge()
    groups = default_groups() if groups is None else groups
    today = today or date.today()
    entries = active_entries(db, user_id, today, knowledge)
    person = load_person(db, user_id)
    known = known_names(db)
    base = run_safety_check(db, entries, person, knowledge, today, known=known)
    conflicts = conflicts_in(base)
    lookup = half_life_lookup(knowledge)
    taking_now = set()
    for entry in entries:
        for component in entry.components:
            taking_now |= spellings(component)

    items = []
    for entry in entries:
        medicine = entry.medicine
        if entry.finished or medicine.name not in conflicts:      # only medicines being taken now can be swapped
            continue
        item = dict(medicine_id=medicine.id, medicine=medicine.name, salt=medicine.salt_name,
                    problems=conflicts[medicine.name], group=None, options=[])
        if len(entry.components) != 1:
            items.append(AlternativeItem(**item, message="This is a combination medicine, so we do not suggest swaps. "
                                                          "Ask your doctor or pharmacist what else can be used."))
            continue
        group = group_of(entry.components[0], groups)
        if group is None:
            items.append(AlternativeItem(**item, message="This medicine is not in any of our medicine groups, so we cannot "
                                                          "suggest swaps. Ask your doctor or pharmacist what else can be used."))
            continue
        item["group"] = group.name
        options = []
        for member in group.members:
            if len(options) == MAX_OPTIONS:
                break
            if spellings(member) & taking_now:                     # the same salt as one already taken
                continue
            pretend = swapped_in(entry, member, lookup)
            report = run_safety_check(db, [pretend if e is entry else e for e in entries], person, knowledge, today,
                                      known=known)
            if passes_every_check(report, pretend.medicine.name):
                options.append(member.capitalize())
        if options:
            message = (f"Ask your doctor or pharmacist if {' or '.join(options)} could replace {medicine.name}. "
                       "They are in the same group. Our checks found no problem with them for you, but our checks are "
                       "not complete, and the strength and dose can differ.")
        else:
            message = ("We found no other medicine in the same group that passes our checks for you. "
                       "Ask your doctor or pharmacist what else can be used.")
        items.append(AlternativeItem(**{**item, "options": options}, message=message))
    return items
