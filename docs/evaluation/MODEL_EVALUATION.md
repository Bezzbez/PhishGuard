# Model evaluation

Both experiments used rules config `2026.12.22-3`. The rules have improved since then
(`docs/evaluation/BASELINE.md`), so running the commands today gives somewhat different numbers. The downloaded
emails were deleted on 2026-12-23. The scripts download them again when needed.

**Result: the machine learning model stays out of the risk score.** On collections it had never seen,
it did not beat the rules at the same false alarm rate, which SPEC section 2 requires. PhishGuard
therefore ships without a model.

The test also showed that the rules catch far less on new collections (6%) than on the collection
they were tuned with (43 to 46%).

Measured on 2026-12-23 with rules config `2026.12.22-3`, scikit-learn 1.10.0 and Python 3.14. "Flagged"
means HIGH or CRITICAL. Every number except the hand counts under "Errors read by hand" comes from
`ml/evaluation/results/model.json`. To reproduce it, run this from `backend/`:

```
uv run --group ml python ../ml/training/experiment.py
```

## Main result: collections never used for training or tuning

3,329 emails: 1,615 phishing and 1,714 legitimate.

| | Phishing caught | False alarms |
|---|---|---|
| Rules | 6.1% (99) | 0.18% (3) |
| Model alone | 9.9% (160) | 0.76% (13) |
| Rules and model together (hybrid) | 16.5% (266) | **2.10% (36)** |
| Rules made as sensitive as the hybrid | 16.3% (263) | 1.93% (33) |
| Target | 85% or more | 2% or less |

The hybrid catches 3 more phishing emails than equally sensitive rules, and raises 3 more false
alarms. That is no real improvement, and it is over the false alarm limit.

| Collection | Emails | Rules | Model | Hybrid |
|---|---|---|---|---|
| Phishing Pot, caught | 1,261 | 5.5% | 8.6% | 15.5% |
| PhishPLENS phishing, caught | 354 | 8.5% | 14.7% | 20.1% |
| PhishPLENS legitimate, false alarms | 133 | 2.3% | 9.0% | 9.0% |
| Apache lists, false alarms | 1,581 | 0.0% | 0.1% | 1.5% |

- **PhishPLENS is the most realistic test**, because its phishing and legitimate emails come from the
  same inboxes. There the hybrid is worse than rules alone: 20.1% caught with 9.0% false alarms,
  against 22.9% with 6.8% for more sensitive rules. It has only 133 legitimate emails, so these rates
  are rough.
- **English emails only:** the hybrid catches 29.6% with 2.3% false alarms, and equally sensitive
  rules 22.7% with 2.2%. The model does help here, but false alarms are still over the limit.

## Why an easier test would have misled us

| Test | Model alone, phishing caught | False alarms |
|---|---|---|
| Random split of the training data | 98.4% | 1.0% |
| Other collections and years inside the training data | 91.1% | 1.0% |
| Newer emails from the same collections (holdout) | 70.9% | 0.0% |
| **Collections never seen** | **9.9%** | **0.8%** |

On the holdout the hybrid reaches 71.7%, against 43.3% for the rules. Reported alone, that would look
like a success.

**The model partly learns where an email comes from.** Names, dates, addresses, links and signatures
are removed before training. A simple classifier can still name the collection of a cleaned
legitimate email in 96% of cases (47% by always guessing the largest) and of a phishing email in 93%
(77% by guessing). The words that speak most for "legitimate" include "gas", "energy" and "power",
which is Enron's business and not a sign of honesty.

## Errors read by hand

Examples are paraphrased.

**False alarms:** 22 of the 37 hybrid false alarms and 22 of the 72 emails where the model wrongly
added points.
- Real account messages: a sign-in from a new device, a password reset, a two-factor reset, a notice
  about an inactive account. They use the same words as phishing.
- Polite requests for help on technical lists ("Dear team, please let us know, kind regards"),
  especially about upgrades.
- Unsubscribe requests with a legal notice at the end.

**Missed phishing:** 28 of the 1,542 misses at random, and 54 more that the model could read.
- **Other languages.** 49% of the Phishing Pot emails used and 66% of the PhishPLENS phishing were
  not recognized as English. The wording rules and the model only know English.
- **Advertising and scams.** In a random 40 readable Phishing Pot misses, 16 advertise casinos and 6
  insurance, health or membership offers. SPEC section 7 treats spam as something other than phishing,
  so part of this collection does not match what PhishGuard looks for.
- **Real gaps in the rules:** failed payments for cloud storage, crypto wallet warnings, parcel
  notices, full mailbox warnings, fake guest complaints, and letters about inheritances or donations.

## Method

- **Data:** origins and terms are in `ml/DATASETS.md`. Exact copies were removed everywhere.
  Near-duplicates (about 70% shared wording) were grouped before splitting, one email per group was
  kept, and groups present in training were removed from the tests.
- **Training:** 5,760 emails, 1,558 of them phishing. The model sees only cleaned words, and only
  English emails of at least 15 words. For other emails it adds nothing, and they stay in the results.
- **Models compared:** TF-IDF with logistic regression and with Naive Bayes, each with single words
  and with word pairs, and two settings each. The best on training collections left out of its own
  training was logistic regression on single words (C = 10). It caught 93.8% at 1% false alarms,
  against 91.2% for the best Naive Bayes.
- **Hybrid:** the model could add 15, 25, 35 or 40 points, always under the 45 needed for HIGH. The
  points (40) and the limit were chosen on training data with at most 1% false alarms.
- **The unseen collections were measured with these settings and nothing was adjusted afterwards.**

## Limits of this evaluation

- Most of the legitimate training email is over 20 years old, so "old" and "legitimate" overlap.
- PhishPLENS had its malicious links and attachments removed, which hides evidence from the rules.
- The Apache lists contain almost no newsletters, invoices or password resets.
- Old and public collections do not represent the phishing one organization receives today.
- We have now seen these unseen collections. If the rules are changed because of what we read here,
  the next honest test needs emails that nobody has looked at.

# Second model: a pretrained language model

**Result: clearly stronger than the first model, but it also stays out of the score.** Set strictly
enough for an acceptable number of false alarms, it adds little. Set loosely, it flags too many normal
account emails.

It turns each email into a vector with `multilingual-e5-small` (MIT license, 118 MB, about 100
languages, runs locally) and trains a logistic regression on it, with or without the evidence found
by the rules. Results are in `ml/evaluation/results/model2.json` and `model2-average-limit.json`:

```
uv run --group ml python ../ml/training/experiment2.py --final
uv run --group ml python ../ml/training/experiment2.py --final --average-limit
```

It was trained on Nazario, SpamAssassin, Enron, Apache and PhishPLENS. Every setting was chosen by
testing on collections left out of training. The final test has 1,298 fresh emails: a new Phishing Pot
sample, Python mailing lists and 120 synthetic French emails (Sicurre).

| | Strict limit | Loose limit |
|---|---|---|
| Allowed false alarms while tuning | 2% in every collection, or no more than the rules | 2% on average |
| Fresh phishing caught: rules alone | 5.2% (51 of 973) | 5.2% |
| **Fresh phishing caught: hybrid** | **7.7% (75)** | **21.4% (208)** |
| Fresh false alarms: hybrid | 0% (0 of 325) | 2.2% (7) |
| of these, on French legitimate email | 0 of 30 | **7 of 30** |
| PhishPLENS caught: rules / hybrid | 8.4% / 18.4% | 8.4% / 32.5% |
| PhishPLENS false alarms: rules / hybrid | 2.3% / 2.3% | 2.3% / **7.6%** |

- **The limit does not carry over to a new organization.** When PhishPLENS was left out of choosing
  the limit too, the hybrid flagged 34 to 35% of its legitimate email. In the table above, the
  PhishPLENS rows use a limit that was chosen partly with those emails, so they are optimistic.
- **More sensitive rules do as well on the fresh emails:** they catch 13.4% without any false alarm
  there, and 29.3% with 0.6%. The legitimate part of that test is easy, because it is mostly
  technical discussion.
- **The cause is missing data.** Almost none of the training email is modern legitimate mail such as
  sign-in alerts, receipts, newsletters or password resets, so the model reads "account message" as
  "phishing". A stronger model cannot fix that.
- **The rules catch none of the 90 French phishing texts.** They only know English wording, and these
  texts have no headers or links.

**The final test was used twice.** After the first look, a loading mistake was fixed that had dropped 89
of the 120 French texts, and the strict limit was added. The strict limit was a reaction to
PhishPLENS, not to the fresh emails, but the second look is no longer a perfectly blind test.

**What would change the decision:** a few thousand modern legitimate emails that may be used for
training. PrivacyMail (https://zenodo.org/records/6509751) has 500,000 newsletters, and its owners
grant access on request.
