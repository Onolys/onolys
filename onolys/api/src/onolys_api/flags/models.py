"""Public flag shapes."""

from pydantic import BaseModel


class MeFlags(BaseModel):
    """The caller's resolved flags: one explicit bool per flag, so clients see typed names."""

    ai_interview: bool
    app_access: bool
    coding_miti: bool
