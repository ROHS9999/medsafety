import os
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from dotenv import load_dotenv

load_dotenv()

MIN_KEY_LENGTH = 32
ALGORITHM = "HS256"
TOKEN_MINUTES = 60


def load_secret_key() -> str:
    """A long SECRET_KEY from .env. If it is missing or short: a random one for this run (development),
    or refuse to start (when APP_ENV=production), because a guessable key lets anyone forge a login token."""
    key = os.getenv("SECRET_KEY", "")
    if len(key) >= MIN_KEY_LENGTH:
        return key
    if os.getenv("APP_ENV", "development").strip().lower() == "production":
        raise RuntimeError("SECRET_KEY is missing or shorter than 32 characters. Set a long random SECRET_KEY.")
    print("[security] SECRET_KEY is missing or shorter than 32 characters. Using a random key for this run, "
          "so everyone must log in again after a restart. Put a long SECRET_KEY in .env.")
    return secrets.token_urlsafe(48)


SECRET_KEY = load_secret_key()


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    return bcrypt.checkpw(password.encode(), hashed.encode())


def create_token(user_id: int, identity=None) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=TOKEN_MINUTES)
    payload = {"sub": str(user_id), "exp": expires}
    if identity is not None:
        payload['account_identity'] = identity
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def token_identity(token: str):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM]).get('account_identity')
    except jwt.PyJWTError:
        return None


def decode_token(token: str):
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None
