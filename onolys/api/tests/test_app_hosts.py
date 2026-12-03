"""The API's app-host allow-list and the web's default list are one list kept in two languages."""

import re
from pathlib import Path

import pytest

from onolys_api.utils.constants import APP_HOSTS

pytestmark = pytest.mark.unit

WEB_CONSTANTS = Path(__file__).resolve().parents[2] / "web" / "src" / "constants.ts"


def test_web_default_app_hosts_equal_the_api_allow_list():
    declaration = re.search(r"export const DEFAULT_APP_HOSTS = \[([^\]]*)\]", WEB_CONSTANTS.read_text())
    assert declaration, "DEFAULT_APP_HOSTS not found in onolys/web/src/constants.ts"
    assert set(re.findall(r'"([^"]+)"', declaration.group(1))) == APP_HOSTS
