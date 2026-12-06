"""Shared pytest fixtures: a fresh app + throwaway database per test."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import create_app, db  # noqa: E402
from config import Config       # noqa: E402


@pytest.fixture()
def app(tmp_path):
    """
    App with an isolated SQLite DB per test, CSRF disabled for simplicity.

    IMPORTANT: we deliberately do NOT keep an app context open for the whole
    test. Flask REUSES an already-active app context for every test-client
    request instead of pushing a fresh one, which leaks `g` state between
    requests (e.g. Flask-Login's cached current_user — the second client would
    inherit the first client's login). Tests therefore open short contexts
    where they need the database directly:

        with app.app_context():
            ...
    """
    test_config = type("TestConfig", (Config,), {
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///" + str(tmp_path / "test.db"),
    })
    application = create_app(test_config)
    yield application
    with application.app_context():
        db.session.remove()
