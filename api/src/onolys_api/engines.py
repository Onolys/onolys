"""The loaded MITI evaluation used by the API."""

from functools import cache

from onolys_engine import Engine

MITI = "miti"


@cache
def miti_engine() -> Engine:
    """Load the MITI pipeline and protocol once."""
    return Engine.load(MITI)
