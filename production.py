"""Brick 37: checks at start-up when APP_ENV=production. A server that is online must not start with a setting that is
unsafe or that would lose data. Problems stop the start. Warnings are printed and the server still starts.

On your own computer (APP_ENV not set) nothing here runs.
"""
import os
from typing import Optional

LOCAL_ORIGINS = ("localhost", "127.0.0.1", "0.0.0.0")


def is_production(env: Optional[dict] = None) -> bool:
    env = os.environ if env is None else env
    return env.get("APP_ENV", "development").strip().lower() == "production"


def _origins(env) -> list:
    return [o.strip() for o in env.get("CORS_ORIGINS", "").split(",") if o.strip()]


def check(env: Optional[dict] = None) -> tuple:
    """Returns (problems, warnings) as two lists of plain sentences. The SECRET_KEY is checked by security.py."""
    env = os.environ if env is None else env
    problems, warnings = [], []

    url = env.get("DATABASE_URL", "").strip()
    if not url:
        problems.append("DATABASE_URL is not set. Production needs PostgreSQL (the SQLite file is lost on free hosting).")
    elif url.startswith("sqlite"):
        problems.append("DATABASE_URL points to SQLite. Production needs PostgreSQL.")

    origins = _origins(env)
    if not origins:
        problems.append("CORS_ORIGINS is not set. List the address of your screens, for example https://medsafety.example.com")
    elif "*" in origins:
        problems.append("CORS_ORIGINS must list your real screen addresses, not *.")
    elif all(any(local in o for local in LOCAL_ORIGINS) for o in origins):
        problems.append("CORS_ORIGINS only has localhost addresses. Add the address of your deployed screens.")

    if env.get("CONSENT_REQUIRED", "1").strip().lower() in ("0", "false", "no", "off"):
        problems.append("CONSENT_REQUIRED is switched off. It must stay on when real people use the app.")

    if env.get("PHOTO_STORAGE", "disk").strip().lower() != "db":
        warnings.append("PHOTO_STORAGE is not 'db'. On a host with a temporary disk (Render free), photos disappear on restart.")
    if not env.get("CLIENT_IP_HEADER", "").strip():
        warnings.append("CLIENT_IP_HEADER is not set. Behind a proxy every visitor can look like one address, "
                        "so the sign-up limit would hit everybody. On Render use cf-connecting-ip.")
    if not env.get("GEMINI_API_KEY", "").strip():
        warnings.append("GEMINI_API_KEY is not set, so prescription photos cannot be read.")
    if not env.get("GEMINI_MODEL", "").strip():
        warnings.append("GEMINI_MODEL is not set. The default name in config.py looks wrong: set the model you tested.")
    return problems, warnings


def enforce(env: Optional[dict] = None) -> None:
    """Called once when the app starts."""
    if not is_production(env):
        return
    problems, warnings = check(env)
    for line in warnings:
        print(f"[production] warning: {line}")
    if problems:
        raise RuntimeError("The server will not start in production:\n- " + "\n- ".join(problems))
