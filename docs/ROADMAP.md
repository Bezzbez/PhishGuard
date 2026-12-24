# PhishGuard roadmap

**Current slice:** none. All five slices are approved (Slice 5 on 2026-12-23). The second sign-in step from the backlog is built and waits for approval. The rules were improved from 19 confirmed misses and flag 10.8% of a final test on unread emails (`docs/evaluation/BASELINE.md`). A security and bug check and a live dashboard were added on 2026-12-23. The redesign (`docs/design/REDESIGN.md`) is built, except step 5 (threat network), which comes later. Steps 1 and 2 and the dashboard are approved (2026-12-23). The rest of step 3 and steps 4, 6 and 7 wait for approval. The NO-GO for machine learning stays until a new test on unseen emails meets the targets in section 2

Each slice ends with something usable. Do not start the next slice until the current one meets its "Done when" list and the project owner approves. Section numbers refer to `SPEC.md`.

## Slice 1: Analyze one email

The core product, running locally with no accounts and nothing saved.

- [x] Repository setup: git, `.gitignore`, `.env.example`, lock files, linters, basic CI
- [x] Email parser with limits and warnings (3)
- [x] Header, reported authentication, URL, attachment and content rules (4.1 to 4.5)
- [x] Risk engine with versioned config (6)
- [x] Synthetic sample emails: phishing, legitimate and malformed
- [x] Evaluation script and first rules-only baseline on public data (2, 7)
- [x] Design direction agreed (12)
- [x] Analysis page: upload or paste, then the explained result

**Done when**
- Uploading a sample `.eml` in the browser shows a verdict with evidence.
- Malformed and oversized files give a clear message.
- The no-network test passes.
- The baseline is recorded, and the targets in section 2 are confirmed or revised.
- The app listens on `127.0.0.1` only.

## Slice 2: Accounts and history

- [x] PostgreSQL in Docker, migrations
- [x] Background worker
- [x] Login, sessions, roles, first-administrator script (9)
- [x] User management and audit log
- [x] Saved analyses, history, deletion and retention (8, 10)
- [x] Outlook `.msg` support (own bounded reader, no library)
- [x] QR code decoding in the isolated process (4.6)
- [x] Opt-in DKIM verification (4.2, 5)

**Done when**
- The permission matrix passes for every role and endpoint.
- A restart loses no saved analysis or queued job.
- A correctly signed test email verifies, and a modified copy fails.
- Raw emails are deleted after analysis by default.

## Slice 3: Machine learning, honestly evaluated

- [x] Dataset origin and license review (7)
- [x] Cleaning, near-duplicate removal, source-separated splits
- [x] Train and compare the baselines
- [x] Source-leakage test and manual error review
- [x] Capped ML contribution: tested, and left out of the risk engine because it missed the target in section 2
- [x] `docs/evaluation/MODEL_EVALUATION.md`

**Done when**
- One command reproduces the published metrics.
- The report compares rules, ML and hybrid on unseen sources.
- ML is in the score only if it met the target in section 2. A documented negative result also completes this slice.

## Slice 3b: Better rules

Added by the owner on 2026-12-23, because the rules catch about 6% of phishing from new collections.

- [x] Second, stronger model tested and left out of the score (`docs/evaluation/MODEL_EVALUATION.md`)
- [x] A damaged encoded header no longer stops the analysis
- [x] French wording rules, beside the English ones
- [x] Gaps found by reading errors: failed payments, full mailboxes, parcels, crypto wallets, inheritance and donation letters
- [x] Measure on fresh emails (`docs/evaluation/BASELINE.md`)

**Done when**
- Recall on fresh English and French phishing is clearly higher, with false positives at 2% or less in every collection.

## Slice 4: Investigations

- [x] Cases, assignment, notes, status history, sharing with viewers (8)
- [x] Analyst verdicts and disagreement report (6)
- [x] Indicators, sightings across emails, allowlist
- [x] Batch analysis (3): several files or a CSV, at most 100 emails
- [x] Administrator setting to keep raw emails for a limited time (10), moved from Slice 2
- Dropped: the URLhaus feed (5), see the decision log
- [x] HTML, PDF and JSON reports; CSV batch summary and indicator export

**Done when**
- An analyst can go from a batch upload to a closed case with a report, covered by an end-to-end test.
- Hostile email content is inert in every export format.
- A viewer cannot reach anything not shared with them.

## Slice 5: Polish and release

- [x] Dashboard (8)
- [x] 3D shield with fallbacks (12)
- [x] Accessibility and performance pass
- [x] Security review against section 11 (fixed: request bodies had no limit before sign-in, and many sign-ins at once could fill the memory)
- [x] CI builds the frontend and both containers
- [x] Production Docker Compose with health checks and unprivileged containers
- [x] README with real screenshots, architecture, evaluation results and limitations
- [x] `docs/`: architecture (including database and threat model), installation, user guide, development and testing; API reference generated from OpenAPI
- [x] `SECURITY.md`, `CONTRIBUTING.md` and `CHANGELOG.md`
- [x] `LICENSE`: MIT

**Done when**
- A new user can go from cloning the repository to analyzing a sample using only the README.
- All tests and security checks pass in CI.
- Every number and screenshot in the README comes from the real application.

## Backlog (after v1)

Worth doing, deliberately postponed:

- [x] Second sign-in step (9): app codes, recovery codes, can be required for everyone
- Passkeys (WebAuthn), which a fake sign-in page cannot pass on
- Threat network linking emails, domains, senders and cases: step 5 of the redesign, later. The database holds no real connections yet
- More opt-in intelligence sources, such as hash reputation
- Mailbox or "report phishing" button integration
- QR codes inside PDFs
- Content rules for more languages, such as Arabic
- System monitoring page (v1 has health checks and logs)
- Notification center (search moved into step 3 of the redesign)
- Self-service password reset by email
- STIX 2.1 export (not built in Slice 4)

Rejected: the 3D globe (no reliable location data) and automatic retraining on uploads (attackers could poison it).

## Decision log

| Date | Decision | Reason |
|---|---|---|
| 2026-12-22 | Build in working slices, not backend first | Problems show up early |
| 2026-12-22 | External lookups off by default | They can alert the attacker |
| 2026-12-22 | PostgreSQL only, with no SQLite or Redis | Fewer moving parts and no test mismatch |
| 2026-12-22 | Server-side sessions, not JWTs | Immediate revocation |
| 2026-12-22 | Upload raw bytes, not a multipart form | The email never touches the disk, and other websites cannot send it |
| 2026-12-22 | Added checks beyond SPEC section 4: recipient's address in links, sender posing as the recipient's organization, public hosting, website system folders, document lures, look-alike letters in text | The first baseline missed 89% of phishing without them. Approved by the owner |
| 2026-12-23 | New lures only count when a link leaves the sender's domain, or with a form or file | A real "payment failed" notice would otherwise be rated HIGH |
| 2026-12-23 | The second model (multilingual-e5-small) also stays out | With acceptable false alarms it adds little (7.7% against 5.2%). It needs modern legitimate training email |
| 2026-12-23 | No machine learning in the score | On unseen collections it did not beat equally sensitive rules (16.5% against 16.3%) and raised over 2% false alarms |
| 2026-12-22 | Keep the 85% recall target although rules alone reach 46% on the holdout | Owner decision; Slice 3 measures rules and ML together |
| 2026-12-22 | "Examination table" interface: the email as a light sheet with findings tied to it | Shows evidence in place instead of describing it. Design choice delegated by the owner |
| 2026-12-22 | Router, form and motion libraries are not installed yet | One page does not need them |
| 2026-12-22 | Two database accounts: an owner for migrations and a restricted one for the app | The app cannot change audit entries, delete users or alter tables |
| 2026-12-22 | The app still listens on 127.0.0.1 only, even with login | Other computers need HTTPS, which comes with the production setup in Slice 5 |
| 2026-12-22 | Login is limited per account and address together, and per address | Guessing is slowed without letting an attacker lock a user out everywhere |
| 2026-12-23 | Notes, verdicts and case history can only be added, never edited or deleted | An investigation must stay a reliable record. The app's database account has no right to change them |
| 2026-12-23 | A viewer of a case also reads its notes, verdicts and history, but not who else it is shared with | They need the reasoning. Other readers are not their business |
| 2026-12-23 | No URLhaus feed | It lists malware downloads and refuses phishing pages, needs a personal key and is free only for not-for-profit use. Owner decision |
| 2026-12-23 | A trusted domain never hides findings about links, files, wording or imitation, and a trusted sender needs a valid DKIM signature | Anyone can write any address into From |
| 2026-12-23 | The recipient's address and domain are never stored as indicators | They identify the victim, not the attacker |
| 2026-12-23 | Kept originals can be examined again but not downloaded | A download would put a live phishing email on somebody's computer |
| 2026-12-23 | PDF reports are drawn with ReportLab (BSD) as plain strings, with the DejaVu fonts inside the project | No HTML engine that could load what an email names. Text in other scripts appears as codes in the PDF |
| 2026-12-23 | Charts are plain HTML and CSS, not Recharts | Keyboard use, the strict content policy, and one dependency less |
| 2026-12-23 | The shield uses three.js without React Three Fiber | 8 packages fewer for one object |
| 2026-12-23 | One image runs the API, the worker and the migrations; the second one is the HTTPS proxy | One thing to build and update, and content rules stay in one place |
| 2026-12-23 | The production worker has no internet access unless `deploy/lookups.yaml` is added | It reads hostile emails, so an exploited parser could not send anything out |
| 2026-12-23 | The proxy makes its own certificate by default | Works on an internal network and contacts nobody |
| 2026-12-23 | MIT license | Chosen by the owner |
| 2026-12-23 | NO-GO for more machine learning. Check the labels and improve the rules instead | Too few modern normal emails, unchecked labels, one fresh phishing source: `docs/evaluation/DATA_FEASIBILITY.md`. Owner decision |
| 2026-12-23 | Rules written from confirmed misses, but none against plain advertising | Advertising is not a detection target, and catching it would flag real newsletters |
| 2026-12-23 | The second sign-in step uses app codes (TOTP), not SMS, email or passkeys | Needs no outside service and works with any phone. Passkeys resist phishing but need a stable host name and trusted certificate, which a first installation often lacks |
| 2026-12-23 | The second step is optional until an administrator requires it | Existing users are not locked out by an update. The guide recommends requiring it |
| 2026-12-23 | A page that refreshes itself does not keep a session alive | The live dashboard would otherwise cancel the sign-out after inactivity |
| 2026-12-23 | In production the worker and the API share no network | An exploited email parser cannot send requests to the API |
| 2026-12-23 | Deleting an original email removes one copy, not those kept with other people's analyses, and the page says so | Nobody should delete a colleague's evidence |
| 2026-12-23 | The key for the second step is not in the database, and the worker never gets it | A stolen backup or an exploited email parser does not reveal the codes |
| 2026-12-23 | Redesign: the lit bench dashboard with a wide, grouped menu | Chosen by the owner from two directions |
| 2026-12-23 | Low is grey, and stands beside "It does not mean the email is safe" | In the final test the rules rated 77% of fresh phishing Low. Owner decision |
| 2026-12-23 | Everyone who can read a result can see the rule weights | Results show them already, and the rules file is public. Owner decision |
| 2026-12-23 | The threat network waits | No real connections to show. Owner decision |
| 2026-12-23 | Base UI for tabs and tooltips, when a page first needs them | MIT, 5 packages, accessible. The browser's own dialogs and selects need no library. Approved by the owner |
| 2026-12-23 | Rule improvements stay separate from the redesign, and the targets are not lowered to pass | Owner decision |
| 2026-12-23 | A click in History and in a case shows a preview first, and the second click opens the result | 20 emails need 20 actions and no page change instead of 39 actions and 39 page changes. Opening every full result with the mouse takes one more click per email |
| 2026-12-23 | 3D only where it helps: a glass shield at sign-in and a small scanning scene during an examination. Glow only there | A globe, 3D charts and an animated GO / NO-GO would show invented data or make numbers harder to read. Approved by the owner |
| 2026-12-24 | Specification and roadmap are in `docs/`, measurements in `docs/evaluation/`. Screenshots that no page uses stay out of the repository | A shorter first page on GitHub, and 9 MB less to download |
