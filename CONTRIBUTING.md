# Contributing

Thank you for helping. Three rules matter more than the rest:

1. **Never include a real private email**, dataset or secret. Make up test emails with `example.com` or
   `.test` names.
2. **PhishGuard never opens links or attachments** from an email and never sends email content anywhere.
   Changes that do will not be accepted.
3. **Be honest in the interface.** Every finding shows its evidence, missing evidence is "unknown", and
   nothing is shown that does not exist.

Before you start something larger, open an issue, so that nobody works in vain. Changes to the detection
targets, the scope or the architecture need agreement first.

For a change:

- Follow [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), and add tests.
- Run all tests and linters. CI runs the same ones.
- A change to a rule needs the measured result before and after.
- Check the license of a new package, and say why it is needed.
