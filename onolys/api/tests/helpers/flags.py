"""Feature flag helpers for API tests."""

from onolys_api.flags.service import FlagService
from onolys_api.utils.constants import FEATURE_FLAGS_COLLECTION, FLAG_NAMES


def reset_flag_cache(app):
    """Replace the app's flag service so the next read goes to Firestore."""
    app.state.flags = FlagService(app.state.db, clock=lambda: app.state.clock())


def put_flag(app, data, name="ai_interview", *, reset_cache=False):
    """Write a flag doc; each test builds a fresh app, so it is read on first use.

    Pass `reset_cache=True` when the app may already have cached the flag.
    """
    app.state.db.client.collection(FEATURE_FLAGS_COLLECTION).document(name).set(data)
    if reset_cache:
        reset_flag_cache(app)


def seed_all_flags(app):
    """Switch every registered flag on for everyone, as local stacks do."""
    for name in FLAG_NAMES:
        put_flag(app, {"enabled": True}, name)
