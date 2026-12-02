"""Where the MITI evaluation keeps its fixtures and schemas, found through the public `Engine`."""

from onolys_engine import Engine

MITI_DIR = Engine.load("miti").folder
FIXTURES = MITI_DIR / "fixtures"
REPORT_SCHEMA = MITI_DIR.parents[1] / "shared" / "schemas" / "report.schema.json"
