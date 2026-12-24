# PhishGuard

Self-hosted phishing email analysis for SOC analysts: upload an email, get an explained risk verdict backed by evidence.

- `docs/SPEC.md`: what to build, detection targets, architecture. Read the relevant section before starting a feature.
- `docs/ROADMAP.md`: build order and current status. Work on the current slice only.

## Safety rules (never break these)

- Never visit, resolve or fetch a URL or hostname extracted from an email. The only exceptions are the opt-in lookups in SPEC section 5, which are off by default.
- Never execute, open or unpack an attachment. The only content decoding allowed is QR reading from images, in the sandboxed worker described in SPEC section 4.6.
- Never render raw email HTML. Show extracted text, and show URLs defanged (`hxxps://example[.]com`) and unclickable.
- Never send email content, addresses or attachments to an external service.
- Never log email bodies, subjects, full addresses, passwords or tokens.
- Never commit secrets, real private emails or datasets. Test emails are synthetic and use reserved domains (`example.com`, `.test`).
- Enforce every permission in the backend, including per-object access. Hiding a button is not access control.
- Never train on uploaded emails.

## Honesty rules

- No fake data, placeholder statistics or controls that do nothing. If a feature does not exist yet, do not show it.
- Say a test passed only after running it. Report failures with their actual output.
- Never call the risk score a probability.
- Missing evidence is "unknown", never "malicious" and never "safe".
- Every finding must point to the evidence that triggered it.
- Report ML metrics only from the evaluation script, together with the dataset and split used.
- If a requirement is unsafe or impractical, say so and propose an alternative. Do not skip it silently.

## Code conventions

- Backend: business logic lives in services, not route handlers. Detection code is pure Python with no database or web imports, so it can be tested and evaluated alone.
- Rule weights and thresholds live in one versioned config file, not in the rules.
- Frontend: strict TypeScript, no `any`. API types are generated from the OpenAPI schema, not written by hand.
- Every database change goes through an Alembic migration.
- Pin dependencies with lock files. Check a package's license before adding it.
- Every detection rule needs at least one test that triggers it and one legitimate email that must not.

## Working method

- Work in small steps that leave the app runnable.
- Before finishing a slice: run all tests and linters, use the feature in the running app, and update `docs/ROADMAP.md`.
- At the end of a slice, report what works, the main files added or changed, design decisions, test results and known issues, then wait for approval.
- Ask before changing the architecture, the scope or the detection targets.

## Commands

Run these from `backend/`:

| Task | Command |
|---|---|
| Install | `uv sync` |
| First setup: write `.env` with random database passwords and a key | `uv run python -m app.cli setup` |
| Start PostgreSQL (needs Docker; tests need it too) | `docker compose up -d --wait` |
| Create or update the tables | `uv run python -m app.cli migrate` |
| Create an administrator and print their password link | `uv run python -m app.cli create-admin --email you@example.com --name "Your Name"` |
| Remove the second sign-in step of someone who lost their phone | `uv run python -m app.cli reset-second-step --email you@example.com` |
| Draft a migration after changing `app/db/models.py`, then review it | `uv run alembic revision --autogenerate --rev-id 0002 -m "what changed"` |
| Start the API on 127.0.0.1:8000 and one worker | `uv run python -m app` |
| Export the API schema | `uv run python -m app.openapi` |
| Update `docs/API.md` after an API change | `uv run python -m app.openapi reference > ../docs/API.md` |
| Server installation over HTTPS (from the project folder, see `docs/INSTALLATION.md`) | `docker compose -f compose.production.yaml up -d --build --wait` |
| Tests | `uv run pytest` |
| Lint, format, types | `uv run ruff check .`, `uv run ruff format .`, `uv run mypy` |
| Security checks | `uv run bandit -q -r app`, `uv run pip-audit --ignore-vuln CVE-2026-137940` (Pillow `ImageMath`, no fix yet; we never use it) |
| Accept changed sample results, then review the diff | `uv run python -m tests.record_samples` |
| Download the evaluation data | `uv run python ../ml/evaluation/datasets.py` |
| Evaluate the rules (tune on `dev` only) | `uv run python ../ml/evaluation/run_rules.py --split dev` |
| Train and evaluate the model (about 2 minutes, plus the first download) | `uv run --group ml python ../ml/training/experiment.py` |
| Train and evaluate the second model | `uv run --group ml python ../ml/training/experiment2.py --final` |
| Test the training and label review code | `uv run --group ml pytest ../ml/training ../ml/review` |
| Prepare emails for a person to label (offline page in `ml/data/review/`) | `uv run --group ml python ../ml/review/prepare.py` |

Run these from `frontend/`:

| Task | Command |
|---|---|
| Install | `npm ci` |
| Build (the API then serves the interface at http://127.0.0.1:8000) | `npm run build` |
| Development server, with the API also running | `npm run dev` |
| Regenerate API types after a backend change | `npm run types` |
| Lint, unit tests | `npm run lint`, `npm test` |
| Browser tests (build first) | `npm run e2e` |
