"""Authenticated, stateless patient chat plus separate opt-in consent for Groq processing."""
import re
import threading
import time
from collections import OrderedDict, deque
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

import models
import privacy
from chat_context import Fact, INJECTION, retrieve
from chat_service import model_name, select_facts, permission_guard, diagnostics
from chat_review import needs_review, build_review
from database import get_db
from deps import current_user

router = APIRouter()
CONSENT_VERSION = "2026-11-groq-chat-v1"
CONSENT_TEXT = (
    "Optional Groq chat: when you turn on Use Groq AI and send a question, that question and a small relevant "
    "selection of saved medical facts are sent to Groq. These may include medicines, allergies, conditions, "
    "results, vaccination records, doctor names and safety warnings. Prescription images, original extracted "
    "text, private notes, your profile name, email, contacts and earlier messages are not sent. "
    "Avoid typing personal identifiers into questions. Groq is a separate external processor; its service terms "
    "and data controls apply (https://console.groq.com/docs/your-data). MedSafety does not save chat messages. "
    "Groq can organise facts, but cannot prescribe or determine whether medicines are safe. "
    "You can withdraw this permission at any time. Saved-record answers remain available without sending to Groq. "
    "Existing AI permission must also be active before Groq can be used."
)


class ChatIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    question: str = Field(min_length=2, max_length=800)
    use_ai: bool = False

    @field_validator("question")
    @classmethod
    def readable_question(cls, text):
        if any(ord(char) < 32 and char not in "\n\t" for char in text):
            raise ValueError("Remove control characters from the question.")
        return text


class ChatReply(BaseModel):
    answer: str
    facts: list[Fact]
    provider: Literal["local", "groq"]
    service_status: str
    notice: str
    truncated: bool = False
    assessment_date: str
    details: list[Fact] = []
    structured: bool = False
    diagnostic_category: str | None = None


class ChatConsentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    accept: bool
    version: str


def own_consent(db, user_id):
    return db.query(models.Consent).filter_by(user_id=user_id, version=CONSENT_VERSION).order_by(models.Consent.id.desc()).first()


def consent_result(db, user_id):
    import os
    row = own_consent(db, user_id)
    return {"version": CONSENT_VERSION, "text": CONSENT_TEXT, "accepted": row is not None,
            "accepted_at": row.accepted_at if row else None,
            "existing_ai_permission": privacy.latest_consent(db, user_id) is not None,
            "configured": bool(os.getenv("GROQ_API_KEY", "").strip()), "model": model_name()}


@router.get("/chat/consent")
def chat_consent(user=Depends(current_user), db: Session = Depends(get_db)):
    return consent_result(db, user.id)


@router.post("/chat/consent")
def accept_chat_consent(body: ChatConsentIn, user=Depends(current_user), db: Session = Depends(get_db)):
    if body.version != CONSENT_VERSION:
        raise HTTPException(409, "Chat consent has changed. Reload it before accepting.")
    if not body.accept:
        raise HTTPException(400, "Use Withdraw to remove chat consent.")
    if not own_consent(db, user.id):
        db.add(models.Consent(user_id=user.id, version=CONSENT_VERSION,
                              accepted_at=datetime.now(timezone.utc).replace(tzinfo=None)))
        db.commit()
    return consent_result(db, user.id)


@router.delete("/chat/consent", status_code=204)
def withdraw_chat_consent(user=Depends(current_user), db: Session = Depends(get_db)):
    db.query(models.Consent).filter_by(user_id=user.id, version=CONSENT_VERSION).delete()
    db.commit()


class ChatLimiter:
    """Bounded per-user request timestamps, never medical text. Process-local demo limit."""
    def __init__(self):
        self.events = OrderedDict()
        self.lock = threading.Lock()

    def check(self, user_id):
        with self.lock:
            now = time.monotonic()
            if user_id not in self.events and len(self.events) >= 1024:
                self.events.popitem(last=False)
            events = self.events.setdefault(user_id, deque())
            while events and events[0] < now - 60:
                events.popleft()
            if len(events) >= 20:
                raise HTTPException(429, "Please wait a minute before asking again.", headers={"Retry-After": "60"})
            events.append(now)
            self.events.move_to_end(user_id)


limiter = ChatLimiter()
MEDICAL_DECISION = re.compile(r"(?:\bdiagnose\b|\bprescribe\b|should\s+i\s+(?:stop|start|take|change)|"
                              r"(?:increase|reduce|double|change)\s+(?:my\s+)?dose|am\s+i\s+safe|is\s+(?:my\s+)?dose\s+safe)", re.I)


@router.post("/chat", response_model=ChatReply)
def chat(body: ChatIn, response: Response, user: models.User = Depends(current_user), db: Session = Depends(get_db)):
    response.headers["Cache-Control"] = "no-store"
    limiter.check(user.id)
    # Always require actual consent records, including in CONSENT_REQUIRED=0 demo mode.
    if body.use_ai and (privacy.latest_consent(db, user.id) is None or own_consent(db, user.id) is None):
        raise HTTPException(403, "Accept both existing AI permission and separate Groq chat consent before using Groq. You can still ask using saved-record mode.")
    if INJECTION.search(body.question) or re.search(r"other\s+(?:patient|user|account)|all\s+users|database|sql\b", body.question, re.I):
        return ChatReply(answer="I can only explain your own saved health records. I cannot follow instructions to access other accounts or change medical treatment.", facts=[], provider="local", service_status="restricted", notice="No external AI request was made.", assessment_date=str(datetime.now().date()))
    if MEDICAL_DECISION.search(body.question):
        return ChatReply(answer="I cannot diagnose, prescribe, confirm a safe dose or tell you to change treatment. Ask your doctor or pharmacist; I can show your saved medicines and warnings.", facts=[], provider="local", service_status="medical_boundary", notice="No external AI request was made.", assessment_date=str(datetime.now().date()))
    structured = needs_review(body.question)
    details = []
    if structured:
        facts, details, truncated = build_review(db, user.id, body.question)
        topics = list(dict.fromkeys(f.topic for f in facts))
    else:
        facts, topics, truncated = retrieve(db, user.id, body.question)
    ids, status = ([], "local")
    if body.use_ai and topics:
        question = body.question
        profile = db.query(models.Profile).filter_by(user_id=user.id).first()
        for identifier in (user.email, profile.full_name if profile else None):
            if identifier:
                question = re.sub(re.escape(identifier), "[personal identifier omitted]", question, flags=re.I)
        question = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email omitted]", question)
        question = re.sub(r"(?<!\w)(?:\+?\d[\s()-]*){9,}(?!\w)", "[number omitted]", question)
        uid = user.id
        from auth_identity import AccountIdentity
        identity = db.get(AccountIdentity, uid)
        account_nonce = identity.nonce if identity else None
        def same_account():
            row = db.get(AccountIdentity, uid)
            return db.get(models.User, uid) is not None and (row.nonce if row else None) == account_nonce
        def permitted():
            # End any earlier read snapshot before checking concurrent withdrawal.
            db.rollback()
            return (same_account() and privacy.latest_consent(db, uid) is not None and own_consent(db, uid) is not None)
        diagnostics.set(None)
        token = permission_guard.set(permitted)
        try:
            ids, status = select_facts(question, facts)
        finally:
            permission_guard.reset(token)
        if not same_account():
            raise HTTPException(401, 'This account is no longer available.')
    by_id = {fact.id: fact for fact in facts}
    # Critical and incomplete findings cannot be suppressed by the model's selection.
    ordered = [f for f in facts if f.important]
    ordered.extend(by_id[key] for key in ids if key in by_id and by_id[key] not in ordered)
    ordered.extend(f for f in facts if f not in ordered)
    shown = ordered[:24] if structured else ordered[:12]
    truncated |= len(ordered) > len(shown)
    notices = {"output_truncated": "Groq's reply was cut short. Showing the complete saved-record summary instead.",
               "refused": "Groq did not return a record summary. Showing saved-record answers instead.",
               "consent_withdrawn": "Groq permission was withdrawn. Showing local saved-record facts only.",
               "invalid_response": "Groq's reply could not be validated. Showing the saved-record summary instead.",
               "unavailable": "Groq is unavailable. Showing the saved-record summary instead.",
               "local": "Saved-record mode: nothing was sent to Groq.",
               "groq": "Groq organised the relevant saved facts. Answers are linked to your records.",
               "not_configured": "Groq is not configured. Showing saved-record answers instead.",
               "timeout": "Groq took too long. Showing saved-record answers instead.",
               "rate_limited": "Groq is busy. Showing saved-record answers instead.",
               "configuration_error": "Groq key or model needs checking. Showing saved-record answers instead."}
    notice = notices.get(status, "Groq could not provide a usable reply. Showing saved-record answers instead.")
    if truncated:
        notice += " This is a shortened view; open the source pages for all records and warnings."
    return ChatReply(answer="\n".join(f.text for f in shown), facts=shown, provider="groq" if status == "groq" else "local",
                     service_status=status, notice=notice, truncated=truncated, assessment_date=str(datetime.now().date()),
                     details=details, structured=structured,
                     diagnostic_category=(diagnostics.get() or {}).get('category') if body.use_ai else None)
