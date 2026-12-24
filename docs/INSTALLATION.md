# Installation for a team

This sets up PhishGuard on one computer (the server) so that others can open it in their browser over
HTTPS. To try it alone, the [README](../README.md) is enough.

**Keep it on your internal network**, or behind a VPN for people outside. PhishGuard has a second
sign-in step (step 6), but nobody outside the project has reviewed its security, and it holds parts of
real emails.

## 1. Before you start

- A computer with [Docker](https://docs.docker.com/get-started/get-docker/) and Docker Compose 2.24 or
  newer, about 4 GB of free memory and 5 GB of free disk space. Ports 80 and 443 must be free.
- A name for the server, such as `phishguard.example.com`, that points to it in your DNS. A fixed IPv4
  address works too.

## 2. Settings

Create a file named `.env` in the project folder. On Linux or macOS:

```sh
echo "PHISHGUARD_DB_OWNER_PASSWORD=$(openssl rand -hex 24)" >> .env
echo "PHISHGUARD_DB_APP_PASSWORD=$(openssl rand -hex 24)" >> .env
echo "PHISHGUARD_SECRET_KEY=$(openssl rand -hex 32)" >> .env
echo "PHISHGUARD_PUBLIC_HOST=phishguard.example.com" >> .env
chmod 600 .env
```

On Windows, `uv run python -m app.cli setup` (from `backend/`) writes the two passwords and the key. Add the
`PHISHGUARD_PUBLIC_HOST` line with a text editor.

`PHISHGUARD_PUBLIC_HOST` is exactly what people type after `https://`, in lower case and without a
port. PhishGuard refuses to start with a missing name or key, or a short password. All other settings are
optional: see [.env.example](../.env.example).

## 3. Start

```sh
docker compose -f compose.production.yaml up -d --build --wait
docker compose -f compose.production.yaml run --rm migrate create-admin --email admin@example.com --name "Admin"
```

The second command prints a link, valid for 24 hours, to choose the administrator's password. The
tables are created and updated by themselves at every start.

This installation has its own database. Accounts and analyses from a trial on the same computer are
not copied.

## 4. The certificate

The certificate proves to browsers that they reached your server. `PHISHGUARD_TLS` in `.env` decides
where it comes from.

**A. PhishGuard makes its own (the default).** Works everywhere and contacts nobody. Browsers warn
until each computer trusts it. Copy the root certificate from the server, then install it as a trusted
root authority on the computers, for example with a group policy:

```sh
docker compose -f compose.production.yaml cp proxy:/data/caddy/pki/authorities/local/root.crt phishguard-root.crt
```

Do not teach people to click the warning away: that is what phishing pages ask for. The file is not
secret, but the `certificates` volume holds its private key, so protect access to the server.

**B. Your organization's certificate.** Put `cert.pem` and `key.pem` in a folder named `certs`,
readable by user ID 10001, and create `compose.override.yaml`:

```yaml
services:
  proxy:
    volumes: ["./certs:/certs:ro"]
```

Add `PHISHGUARD_TLS=/certs/cert.pem /certs/key.pem` to `.env`, and
`-f compose.production.yaml -f compose.override.yaml` to every command.

**C. Let's Encrypt.** Set `PHISHGUARD_TLS` to an email address. Let's Encrypt must then reach the server
from the internet, which this guide advises against, and the name of the server becomes public.

## 5. Check it

Open `https://` and the name in a browser, sign in and examine an example email. On the Dashboard, an
administrator sees whether the worker is running.

```sh
docker compose -f compose.production.yaml ps
docker compose -f compose.production.yaml logs --tail 50
```

All services should be "healthy", except `migrate`, which stops after its work. Logs contain IP
addresses, but no email content and no passwords.

## 6. Require the second sign-in step

With it, a stolen password alone is not enough. An administrator first sets it up for themselves: click
your name at the top, then **Set it up**. After that, turn on **Require it for everyone** in Settings.
People without it can then only set it up, and nothing else.

It needs an authenticator app on a phone. PhishGuard contacts nobody for it. The clock of the server
must be right, because codes change every 30 seconds.

## Everyday work

**Update.** Make a backup, get the new version, and repeat the first command of step 3. If it asks for
`PHISHGUARD_SECRET_KEY`, add that line from step 2 to `.env`.

**Back up** (Linux and macOS). The file contains parts of real emails, so store it like them:

```sh
docker compose -f compose.production.yaml exec -T db pg_dump -U phishguard_owner -Fc phishguard > phishguard.dump
```

Also keep a copy of `PHISHGUARD_SECRET_KEY` from `.env`, but not next to the backup. Without the key,
the second step of everyone in a restored database has to be removed and set up again.

**Restore** into the same version of PhishGuard. This replaces everything in the database:

```sh
docker compose -f compose.production.yaml stop api worker
docker compose -f compose.production.yaml exec -T db pg_restore -U phishguard_owner -d phishguard --clean --if-exists < phishguard.dump
docker compose -f compose.production.yaml up -d --wait
```

**A forgotten password.** An administrator creates a new link on the Users page. If no administrator can
sign in, run `create-admin` with another address.

**A lost phone.** A recovery code signs the person in once. Without one, an administrator clicks
**Lost phone** next to their name on the Users page. If the only administrator lost theirs:

```sh
docker compose -f compose.production.yaml run --rm migrate reset-second-step --email admin@example.com
```

**Trusted mail servers.** Set `PHISHGUARD_TRUSTED_AUTHSERV_IDS` to the name that your own mail server
writes in `Authentication-Results`. Otherwise SPF, DKIM and DMARC results are shown but do not count.

**DKIM lookups.** The worker, which reads hostile emails, has no way to the internet. The optional DKIM
check needs DNS. To allow it, add `-f deploy/lookups.yaml` after `-f compose.production.yaml` in every
command, then turn the check on in Settings. If you can, limit the worker to your DNS server with your
firewall. The Settings page explains what an attacker could learn.

## Good to know

- With Docker Desktop on Windows or macOS, every visitor can appear with the same IP address. The
  sign-in limit then counts all failed attempts together: after 30 in 15 minutes, everybody waits. Correct
  passwords do not count. Raise
  `PHISHGUARD_LOGIN_MAX_PER_IP` or use a Linux server.
- After the first visit, browsers insist on HTTPS for that name for a year.
- `docker compose -f compose.production.yaml down` stops PhishGuard and keeps the data. Adding `-v`
  **deletes the database and the certificates**.
