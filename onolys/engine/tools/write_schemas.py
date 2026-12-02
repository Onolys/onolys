"""Write the report and MITI result JSON schemas from their models.

Run from the repo root:  uv run --package onolys-engine python onolys/engine/tools/write_schemas.py
Prints both schemas; with `--write` it rewrites the files in `config/shared/schemas/`.
"""

import sys

from onolys_engine.implementation.report import model as report
from onolys_engine.implementation.scoring import result

WRITERS = (report, result)


def main(argv: list[str]) -> None:
    for module in WRITERS:
        if "--write" in argv:
            module.schema_path().write_text(module.schema_text())
        else:
            sys.stdout.write(module.schema_text())


if __name__ == "__main__":
    main(sys.argv[1:])
