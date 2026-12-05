# cost_report

Read-only report of real cloud cost per session, per active user and per month. Method, layers, config and limits: [Cost report reference](../../docs/onolys/reference/cost-report.md).

## Run

Use `uv`; plain `python3` lacks the dependencies.

```bash
uv run scripts/cost_report/cost_report.py --env prod --since 30d
uv run scripts/cost_report/cost_report.py --env all --month 2026-11 --csv out.csv
uv run scripts/cost_report/cost_report.py --env prod --scenario users=50,sessions=20,interviews=10,margin=70
uv run scripts/cost_report/cost_report.py --doctor
```

Needs Google application default credentials. Run `--doctor` first to check sources and to get workspace and project ids for `config.toml`. Flags and exit codes are in the reference page.

## Test

```bash
python3 -m unittest discover -s scripts/cost_report/tests
```
