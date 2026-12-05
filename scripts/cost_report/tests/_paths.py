"""Put the script dir on sys.path so tests import `windows`, `cost_report`, ... directly.

Each test module starts with `import _paths  # noqa: F401` (works under
`python3 -m unittest discover -s scripts/cost_report/tests`, which puts this dir on sys.path).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
