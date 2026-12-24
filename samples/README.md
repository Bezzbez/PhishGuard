# Sample emails

Every email here is synthetic, including `outlook-invoice.msg`, which the test helper `tests/msg_builder.py` wrote. The people are invented, domains are reserved (`example.com`, `.test`),
IP addresses come from documentation ranges, and attachments contain harmless text.

- `phishing/`: should be rated HIGH or CRITICAL
- `legitimate/`: look-alikes that should be rated LOW
- `malformed/`: damaged input. `not-an-email.eml` should be refused with a clear message.
