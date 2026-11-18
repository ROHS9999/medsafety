"""Follow-up questions (Brick 28).

When a fact that matters is missing, the app asks the patient instead of guessing.
It asks only when the answer could change the result: the person must have a current medicine
that one of our rules cares about. Every answer is saved and marked 'told by the patient'.
"""
from datetime import date, datetime, timedelta, timezone
from typing import Optional, Union

from pydantic import BaseModel, StrictBool, StrictFloat, StrictInt
from sqlalchemy.orm import Session

import models
from knowledge import Knowledge, default_knowledge
from safety import Question, active_entries, alias_in_text, load_person, spellings

TOLD = "told by the patient"

# Design choices (ours, not medical facts) - verify with your teacher or a pharmacist if you want to change them.
ACUTE_RECHECK_DAYS = 30       # an 'ongoing' short-term illness older than this is worth asking about
PREGNANCY_ASK_FROM_AGE = 12   # we only ask the pregnancy question for females in this age range
PREGNANCY_ASK_TO_AGE = 55
EGFR_MIN, EGFR_MAX = 0.0, 200.0


class AnswerIn(BaseModel):
    key: str                                              # kidney_egfr, pregnancy or condition_ongoing
    condition_id: Optional[int] = None                    # only for condition_ongoing
    value: Union[StrictBool, StrictInt, StrictFloat]      # a number, or true/false (strict: no "yes" text)


class AnswerOut(BaseModel):
    id: int
    key: str
    condition_id: Optional[int] = None
    answer: str
    source: str
    answered_at: datetime


class AnswerSaved(BaseModel):
    saved: str
    source: str
    remaining: list[Question]                             # the questions still open, so the screen can show the next one


class AnswerError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def rule_drugs(rule: dict) -> set:
    forms = set()
    for drug in rule["drugs"]:
        forms |= spellings(drug)
    return forms


def rules_for_current_medicines(entries: list, knowledge: Knowledge) -> list:
    """Only the rules that name a medicine the person is taking now."""
    mine = set()
    for entry in entries:
        if entry.finished:
            continue
        for component in entry.components:
            mine |= spellings(component)
    return [rule for rule in knowledge.illness_rules if rule_drugs(rule) & mine]


def asked_recently(db: Session, user_id: int, key: str, condition_id: Optional[int], today: date) -> bool:
    row = (
        db.query(models.PatientAnswer)
        .filter(models.PatientAnswer.user_id == user_id, models.PatientAnswer.question_key == key,
                models.PatientAnswer.condition_id == condition_id)
        .order_by(models.PatientAnswer.id.desc())
        .first()
    )
    return row is not None and row.answered_at.date() >= today - timedelta(days=ACUTE_RECHECK_DAYS)


def build_questions(db: Session, user_id: int, entries: list, person, knowledge: Knowledge, today: date) -> list:
    profile = db.query(models.Profile).filter(models.Profile.user_id == user_id).first()
    if profile is None:                       # the profile screen comes first; without a profile we have nowhere to save answers
        return []
    rules = rules_for_current_medicines(entries, knowledge)
    questions = []

    # 1. kidney value: only if a current medicine has a kidney rule and we have no value
    if person.egfr is None and any(rule["egfr_below"] is not None for rule in rules):
        questions.append(Question(
            key="kidney_egfr", answer_type="number", unit="mL/min/1.73 m2",
            min_value=EGFR_MIN, max_value=EGFR_MAX,
            text="What is your latest kidney value (eGFR)?",
            why="Some of your medicines are not safe when the kidneys are weak. We need this number to check. "
                "You can find it in your kidney blood test report."))

    # 2. pregnancy: only for females in the age range, only if unknown, only if a current medicine has a pregnancy rule
    age_ok = profile.age is None or PREGNANCY_ASK_FROM_AGE <= profile.age <= PREGNANCY_ASK_TO_AGE
    pregnancy_rule = any(alias_in_text(alias, "pregnancy") for rule in rules for alias in rule["aliases"])
    if profile.sex == "female" and profile.is_pregnant is None and age_ok and pregnancy_rule:
        questions.append(Question(
            key="pregnancy", answer_type="yes_no",
            text="Are you pregnant now?",
            why="Some of your medicines are not safe in pregnancy. We do not want to guess."))

    # 3. short-term illness marked 'ongoing' for a long time: is it really still going on?
    for condition in person.conditions:
        if condition.status != "ongoing" or condition.acuity_type != "acute" or condition.diagnosed_date is None:
            continue
        if (today - condition.diagnosed_date).days <= ACUTE_RECHECK_DAYS:
            continue
        if not any(alias_in_text(alias, condition.name) for rule in rules for alias in rule["aliases"]):
            continue                          # no current medicine has a rule for this illness, so the answer would not matter
        if asked_recently(db, user_id, "condition_ongoing", condition.id, today):
            continue
        questions.append(Question(
            key="condition_ongoing", condition_id=condition.id, answer_type="yes_no",
            text=f"You told us about '{condition.name}' on {condition.diagnosed_date}. Is it still going on?",
            why="Short-term illnesses that are over are not counted in the safety check. "
                "We do not want to count it if it is over, or miss it if it is not."))
    return questions


def questions_for_user(db: Session, user_id: int, today: Optional[date] = None,
                       knowledge: Optional[Knowledge] = None) -> list:
    knowledge = knowledge or default_knowledge()
    today = today or date.today()
    entries = active_entries(db, user_id, today, knowledge)
    return build_questions(db, user_id, entries, load_person(db, user_id), knowledge, today)


def save_answer(db: Session, user_id: int, answer: AnswerIn, today: Optional[date] = None,
                knowledge: Optional[Knowledge] = None) -> str:
    """Checks the answer, updates the real data, and keeps a 'told by the patient' record."""
    today = today or date.today()
    open_now = questions_for_user(db, user_id, today, knowledge)
    question = next((q for q in open_now if q.key == answer.key and q.condition_id == answer.condition_id), None)
    if question is None:
        raise AnswerError(409, "This question is not open. Ask GET /questions for the current questions.")
    value = answer.value
    profile = db.query(models.Profile).filter(models.Profile.user_id == user_id).first()

    if question.answer_type == "number":
        if isinstance(value, bool):
            raise AnswerError(422, "Please send a number.")
        number = float(value)
        if not (question.min_value <= number <= question.max_value):
            raise AnswerError(422, f"The number must be between {question.min_value:g} and {question.max_value:g}.")
        profile.kidney_egfr = number
        text, saved = str(number), f"Kidney value {number:g} saved."
    else:
        if not isinstance(value, bool):
            raise AnswerError(422, "Please send true or false.")
        if question.key == "pregnancy":
            profile.is_pregnant = value
            text, saved = ("true" if value else "false"), "Pregnancy answer saved."
        else:
            condition = (db.query(models.Condition)
                         .filter(models.Condition.id == answer.condition_id, models.Condition.user_id == user_id)
                         .first())
            if not value:                     # the patient says it is over
                condition.status = "resolved"
                condition.resolved_date = today
            text, saved = ("yes" if value else "no"), "Illness answer saved."

    db.add(models.PatientAnswer(
        user_id=user_id, question_key=question.key, condition_id=question.condition_id,
        answer_text=text, source=TOLD, answered_at=datetime.now(timezone.utc).replace(tzinfo=None)))
    db.commit()
    return saved


def list_answers(db: Session, user_id: int) -> list:
    rows = (
        db.query(models.PatientAnswer)
        .filter(models.PatientAnswer.user_id == user_id)
        .order_by(models.PatientAnswer.id.desc())
        .all()
    )
    return [AnswerOut(id=r.id, key=r.question_key, condition_id=r.condition_id, answer=r.answer_text,
                      source=r.source, answered_at=r.answered_at) for r in rows]