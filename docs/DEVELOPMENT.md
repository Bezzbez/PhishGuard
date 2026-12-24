# Development

Set up as described in the [README](../README.md). All commands are listed in
[CLAUDE.md](../CLAUDE.md#commands).

For work on the interface, run `uv run python -m app` in `backend/` and `npm run dev` in `frontend/`, then
open http://127.0.0.1:5173.

## Tests

| What | Where | Command |
|---|---|---|
| Engine, API, permissions, migrations | `backend/tests` | `uv run pytest` |
| Logic of the interface | `frontend/src/**/*.test.ts(x)` | `npm test` |
| Whole journeys in a browser, with accessibility checks | `frontend/e2e` | `npm run build`, then `npm run e2e` |
| The server installation, over HTTPS | `backend/tests/production_smoke.py` | See the `containers` job in [ci.yml](../.github/workflows/ci.yml) |

Tests use their own databases and never touch your data. PostgreSQL must be running. Browser tests need
`npx playwright install chromium` once.

## Adding or changing a rule

1. Write the check in `backend/app/engine`. It returns the evidence that triggered it. No evidence, no
   finding.
2. Add its text to `scoring/catalog.py`: what it means, what to do, and when it is harmless.
3. Add weight and severity to `rules.toml` and raise the version there.
4. Add one test that triggers it and one legitimate email that must not.
5. Run `uv run python -m tests.record_samples` and read the changed verdicts in the diff.
6. Measure with `run_rules.py --split dev`. Look at the other splits only when you are finished.
   Otherwise they stop telling you anything about new emails.

Regular expressions run on hostile text. Avoid nested repetition, and add them to the test with hostile
input.

## Changing the API or the database

- After an API change: `npm run types` in `frontend/`, and
  `uv run python -m app.openapi reference > ../docs/API.md` in `backend/`. In Windows PowerShell, use Git
  Bash for the second one. A test fails if you forget it.
- Every new request needs a line in the permission matrix in `backend/tests`. A test fails if one is
  missing.
- After a change in `models.py`, draft a migration and review it by hand, including the rights of
  `phishguard_app`.

## Test emails

Commit only made-up emails with reserved names (`example.com`, `.test`). The evaluation scripts download
real phishing to `ml/data`, which Git ignores. Do not open those files in an email program or browser. See
[ml/DATASETS.md](../ml/DATASETS.md).
