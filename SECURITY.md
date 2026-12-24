# Security policy

## Reporting a problem

Please do not open a public issue for a security problem. Use **Security > Report a vulnerability** on
the project's GitHub page, if it is available there, or contact the maintainer privately.

Include what an attacker can do, the steps, and the version. Do not attach a real email: make up a small
one that shows the problem.

PhishGuard is maintained without a guaranteed response time. Only the newest version gets fixes.

## What counts

- An email, file or image that runs code, escapes its process, or makes PhishGuard contact something.
- Email content that becomes active in the interface or in a report.
- Reading or changing something your role should not allow.
- Email content, passwords or tokens in the logs.

A missed phishing email or a false alarm is not a vulnerability. A normal issue is welcome, without
private data.

## Known limits

- The second sign-in step is optional until an administrator requires it. A fake sign-in page that passes
  a code on at once can still get in: passkeys, which prevent that, are not supported.
- Nobody outside the project has reviewed the security. Keep PhishGuard on an internal network or behind
  a VPN.
- PhishGuard does not encrypt its database. Encrypt the disk of the server.
- Pillow, which reads images for the QR check, has a known problem without a fix in `ImageMath`
  (CVE-2026-137940). PhishGuard never uses that part, and images are read in a confined process.

The [threat model](docs/ARCHITECTURE.md#threat-model) lists the defenses and what remains.
