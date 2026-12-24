# API reference

Generated from the code. Do not edit it by hand: run `uv run python -m app.openapi reference`.
The exact request and answer formats are in [openapi.json](../frontend/openapi.json).

- Sign in with `POST /api/v1/auth/login`. It sets a session cookie and answers with `csrf_token`.
- Send that value as the `X-CSRF-Token` header with every request that changes something.
- Emails are sent as raw bytes with the type `application/octet-stream`.
- Errors always look like `{"code": "…", "message": "…", "request_id": "…"}`.
- "Any signed-in user" does not mean everything: viewers only see what was shared with them. For
  anything else the answer is 404, as if it did not exist.

## Analyses

| Request | What it does | Who may use it |
|---|---|---|
| `POST /api/v1/analyses` | Submit one email or text | Analyst |
| `GET /api/v1/jobs/{job_id}` | Get job | Any signed-in user |
| `GET /api/v1/analyses` | List analyses | Any signed-in user |
| `GET /api/v1/analyses/{analysis_id}` | Get analysis | Any signed-in user |
| `DELETE /api/v1/analyses/{analysis_id}` | Delete analysis | Analyst |
| `GET /api/v1/exports/analyses` | The filtered history as CSV | Analyst |

## Accounts

| Request | What it does | Who may use it |
|---|---|---|
| `POST /api/v1/auth/login` | Sign in with a password | Everyone, without signing in |
| `POST /api/v1/auth/login/code` | The second step: a code from the app | Everyone, without signing in |
| `POST /api/v1/auth/logout` | Logout | Any signed-in user |
| `GET /api/v1/auth/me` | Me | Any signed-in user |
| `GET /api/v1/auth/second-step` | Is my second sign-in step on? | Any signed-in user |
| `POST /api/v1/auth/second-step` | Get a secret for an authenticator app | Any signed-in user |
| `POST /api/v1/auth/second-step/confirm` | Turn the second step on with a first code | Any signed-in user |
| `POST /api/v1/auth/second-step/recovery-codes` | Replace all recovery codes | Any signed-in user |
| `POST /api/v1/auth/second-step/off` | Turn the second step off | Any signed-in user |
| `POST /api/v1/auth/password-reset` | Choose a password with a link | Everyone, without signing in |
| `GET /api/v1/users` | List users | Administrator |
| `POST /api/v1/users` | Create user | Administrator |
| `PATCH /api/v1/users/{user_id}` | Change user | Administrator |
| `POST /api/v1/users/{user_id}/password-link` | Create password link | Administrator |
| `DELETE /api/v1/users/{user_id}/second-step` | Remove a lost second step | Administrator |
| `GET /api/v1/settings` | Read settings | Administrator |
| `PUT /api/v1/settings` | Change settings | Administrator |
| `GET /api/v1/audit` | Audit log | Administrator |
| `GET /api/v1/health` | Is the service up? | Everyone, without signing in |

## Batches

| Request | What it does | Who may use it |
|---|---|---|
| `POST /api/v1/analyses/batch` | Announce several emails | Analyst |
| `POST /api/v1/analyses/batch/csv` | Submit a CSV file of emails | Analyst |
| `GET /api/v1/batches` | Batches, newest first | Analyst |
| `GET /api/v1/batches/{batch_id}` | Get batch | Analyst |
| `GET /api/v1/exports/batches/{batch_id}` | The summary of a batch as CSV | Analyst |

## Cases

| Request | What it does | Who may use it |
|---|---|---|
| `GET /api/v1/cases` | List cases | Any signed-in user |
| `POST /api/v1/cases` | Create case | Analyst |
| `GET /api/v1/cases/{case_id}` | Get case | Any signed-in user |
| `PATCH /api/v1/cases/{case_id}` | Change case | Analyst |
| `POST /api/v1/cases/{case_id}/notes` | Add note | Analyst |
| `PUT /api/v1/cases/{case_id}/analyses/{analysis_id}` | Add to case | Analyst |
| `DELETE /api/v1/cases/{case_id}/analyses/{analysis_id}` | Remove from case | Analyst |
| `POST /api/v1/cases/{case_id}/shares` | Let a viewer read a case | Analyst |
| `DELETE /api/v1/cases/{case_id}/shares/{user_id}` | Unshare case | Analyst |
| `POST /api/v1/analyses/{analysis_id}/shares` | Share analysis | Analyst |
| `DELETE /api/v1/analyses/{analysis_id}/shares/{user_id}` | Unshare analysis | Analyst |
| `POST /api/v1/analyses/{analysis_id}/verdicts` | Add verdict | Analyst |
| `GET /api/v1/people` | Active users, to assign or share with | Analyst |
| `GET /api/v1/disagreements` | Where analysts and rules differ | Analyst |

## Detection

| Request | What it does | Who may use it |
|---|---|---|
| `GET /api/v1/rules` | List rules | Any signed-in user |
| `GET /api/v1/quality` | Read quality | Any signed-in user |

## Indicators

| Request | What it does | Who may use it |
|---|---|---|
| `GET /api/v1/indicators` | List indicators | Analyst |
| `GET /api/v1/indicators/{indicator_id}` | One indicator with its emails and cases | Analyst |
| `PATCH /api/v1/indicators/{indicator_id}` | Classify indicator | Analyst |
| `GET /api/v1/analyses/{analysis_id}/indicators` | What this email shares with others | Analyst |
| `GET /api/v1/exports/indicators` | The filtered indicators as CSV | Analyst |
| `GET /api/v1/allowlist` | Trusted domains, with the expired ones at the end | Analyst |
| `POST /api/v1/allowlist` | Trust a registered domain | Analyst |
| `DELETE /api/v1/allowlist/{entry_id}` | Stop trusting | Analyst |

## Originals

| Request | What it does | Who may use it |
|---|---|---|
| `GET /api/v1/retention` | What happens to an uploaded email after its analysis? | Analyst |
| `GET /api/v1/analyses/{analysis_id}/original` | Is the original kept, and until when? | Analyst |
| `POST /api/v1/analyses/{analysis_id}/examinations` | Examine a kept email again | Analyst |
| `DELETE /api/v1/analyses/{analysis_id}/original` | Delete original | Analyst |

## Reports

| Request | What it does | Who may use it |
|---|---|---|
| `GET /api/v1/cases/{case_id}/report` | The report of a case as HTML, PDF or JSON | Any signed-in user |

## Stats

| Request | What it does | Who may use it |
|---|---|---|
| `GET /api/v1/stats` | Counts for the dashboard | Analyst |
| `GET /api/v1/exports/stats` | The numbers of the dashboard as CSV | Analyst |
| `GET /api/v1/status` | Is every part working? | Administrator |
