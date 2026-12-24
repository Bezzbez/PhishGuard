# PhishGuard v1 specification

## 1. Product

**User:** a SOC analyst, or an IT person at a small organization, who receives a reported email and must decide whether it is phishing.

**Core job:** turn a suspicious email into a verdict the analyst can check and defend within a couple of minutes.

**What makes it worth using:** every verdict shows its evidence, what could not be checked, and why it might be wrong. Detection quality is measured and published, including the failures.

**Not in v1:** mailbox integration, blocking email in transit, multi-tenancy, attachment sandboxing. See the backlog in `ROADMAP.md`.

## 2. Detection targets

These are starting targets. Confirm or revise them once the Slice 1 rules have a measured baseline, and record any change here with the reason.

An email counts as "flagged" when it is rated HIGH or CRITICAL.

| Measure | Target |
|---|---|
| False positives on legitimate email from a held-out source | 2% or less |
| Recall on phishing from a held-out source | 85% or more |
| Hybrid engine compared with rules only | Better recall at the same false positive rate, or ML stays out of the score |
| Time to analyze a typical email (under 1 MB) | Under 3 seconds |
| Same input and same versions | Identical result |

## 3. Input

| Input | Slice |
|---|---|
| `.eml` upload | 1 |
| Raw email source, pasted | 1 |
| Plain text, pasted (content and URL checks only) | 1 |
| Outlook `.msg` upload | 2 |
| Batch: several files, or a CSV of emails | 4 |

Default limits, all configurable: 25 MB per file, 100 MIME parts, 10 levels of nesting, 500 URLs, 100 files per batch, 30 seconds per analysis. When a limit truncates an analysis, the result says so.

Malformed emails produce a partial result with parser warnings, not a crash. Labeled CSV datasets for training go through the `ml/` pipeline, never through the web app.

An email forwarded inline loses its original headers. Detect likely forwards, warn the analyst and ask for the original file. When the original is attached as `message/rfc822`, offer to analyze that instead.

## 4. Analysis

### 4.1 Headers
From, Reply-To and Return-Path mismatches; display-name impersonation; an email address inside the display name; Received-chain anomalies; Message-ID and Date anomalies. A mismatch alone is weak evidence, because newsletters and mailing services cause them routinely.

### 4.2 Authentication
Keep these two kinds of evidence visually and logically separate:

- **Reported:** SPF, DKIM, DMARC and ARC results claimed by headers. Anyone can forge headers in an uploaded file. They carry weight only when an administrator has configured the receiving server's ID as trusted *and* the topmost `Authentication-Results` header matches it. Even then, label them "reported, not verified".
- **Verified:** DKIM signatures checked cryptographically against the original bytes, using the opt-in DNS lookup in section 5. Then check whether the signing domain aligns with the From domain.

Rules:
- Statuses: PASS, FAIL, SOFTFAIL, NEUTRAL, NONE, TEMPERROR, PERMERROR, UNKNOWN, NOT CHECKED.
- A DKIM failure on an old, forwarded or modified email is weak evidence: keys rotate and content changes.
- A DKIM pass proves which domain signed the message, not that the message is safe.
- SPF cannot be verified from an uploaded file, because the connecting IP address cannot be trusted. Say so in the interface.

### 4.3 URLs
Extract from text, HTML links, forms and QR codes. Check: displayed text versus real destination, IP-address hosts, shorteners, `@` in the authority part, punycode and mixed-script lookalikes, similarity to a configurable brand list, brand names in subdomains, unusual schemes, heavy encoding and open-redirect patterns.

Determine the registered domain with a bundled Public Suffix List that never updates itself at runtime. Unwrap known link rewriters (such as Microsoft Safe Links) by decoding the string only.

Label structural findings "suspicious structure", never "known malicious".

### 4.4 Attachments
Filename, extension, declared type, type detected from the leading bytes, size and SHA-256. Flag double extensions, type mismatches, right-to-left override characters, executable, script, disk-image and shortcut files, macro-capable Office types, HTML attachments and archives.

### 4.5 Content
Look for combinations, not single keywords: urgency with a credential request, payment change with a new bank account, or a claimed brand with an unrelated sender domain. Also check generic greetings, hidden text, embedded forms, image-only messages, callback phishing (a phone number with an invoice or subscription scare) and business email compromise (executive name, external address, payment or gift-card request).

Rules support English and French in v1. For other languages, say that content analysis was limited.

### 4.6 QR codes
Decode QR codes in image attachments and inline images, then treat the result as an extracted URL.

This means decoding untrusted images, so run it in a separate process with time, memory and pixel limits and no network access. If the decoder fails, record "not checked" and continue. QR codes inside PDFs are not covered in v1, and the result says so when a PDF is attached.

## 5. External lookups

The only lookup is **off by default**, enabled by an administrator, and audit logged.

| Lookup | What leaves the system | Risk to explain in the settings page |
|---|---|---|
| DKIM public key (DNS) | The selector and signing domain | The attacker may control that domain's DNS and learn the email is being analyzed |

Validate the domain and selector syntax, use a configured resolver, and set strict timeouts and response limits. 

The URLhaus feed planned here was dropped in Slice 4. It lists malware downloads and does not accept phishing pages, it needs a personal key, and its free use is limited to not-for-profit purposes ([API](https://urlhaus.abuse.ch/api/), [terms](https://abuse.ch/terms-of-use/), read on 2026-12-23).

## 6. Risk engine

Each finding has: rule ID, category, severity, description, evidence, source, confidence, recommended action and common innocent explanations.

Score from 0 to 100:

1. Each rule has a documented weight in the versioned config.
2. Findings with the same root cause form a group. Only the strongest in each group counts fully, so one trick cannot inflate the score.
3. Each category has a maximum contribution.
4. Verified evidence, such as an aligned DKIM pass, can lower the impersonation score only. It never cancels a malicious link or attachment.
5. ML adds a capped amount. It can never produce HIGH or CRITICAL by itself.

Classes: LOW, MEDIUM, HIGH, CRITICAL, and INSUFFICIENT EVIDENCE when too little could be checked to support LOW.

CRITICAL needs strong findings from at least two categories.

Each result stores the rule, config and model versions that produced it. The interface shows the score, the main contributors, the evidence, what was not checked, possible innocent explanations and recommended actions.

**Analyst feedback:** analysts can record their own verdict (phishing, legitimate, spam, unsure) with a reason. It never changes the original result and never trains a model automatically. It feeds a disagreement report used to improve the rules. The newest verdict on each analysis counts there, and flagged spam counts as a false alarm.

## 7. Machine learning

Baselines: TF-IDF with Logistic Regression and with Naive Bayes, in scikit-learn.

**The main trap:** public phishing and legitimate emails usually come from different sources and periods. A model can score 98% by recognizing the source, not the phishing. Therefore:

- Candidate datasets: Nazario phishing corpus, SpamAssassin public corpus, Enron, CEAS 2008. Confirm origin, license and availability before using each, and record them in `ml/DATASETS.md`.
- Spam is not phishing. Do not merge the labels.
- Remove source fingerprints: headers, mailing-list footers, dataset-specific names, dates and domains.
- Remove duplicates and near-duplicates *before* splitting, and keep each group on one side of the split.
- Headline metrics come from **sources the model never saw**. Random-split results may be shown beside them only to expose the gap.
- Test for leakage: if a classifier can easily identify the source from the cleaned text, say so in the report.
- Tune with grouped cross-validation on training data only.
- Report precision, recall, F1, ROC-AUC, the confusion matrix, the false positive rate, and rules-only versus ML-only versus hybrid.
- Review errors by hand and publish representative false positives and false negatives.
- Old corpora do not represent modern phishing. State this limitation prominently.

Save each model with its dataset hashes, config, metrics and library versions. Load only model files built by this project, checked against a recorded SHA-256, because pickle-based files can execute code. If no valid model exists, analysis still works and shows "ML not available".

## 8. Application features

### Analysis workspace (Slice 1)
Verdict and top reasons first, then expandable sections for sender, authentication, URLs, attachments, content, ML and limitations. Evidence can be copied in defanged form.

### History (Slice 2)
Server-side search, filters (date, risk, status), sorting, pagination, confirmed deletion and CSV export of the filtered results. Uploading an identical file (same SHA-256) shows the earlier result, but only if the user may see it.

### Investigations (Slice 4)
Group one or more analyses into a case with an assignee, notes and status: NEW → UNDER REVIEW → REVIEWED → CLOSED, with reopening allowed. Record who changed what and when. A closed case is read-only until it is reopened. Notes and verdicts are never edited or deleted, only added.

### Indicators (Slice 4)
Domains, URLs, sender addresses and file hashes seen in analyses, with first and last seen, source, related cases and a classification (malicious, suspicious, benign, unknown) set by an analyst. Shows when a new email shares an indicator with an earlier one. The interface says that these are emails examined here, not an external list. The addresses and domains of all recipients (To, Cc and Bcc) are never stored as indicators, and are cut out of links.

Analysts can allowlist a trusted registered domain with a reason and an expiry date, at most one year ahead. This suppresses noise but never hides findings about links, files, wording or imitation. A trusted sender counts only when a DKIM signature confirms it, because anyone can write any address into From.

Export selected indicators as CSV, and as STIX 2.1 if time permits.

### Reports (Slice 4)
One investigation report as HTML and PDF, plus JSON export, and a CSV summary for batches. Each contains the case ID, timestamp, email metadata, authentication, URL and attachment findings, explanations, risk assessment, recommended actions, notes and limitations. Personal data is limited to what the case needs. Escape all email content, and make the PDF renderer unable to load any network or local resource. In CSV exports, neutralize cells that a spreadsheet would run as formulas.

All three formats come from one typed model that cleans every text field: addresses are defanged and invisible characters appear as codes. A report names its creator but not the recipients or who can read the case. Very long cases are shortened, and the report says what was left out.

### Dashboard (Slice 5)
Totals by risk class, volume over time, risk distribution, top triggered rules, suspicious URLs, authentication failures, attachment warnings, recent and open cases, analyst disagreement rate, and system status (API, database, worker, model, version). Date filters, tooltips, legends and CSV export. Real data only, with a useful empty state.

## 9. Users and access

| Action | Viewer | Analyst | Administrator |
|---|---|---|---|
| Read analyses and cases shared with them | Yes | Yes | Yes |
| Read all analyses and cases | No | Yes | Yes |
| Submit, annotate, manage cases, export | No | Yes | Yes |
| Delete an analysis | No | Own only | Yes |
| Manage users, settings and lookups; read the audit log | No | No | Yes |

- No public registration. A command-line script creates the first administrator, and administrators create other users.
- Passwords use Argon2id. An administrator resets a password by issuing a single-use, expiring link.
- Second sign-in step: a code from an authenticator app (TOTP), or a single-use recovery code. Everyone can turn it on, and an administrator can require it for everyone. A code works once, wrong codes are limited per user, and the secrets are encrypted with a key that is not in the database. An administrator or the command line can remove a lost second step.
- Sessions are opaque random tokens, stored hashed in PostgreSQL and sent in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie. Chosen over JWTs because they can be revoked immediately. Rotate at login and on role change, with idle and absolute expiry.
- State-changing requests need a CSRF token.
- Rate limit login by account and by IP address, without letting an attacker lock a user out permanently.

Until Slice 2 adds login, the app must listen on `127.0.0.1` only.

## 10. Architecture

```mermaid
flowchart LR
    UI[React app] -->|/api, session cookie| API[FastAPI]
    API --> SVC[Services: access checks, transactions]
    SVC --> DB[(PostgreSQL)]
    SVC -->|queue job| DB
    WORKER[Worker process] -->|claim job| DB
    WORKER --> ENGINE[Detection engine: parse, analyze, score]
    WORKER --> QR[QR decoder: isolated, no network]
    ENGINE --> ML[ML model, read-only]
    WORKER -. opt-in .-> EXT[DKIM DNS]
```

One backend codebase with two processes: API and worker. In Slice 1 the API runs the engine directly, in a separate process with a timeout. The worker arrives in Slice 2.

| Area | Choice | Reason |
|---|---|---|
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2, Alembic | Python's email and ML libraries |
| Database | PostgreSQL everywhere, including tests | SQLite behaves differently and hides bugs |
| Jobs | PostgreSQL table with `FOR UPDATE SKIP LOCKED` | Avoids Redis at this scale |
| Progress | Polling | Simplest reliable option for short jobs |
| Frontend | React, TypeScript, Vite, Tailwind, React Router, TanStack Query, React Hook Form, Zod | Common, well-supported stack |
| Charts, icons | Own HTML and CSS charts, Lucide | Full keyboard use without another library |
| 3D | three.js, lazy-loaded | Used for the shield only. React Three Fiber would add 8 packages for one object |
| Server installation | Docker Compose, Caddy for HTTPS | Certificates without extra tools |
| Tooling | uv, Ruff, mypy, Pytest; ESLint, Vitest, Playwright | |

The development machine has Python 3.14, Node 26 and Docker, and no local PostgreSQL, so PostgreSQL runs in Docker. Use Python 3.14 everywhere if all dependencies support it, otherwise 3.13 everywhere.

```
backend/app/{api,auth,services,db,worker}
backend/app/engine/{parsing,headers,urls,attachments,content,scoring}
backend/app/qr            reads QR codes in a separate, confined process
backend/{tests,migrations}
frontend/src/{app,components,features,lib}
ml/{training,evaluation}
samples/          synthetic demo emails
docs/
```

### Main tables
`users`, `sessions`, `password_reset_tokens`, `login_challenges`, `second_factors`, `recovery_codes`, `jobs`, `analyses`, `findings`, `urls`, `attachments`, `verdicts`, `cases`, `case_analyses`, `case_notes`, `case_events`, `shares`, `indicators`, `indicator_sightings`, `allowlist_entries`, `batches`, `batch_items`, `originals`, `model_versions`, `settings`, `worker_status`, `audit_events`.

Roles are a constrained column on `users`; a separate table adds nothing with three fixed roles. The database account used by the app can insert audit events but cannot update or delete them.

### Relationships and constraints
- `users` 1–n `sessions`, `analyses` (submitter), `verdicts`, `case_notes`, `case_events`
- `analyses` 1–n `findings`, `urls`, `attachments`, `verdicts`; these are deleted with the analysis
- `analyses` n–n `cases` through `case_analyses`; `cases` 1–n `case_notes`, `case_events`
- `indicators` n–n `analyses` through `indicator_sightings`
- `shares` gives one viewer access to exactly one analysis or one case (check constraint)
- `analyses` n–1 `model_versions`, nullable when ML was not used
- Unique: user email (case-insensitive), indicator type plus normalized value, analysis plus case
- Check constraints: roles, risk classes, statuses, score from 0 to 100
- Indexes: `analyses` on creation date, risk class, submitter and file SHA-256; `indicators` on type and value; `jobs` on status and creation date; every foreign key
- Users with history are deactivated, not deleted. Audit events survive the deletion of what they describe.

### Data retention
- The raw email is held only while the job runs, then deleted. Keeping it is an administrator setting, off by default, with a maximum age of 90 days. A kept email can be examined again but never downloaded, and turning the setting off deletes all of them. Without it, re-analysis needs a new upload.
- Stored evidence is limited to short excerpts. Attachment contents are never stored.
- Analyses expire after 180 days by default, configurable. Analyses in an open case are kept.

### API
All under `/api/v1`. Roles follow section 9. Exact request and response schemas are Pydantic models, published through OpenAPI as each slice is built.

| Endpoints | Minimum role |
|---|---|
| `POST /auth/login`, `POST /auth/login/code`, `POST /auth/password-reset` | None (rate limited) |
| `POST /auth/logout`, `GET /auth/me`, `/auth/second-step` | Any |
| `POST /analyses`, `POST /analyses/batch`, `POST /analyses/batch/csv`, `GET /batches`, `GET /batches/{id}` | Analyst |
| `GET /retention`, `GET /analyses/{id}/original`, `POST /analyses/{id}/examinations` | Analyst |
| `DELETE /analyses/{id}/original` | Analyst (own), administrator (any) |
| `GET /analyses`, `GET /analyses/{id}`, `GET /jobs/{id}` | Viewer (shared only; jobs: own only) |
| `DELETE /analyses/{id}` | Analyst (own), administrator (any) |
| `POST /analyses/{id}/verdicts`, `POST /analyses/{id}/shares`, `GET /disagreements`, `GET /people` | Analyst |
| `GET /cases`, `GET /cases/{id}` | Viewer (shared only) |
| `POST /cases`, `PATCH /cases/{id}`, `POST /cases/{id}/notes`, `POST /cases/{id}/shares`, `PUT` and `DELETE /cases/{id}/analyses/{id}` | Analyst |
| `GET /cases/{id}/report?format=html\|pdf\|json` | Viewer (shared only) |
| `GET /indicators`, `GET` and `PATCH /indicators/{id}`, `GET /analyses/{id}/indicators`, `/allowlist` | Analyst |
| `GET /stats`, `GET /exports/{type}` | Analyst |
| `GET /rules`, `GET /quality` | Any signed-in user. Viewers get no counts |
| `/users`, `/settings`, `GET /audit`, `GET /status` | Administrator |
| `GET /health` | None (up or down only; details need administrator) |

List endpoints are paginated with a maximum page size. Errors share one format with a request ID and never include stack traces. Return 404, not 403, for objects a user may not know exist.

### Frontend
- `features/` holds one folder per area (analysis, history, cases, indicators, dashboard, admin), each with its own pages, components and API hooks. `components/` holds shared design-system parts only.
- Server data lives in TanStack Query, filters and pagination in the URL, and everything else in local state. No global state library.
- Route guards improve navigation only; the backend decides access.

### Audit events
Login success and failure, logout, user creation, role change, password reset, analysis creation and deletion, case changes, sharing, report generation, exports, batches, indicator classification, re-examination and deletion of kept emails, allowlist and settings changes. Store who, what, when and the object ID, never email content.

### Configuration
Environment variables with a documented `.env.example`. Separate development and production settings. Production refuses to start with a missing host name or a weak or repeated database password. There is no debug mode to forget. The server installation runs from `compose.production.yaml`: every container is unprivileged and read-only, and only the proxy is reachable.

## 11. Threat model

The most unusual risk: attackers choose the input. Assume every uploaded email was written to attack PhishGuard itself.

| STRIDE | Threat | Main defense |
|---|---|---|
| Spoofing | Stolen session, password guessing | Hashed revocable sessions, Argon2id, second sign-in step, rate limits |
| Spoofing | Forged authentication headers earn trust | Reported and verified evidence kept separate |
| Tampering | Injection through email content (XSS, SQL, CSV formulas, PDF) | Escaping, no raw HTML, strict CSP, parameterized queries, safe exports |
| Tampering | Malicious model file | Hash check, no model uploads |
| Tampering | Cross-site request forgery | CSRF tokens, SameSite cookies |
| Tampering | Path traversal through filenames | Server-generated storage names; original names are display text only |
| Tampering | Vulnerable dependency | Lock files, automated audits |
| Repudiation | Denied administrative action | Append-only audit log |
| Information disclosure | Reading another user's object | Per-object checks, tested for every endpoint |
| Information disclosure | Lookups alert the attacker (SSRF, DNS) | No fetching, lookups off by default |
| Denial of service | MIME bombs, slow regular expressions, huge images | Limits, timeouts, isolated processes, regex tests on hostile input |
| Elevation of privilege | Exploiting a parser or decoder | Unprivileged containers, read-only filesystem, no network for the QR decoder |

An attacker can also read the public rules and write around them. Document this; it is one reason verdicts are advice, not automatic blocking.

## 12. Interface

**Feel:** a calm, dense, precise instrument for reading evidence. The verdict and its reasons dominate the page and everything else is quieter.

- Dark theme: near-black and graphite surfaces, off-white text, muted slate for secondary text, one restrained cyan accent for actions, and violet for decisions by a person.
- Red, orange, yellow and grey mean the rating by the rules only: Critical, High, Medium and Low. Low is grey, because green would say "safe". Never use color alone: pair it with a label or icon.
- Errors, success messages and delete buttons have no hue, so nobody takes them for a rating.
- Beside every Low verdict: "Low means the rules found little or nothing. It does not mean the email is safe."
- A sender check that no trusted server and no DKIM check confirmed is shown as "not checked", never as passed.
- Inter for the interface, JetBrains Mono for headers, URLs and hashes.
- Prefer tables and aligned rows to grids of cards. No glass effects, neon glow or decorative gradients, except in the sign-in shield and the scanning scene.
- Design loading, empty, error and partial-result states for every view.
- WCAG 2.2 AA contrast, full keyboard use, visible focus, reduced-motion support.
- Optimized for desktop and usable on a phone.
- Application shell: collapsible sidebar, breadcrumbs, user menu and page-level actions. Navigation shows only what exists.
- Confirm destructive actions, and use toasts for outcomes that have no other visible result.

**Design direction (chosen 2026-12-22, the owner delegated the choice): the examination table.**

- The email lies on the dark bench as one light sheet. It is the only bright surface, so the evidence is what the eye finds first.
- Findings are numbered by strength. Each number appears on the exact words, link or file that triggered it, and a line joins the open finding to its evidence.
- The score is drawn as a ruler made of the findings, each as wide as the points it adds, with the class limits marked.
- The verdict is one very large word. Everything else stays quiet, with square corners and no cards.

### 3D shield (Slice 5)
A glass shield on the sign-in page of wide screens. In the analysis view, a geometric one whose facets represent the check categories and light up from **real** results. It is never the only way to read a result.

Lazy-loaded, paused when hidden, with a static image for reduced motion, missing WebGL or weak hardware. It must not delay the page becoming usable.

### Scanning scene
One small 3D envelope and a line of light, shown only while an email is really being examined. The same loading rules as for the shield. It never delays the result and shows no progress that the server does not report.

There is no globe: PhishGuard has no reliable location data, so one would be decoration or fiction.

## 13. Testing

- **Engine:** synthetic emails for every rule, legitimate look-alikes, malformed MIME, encodings, limits, and property-based tests that the parser never crashes.
- **Regression:** a fixed sample set with expected findings, so a weight change shows exactly which verdicts moved.
- **API:** a role-by-endpoint permission matrix, sessions, CSRF, rate limits and migrations.
- **Network:** a test that fails if analyzing an email opens any connection while lookups are off.
- **Frontend:** component tests for logic, and Playwright for the main journeys, with accessibility checks.
- **Security tools in CI:** Bandit, Ruff security rules, `pip-audit`, `npm audit` and secret scanning.
