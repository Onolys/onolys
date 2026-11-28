"""Where the MITI evaluation keeps its fixtures and schemas, found through the public `Engine`."""

from onolys_engine import Engine

MITI_DIR = Engine.load("miti").folder
FIXTURES = MITI_DIR / "fixtures"
REPORT_SCHEMA = MITI_DIR / "schemas" / "report.schema.json"
