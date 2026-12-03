"""Load runtime settings through the real environment source in isolation."""

import os
from unittest.mock import patch

from onolys_api.utils.config import Settings


def settings_from_env(environ: dict[str, str]) -> Settings:
    with patch.dict(os.environ, environ, clear=True):
        return Settings.from_env()
