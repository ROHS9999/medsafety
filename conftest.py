import pytest

import explainer
import rate_limit
import reading_job


@pytest.fixture(autouse=True)
def no_reading_unless_a_test_asks(monkeypatch):
    """By default, no test starts a reading or calls Google."""
    monkeypatch.setattr(reading_job, "schedule_reading", lambda background_tasks, prescription_id: None)


@pytest.fixture(autouse=True)
def no_ai_explanations_unless_a_test_asks(monkeypatch):
    """By default, no test asks the AI for an explanation. Also start every test with an empty memory."""
    monkeypatch.setattr(explainer, "make_client", lambda: None)
    explainer._cache.clear()
    explainer._calls.update({"day": None, "count": 0})


@pytest.fixture(autouse=True)
def calm_security_unless_a_test_asks(monkeypatch):
    """By default no test needs the AI consent, and every test starts with empty rate-limit counts."""
    monkeypatch.setenv("CONSENT_REQUIRED", "0")
    rate_limit.login_failures.reset()
    rate_limit.signups.reset()