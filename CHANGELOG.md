# Changes

## 0.1.0 (not released yet)

The first version.

- Examines `.eml` and `.msg` files, pasted emails and text, with evidence for every finding.
- Checks sender, authentication, links, attachments, QR codes, and wording in English and French.
- Optional DKIM verification over DNS, off by default.
- Accounts with three roles, sessions and an audit log.
- Second sign-in step with an authenticator app and recovery codes, which an administrator can require.
- History with search, batches, cases with notes and sharing, verdicts of analysts, indicators, trusted
  domains, and reports as PDF, HTML and JSON.
- Live dashboard with a line for every email, the newest warning that nobody has decided yet, and the latest emails.
- A 3D shield that shows the state of each check, and a 3D envelope while an email is being examined.
- Search for emails, cases and pages with `Ctrl K` on every page.
- A page with every rule, how often it matched and how often people disagreed, and a page with the measured detection
  quality, its targets and the NO-GO for machine learning.
- A menu with groups, breadcrumbs, and rating colors that color-blind people can tell apart. Low is grey and says
  that it does not mean safe.
- A preview of each email in History and cases, with the keyboard or the mouse, and the decision of a person in every
  list.
- A glass shield on the sign-in page, and the new design on indicators, trusted domains, users, audit log, settings and
  account. "Report" first shows what a report contains.
- Server installation with HTTPS and locked-down containers.
- A security and bug check of sign-in, permissions, email parsing, uploads, reports and the interface, with
  a test for each repaired problem.

Detection is well below its target on fresh emails: see [docs/evaluation/BASELINE.md](docs/evaluation/BASELINE.md).
