"""Bind JWTs to an account instance, not only a reusable SQLite integer ID.

An additive table holds a random, non-medical identity per account. Existing accounts
get one at their next login; new accounts get one in their signup transaction.
"""
import secrets

from sqlalchemy import Column, ForeignKey, Integer, String

from database import Base


class AccountIdentity(Base):
    __tablename__ = 'account_identities'
    user_id = Column(Integer, ForeignKey('users.id'), primary_key=True)
    nonce = Column(String(64), nullable=False)


def bind_account(db, user_id, new=False):
    row = db.get(AccountIdentity, user_id)
    if row is None:
        row = AccountIdentity(user_id=user_id, nonce=secrets.token_hex(32))
        db.add(row)
    elif new:
        # Also protect an account recreated after manual database maintenance.
        row.nonce = secrets.token_hex(32)
    return row.nonce
