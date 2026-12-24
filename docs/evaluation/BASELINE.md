# How well the rules work

The current rules config is `2026.12.23-3`, which has only been run on our own samples and tests (see
below). This table is for `2026.12.23-1`, measured on 2026-12-23 with `ml/evaluation/run_rules.py`. "Flagged" means
HIGH or CRITICAL. Raw output, including how often each rule fired: `ml/evaluation/results/`.

| Split | Phishing flagged | False alarms |
|---|---|---|
| dev (used for tuning) | 67.3% (432 of 642) | 0.31% (5 of 1,639) |
| holdout (newer, same collections) | 51.1% (432 of 846) | 0.04% (1 of 2,472) |
| **final (fresh emails, measured once)** | **9.9% (157 of 1,578)** | **0% (0 of 335)** |
| Target (SPEC section 2) | 85% or more | 2% or less |

**The recall target is clearly missed on fresh collections.**

## Final test on emails nobody had read (`2026.12.23-2`)

On 2026-12-23 the rules were fixed and then measured once with `ml/evaluation/run_sealed.py` on the 1,318
files that Phishing Pot added after the version used everywhere else. All were sent in 2026. One exact copy
was removed. The emails stayed in memory, and nobody read them.

| Emails | Flagged | 95% interval | MEDIUM or higher |
|---|---|---|---|
| **All** | **10.8% (142 of 1,317)** | 9.2 to 12.6% | 22.8% |
| English | 14.9% (127 of 854) | 12.6 to 17.4% | 19.8% |
| French | 8.1% (5 of 62) | 2.7 to 17.8% | 17.7% |
| Other languages | 2.7% (10 of 371) | 1.3 to 4.9% | 28.3% |
| Too short to tell | 0% (0 of 30) | 0 to 11.6% | 50.0% |
| One email per template | 16.9% (90 of 533) | 13.8 to 20.3% | 27.4% |

- **The 85% target is far away.** The earlier fresh sample of this source gave 13.4% for English with the
  older rules. Those were other emails, so the difference does not measure the improvement.
- The labels are the publisher's. In the label check, a person confirmed only 14 of 22 emails of this
  source as phishing. If that share held here and no flagged email was advertising, recall on real phishing
  would be about 17%. This is a rough estimate from a small sample.
- It contains no normal emails, so it says nothing about false alarms.
- This test is used up. The next final number needs emails that arrive later.

Counts: `ml/evaluation/results/rules-sealed.json`.

## What reading 19 missed emails changed (`2026.12.23-2`)

On 2026-12-23 one person labeled emails, and we read the 19 phishing emails that the rules had missed.
About 8 of them look like ordinary advertising (casinos, gadgets, insoles), so no rule was written for
those. New or extended: IP addresses written as one octal number, the recipient's own domain with a prefix
in the sender's name, Microsoft 365 starter addresses, sender domains that cannot exist, support numbers
from somebody who claims a brand, documents that are really web pages, complaints with a threat, pressure
combined with a story, and codes to scan. An address such as `ann@gmail.com` in the text no longer counts
as claiming to be Google.

| Emails | Flagged before | Flagged now |
|---|---|---|
| The 19 emails that were read | 0 | 6 |
| Phishing Pot, not read | 12 of 107 | 13 |
| Nazario 2025, not read | 237 of 479 | 240 |
| PhishPLENS phishing, not read | 62 of 373 | 65 |
| PhishPLENS normal | 2 of 135 | 1 |

**The gain on emails nobody read is small: 311 to 318 of 959 (32.4% to 33.2%).** Rules written from a few
examples mostly catch those examples. This is no independent test: some of these emails were used for
tuning before, and Nazario 2025 is no longer a clean holdout, because two of its emails were read. Normal
emails were only checked on these 135, whose labels are doubtful, and on our own samples. The other normal
collections were not measured with this version. Counts:
`ml/evaluation/results/rules-2026.12.23-2-approved-samples.json`.

## What the security check changed (`2026.12.23-3`)

A review of the parser found normal wording that raised alarms, and tricks that hid an email from the rules.
Fixed false alarms: "I have access to your computer" from a colleague, "Heritage" as a story about a
fortune, "your new account details" as a changed bank account, and newsletters whose text was counted as
hidden. Fixed tricks: named body parts, repeated or relative link addresses, content that only Outlook
shows, and links in a second text part.

**The effect on real emails is not measured.** The collections were deleted from this computer, and the
final test can only be used once. Both kinds of change can move the numbers above in either direction.

## What the better rules changed

French wording, new themes (failed payments, mailbox warnings, parcels, crypto wallets, prizes,
fortunes from strangers, extortion), 25 more brands and new weights. Both columns were measured on the
same emails. "Before" is the current engine with the new parts switched off, so it is slightly too
good.

| Emails | Flagged before | Flagged now | MEDIUM or higher now |
|---|---|---|---|
| Phishing Pot, fresh sample, English | 7.7% | **13.4%** (106 of 792) | 29.0% |
| Phishing Pot, fresh sample, French | 2.6% | **6.6%** (5 of 76) | 23.7% |
| Sicurre, synthetic French phishing | 0% | **5.6%** (5 of 90) | 60.0% |
| Sicurre, synthetic French legitimate | 0% | 0% (0 of 30) | 6.7% |
| Python lists, legitimate | 0% | 0% (0 of 305) | 0.3% |
| PhishPLENS phishing, English (used for tuning) | 19.5% | 35.6% (42 of 118) | 56.8% |
| PhishPLENS legitimate (used for tuning) | 1.5% | 1.5% (2 of 135) | 14.8% |
| Apache lists, legitimate (used for tuning) | 0% | 0% (0 of 1,818) | 2.6% |

Sicurre has only texts, without a sender. The rules rarely reach HIGH from wording alone, on purpose.

## How far to trust this

- **The legitimate fresh email is easy.** It is mostly technical discussion. PhishPLENS is the only
  modern everyday mail, and its English part has 2 false alarms in 69 emails (2.9%), above the target.
  Expect more than 2% on account notices.
- **Many Phishing Pot emails are advertising** (casinos, insurance), which PhishGuard does not look
  for. That lowers the 9.9%.
- **There are only 76 real French phishing emails here**, and no real French legitimate mail except 6
  messages. The French rules are tested least.
- **A lure only counts when a link leaves the sender's own domain**, so that real payment notices are
  not rated HIGH. Criminals who link to the domain they send from avoid that part.
- Recall falls from 2024 (55.3%) to 2025 (47.5%), so the rules age.
- No email had verified authentication, because no server is configured as trusted and the DKIM
  lookup was off.

## What the rules still miss

Other languages, short messages without any pressure, purchase orders and quotations, copies of real
order confirmations that link to the real shop, and wording nobody wrote down yet.

## Earlier results

| Rules config | dev | holdout |
|---|---|---|
| First version | 11.1% | not measured |
| `2026.12.22-3` | 56.7% | 46.2% |
| `2026.12.23-1` | 67.3% | 51.1% |
| `2026.12.23-2` | not measured | not measured |
| `2026.12.23-3` | not measured | not measured |
