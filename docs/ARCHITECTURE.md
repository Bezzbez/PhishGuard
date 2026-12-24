# Architecture

[SPEC.md](SPEC.md) says what PhishGuard must do. This page says how it is built.

```mermaid
flowchart LR
    B[Browser] -->|HTTPS| P[Proxy: Caddy]
    P --> A[API: FastAPI, also serves the interface]
    A --> D[(PostgreSQL)]
    W[Worker] -->|takes jobs, saves results| D
    W --> E[One process per email: engine]
    E --> Q[Confined process: QR codes]
    W -. optional .-> N[DNS server, for DKIM keys]
```

On your own computer there is no proxy: `python -m app` starts the API on 127.0.0.1 and one worker.

## What happens to an email

1. The browser sends the raw bytes. The API checks the session, the role and the size, and puts the email
   in the `jobs` table. It never touches a disk outside the database.
2. A worker takes the job (`FOR UPDATE SKIP LOCKED`) and starts a new process for this one email, with a
   time limit.
3. The engine parses, runs the checks and adds up the score. It is pure Python without database or web
   code. The same email, versions and settings give the same result.
4. The worker saves the result with short excerpts and deletes the email, unless an administrator
   chose to keep emails for some days.

## Code

| Folder | Holds |
|---|---|
| `backend/app/engine` | Parsing, checks and scoring. Weights and limits are in `rules.toml` |
| `backend/app/qr` | The confined QR reader |
| `backend/app/services` | Business logic and every per-object access check |
| `backend/app/api` | Requests and answers, roles |
| `backend/app/worker` | The queue, clean-up and heartbeat |
| `backend/app/reports` | PDF, HTML and JSON reports |
| `frontend/src/features` | One folder per page area. API types are generated |
| `ml` | Measuring the rules, and the model that is not in use |
| `deploy`, `Dockerfile`, `compose.production.yaml` | The server installation |

## Database

```mermaid
erDiagram
    users ||--o{ sessions : has
    users ||--o{ analyses : submits
    analyses ||--o{ findings : has
    analyses ||--o{ urls : has
    analyses ||--o{ attachments : has
    analyses ||--o{ verdicts : "gets from analysts"
    analyses ||--o| originals : "may keep"
    analyses }o--o{ cases : "case_analyses"
    cases ||--o{ case_notes : has
    cases ||--o{ case_events : has
    analyses }o--o{ indicators : "indicator_sightings"
    users ||--o{ shares : "may read"
    batches ||--o{ batch_items : has
```

Also: `jobs`, `login_attempts`, `password_reset_tokens`, `login_challenges`,
`second_factors`, `recovery_codes`, `allowlist_entries`, `options`, `worker_status`
and `audit_events`. Every change is an Alembic migration in `backend/migrations`.

The web app uses the account `phishguard_app`, which cannot change saved results, findings or audit
events. Only migrations and the command line use the owner account.

## Threat model

**Attackers write the input.** Assume that every uploaded email was made to attack PhishGuard itself.

| Threat | Defense |
|---|---|
| Stolen session, guessed password | Random session tokens stored as hashes, `__Host-` cookie, Argon2id, second sign-in step with codes that work once, limits per account and address |
| Another website acts for you | CSRF token, `SameSite` cookie, cross-site requests refused, host name checked |
| Email content runs in the browser or a report | Never shown as HTML, links rewritten, strict content policy, escaped CSV, HTML and PDF |
| A hostile email crashes or blocks the server | One process per email with a time limit, limits for parts, depth and links, limited request sizes |
| A hostile image attacks the decoder | Separate process with limits for memory, time and pixels, no network where the system allows it |
| A stolen database backup | Passwords and tokens are stored as hashes, and second-step secrets are encrypted with a key kept outside the database. Email content is not encrypted |
| An exploited parser spreads | Container without rights, with a read-only disk and no way to the internet. It never gets the owner password or the second-step key |
| Someone reads what they should not | Every object is checked in the backend, and tested for every request and role. Unknown and forbidden look the same |
| Lookups warn the attacker | No links are opened. The DKIM lookup is off by default |
| Someone denies what they did | Audit log that the web app cannot change |
| A manipulated dependency | Lock files with hashes, images and CI actions pinned, automatic audits |
| Forged `Authentication-Results` | Shown as "reported", and counted only for servers you configured |

**What remains:**

- Whoever controls the server or the database can read everything, including kept emails, which are not
  encrypted by PhishGuard. Encrypt the disk.
- An exploited worker could still read and change data in the database that the web account may use.
- The connection between the containers and the database is not encrypted. It stays inside one computer.
- On Windows without containers, the QR process is confined less strictly than on Linux.
- An attacker can read the public rules and write around them. That is one reason why the verdict is
  advice and never blocks an email.

## Decisions

The [decision log](ROADMAP.md#decision-log) gives the reason for each choice.
