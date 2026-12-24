# PhishGuard

PhishGuard examines a suspicious email and tells you how risky it is, **and why**. Every finding points
at the exact words, link or file that caused it, and every result says what could not be checked.

It runs on your own computer or server. Emails are never sent to anyone, and links in them are never
opened.

![An email rated Critical, with each finding connected to its evidence](docs/images/result.png)

**[Watch the demo](docs/demo.mp4)** (1 minute 27 seconds, no sound).

## What it does

- **Examines** `.eml` and Outlook `.msg` files, pasted emails, plain text, and up to 100 emails at once.
- **Checks** the sender, reported and verified authentication, links, attachments, QR codes in images,
  and wording in English and French. The [specification](docs/SPEC.md) describes every check.
- **Explains** each finding: the evidence, what to do, and why it might be harmless.
- **Organizes** the work: history with search, cases with notes and reports (PDF, HTML, JSON),
  indicators shared between emails, trusted domains and a dashboard.
- **Controls access**: a second sign-in step, three roles, sharing with viewers, and an audit log of
  sign-ins, changes and exports.

| A case | The dashboard |
|---|---|
| ![A case with three emails](docs/images/case.png) | ![The dashboard with a line for every email and the next email to decide](docs/images/dashboard.png) |

The pictures and the video show the real application with the made-up emails from
[samples/](samples/). For the dashboard, those emails were copied to different days.

## How good is it?

Honest answer: **it misses most phishing that looks different from what it was built on.** Use it to
examine an email you already find suspicious, not as a filter.

| Test emails | Phishing rated High or Critical | Normal emails wrongly rated so |
|---|---|---|
| Same collections as the rules were tuned on, but newer | 51.1% (432 of 846) | 0.04% (1 of 2,472) |
| Fresh collections, measured once with the previous rules | 9.9% (157 of 1,578) | 0% (0 of 335) |
| **Newest phishing, from 2026, measured once with the current rules** | **10.8% (142 of 1,317)** | not measured |
| Target | 85% or more | 2% or less |

- Many of the fresh "phishing" emails are casino and insurance advertising, which PhishGuard does not
  look for. Among the English ones, 13.4% are rated High or Critical.
- On everyday account notices, expect a little more than 2% false alarms.
- **"Low" never means "safe".** It means that the checks found little.
- A machine learning model was built and tested, but it did not earn a place in the score.

Details: [how well the rules work](docs/evaluation/BASELINE.md) and [the model evaluation](docs/evaluation/MODEL_EVALUATION.md).

## Try it on your computer

You need [Docker](https://docs.docker.com/get-started/get-docker/),
[uv](https://docs.astral.sh/uv/getting-started/installation/) and
[Node.js](https://nodejs.org/) 26. Start Docker, then:

```sh
cd frontend
npm ci
npm run build
cd ../backend
uv sync
uv run python -m app.cli setup
docker compose up -d --wait
uv run python -m app.cli migrate
uv run python -m app.cli create-admin --email admin@example.test --name "Admin"
uv run python -m app
```

1. Open the link that `create-admin` printed and choose a password. The email address is only your
   sign-in name. Nothing is sent to it.
2. Sign in, and click one of the example emails.

The next time, only `docker compose up -d --wait` and `uv run python -m app` are needed.

This version answers your own computer only. **To let other people use it**, follow the
[installation guide](docs/INSTALLATION.md): it adds HTTPS and locked-down containers.

## Documentation

| | |
|---|---|
| [User guide](docs/USER_GUIDE.md) | Reading a result, cases, roles |
| [Installation](docs/INSTALLATION.md) | A server for a team, updates and backups |
| [Architecture](docs/ARCHITECTURE.md) | Parts, database and threat model |
| [Development](docs/DEVELOPMENT.md) | Tests, adding a rule, measuring |
| [API reference](docs/API.md) | Every request and who may use it |
| [Security policy](SECURITY.md) | Reporting a problem, known limits |
| [Contributing](CONTRIBUTING.md) | How to help |
| [Changes](CHANGELOG.md) | What each version added |
| [Specification](docs/SPEC.md) and [roadmap](docs/ROADMAP.md) | What it must do, what is next, and why things were decided |

## What is where

```text
backend/    The API, the worker and the command line (Python)
  app/engine/   Detection rules: pure Python, no database and no web
  migrations/   Database changes
  tests/
frontend/   The interface (TypeScript, React)
  src/          One folder per feature
  e2e/          Browser tests
ml/         Scripts that measure the rules and train the tested model
samples/    Made-up emails for the tests and the demo
docs/       Guides, measurements (evaluation/) and design notes (design/)
deploy/     HTTPS proxy settings for a server
```

## Known limits

- It cannot verify SPF or DMARC from a file, because the address that delivered the email cannot be
  trusted. DKIM can be verified, but only when an administrator turns on the DNS lookup.
- Attachments are not opened. Their names, sizes and first bytes are checked, and images are searched
  for QR codes. QR codes inside PDF files are not found.
- Wording rules know English and French only.
- The second sign-in step uses codes from an app. A fake sign-in page can still pass such a code on, and
  nobody outside the project has reviewed the security, so keep PhishGuard on an internal network.
- The rules are public. A careful attacker can read them and write around them.

## License

PhishGuard is available under the [MIT License](LICENSE). The fonts used in PDF reports have
[their own license](backend/app/reports/fonts/LICENSE.txt), and so do the packages PhishGuard depends on.
The evaluation scripts download email collections with separate terms: see
[ml/DATASETS.md](ml/DATASETS.md). One of them does not allow commercial use.
