"""Brick 35: keep personal details out of the server log.

describe_error() gives only the kind of error, never its text (the text can hold file paths or content).
HideQueryText cuts the part after '?' from the web server's access log lines, because it can hold search words
such as a doctor's name.
"""
import logging

from google.genai import errors


def describe_error(error: Exception) -> str:
    """'APIError 429' or 'RuntimeError'. Nothing else."""
    if isinstance(error, errors.APIError):
        return f"{type(error).__name__} {error.code}"
    return type(error).__name__


class HideQueryText(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (args[0], args[1], args[2].split("?", 1)[0] + "?...") + args[3:]
        return True


def install() -> None:
    """Call once when the app starts."""
    access_log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, HideQueryText) for f in access_log.filters):
        access_log.addFilter(HideQueryText())
