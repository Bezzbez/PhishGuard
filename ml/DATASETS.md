# Datasets

Used to measure the rules and to train and measure the machine learning model. Files are downloaded
to `ml/data/`, which git ignores, and checked against the SHA-256 in `ml/evaluation/datasets.toml`.
Terms were checked on 2026-12-22. Uploaded emails are never used. All downloaded
emails were deleted from this computer on 2026-12-23, because they contain live links, real
attachments and private mail. The
scripts download them again when they are needed.

| Dataset | Label | Origin | Terms | Use |
|---|---|---|---|---|
| Nazario phishing corpus, 2015 to 2025 | phishing | One researcher's inbox, sorted by hand. https://monkey.org/~jose/phishing/ | CC-BY-4.0, attribution to Jose Nazario | Training and measuring |
| SpamAssassin public corpus: easy ham, easy ham 2, hard ham (2002 to 2003) | legitimate | Public lists, newsletters and donated mail. https://spamassassin.apache.org/old/publiccorpus/ | Published for testing filters. Senders keep the copyright, so never redistribute the messages | Training and measuring |
| Enron email dataset, version of May 7, 2015: sample of 3,500 inbox emails | legitimate | Mail of about 150 Enron employees, around 2000 to 2002. https://www.cs.cmu.edu/~enron/ | Offered "as a resource for researchers". Real people's mail: never redistribute or quote it | Training |
| Phishing Pot: two samples of 1,500 emails, pinned commit | phishing | Honeypot addresses. https://github.com/rf-peixoto/phishing_pot | **CC BY-NC 4.0, non-commercial only** | Measuring only, never training |
| PhishPLENS (2022 to 2026) | both | University and private inboxes, Polish and English, pseudonymized. https://zenodo.org/records/23579138 | CC-BY-4.0, attribution to the authors | Measuring the first model, training the second |
| Apache mailing lists: 10 lists, June 2024 and June 2025 | legitimate | Public archives. https://lists.apache.org/ | Public archive. Senders keep the copyright, so never redistribute | Measuring the first model, training the second |
| Sicurre: 90 phishing and 30 legitimate French texts | both | Synthetic, made up by their author. The 24 spam texts are not used. https://huggingface.co/datasets/Mikolinton/sicurre-french-emails | CC-BY-4.0, attribution to the author | Final test |
| Python mailing lists: 3 lists, 4 periods of 2024 and 2025 | legitimate | Public archives. https://mail.python.org/archives/ | Public archive. Senders keep the copyright, so never redistribute | Final test |

If PhishGuard ever becomes a commercial product, remove Phishing Pot and measure again.

## Known weaknesses

- Most legitimate training mail is over 20 years old, and nearly all phishing is recent. A model can
  confuse "old" with "legitimate".
- PhishPLENS had its malicious links and attachments removed, so the rules see less than they would
  in a real email. It is still the most useful test, because both labels come from the same inboxes.
- Apache lists are modern but technical, with few newsletters, invoices or password resets.
- Phishing Pot contains several languages. The wording checks and the model only know English.

## Not used

- PrivacyMail (500,000 newsletters): its owners must grant access first. It has only newsletters, many
  in German, so it does not fill the gap. See `docs/evaluation/DATA_FEASIBILITY.md`, which covers 20 sources.
- "Phishing Email Curated Datasets" and its copies (AURA): they contain TREC 2007 and CEAS 2008 and
  label ordinary spam as phishing.
- SpamAssassin's spam folders and the spam in PhishPLENS: spam is not phishing.
- The "crafted" part of PhishPLENS: its authors wrote those emails for the dataset.
- TREC 2007: the official page is gone and the data required a signed agreement.
- CEAS 2008: no official source or terms could be found, only copies by others.

## Splits

| Split | Phishing | Legitimate | Use |
|---|---|---|---|
| dev | Nazario 2022, 2023 | easy ham 2, hard ham | Read errors, tune rules. Also trains the model |
| train | Nazario 2015 to 2021 | Enron | Trains the model |
| holdout | Nazario 2024, 2025 | easy ham | Measure only. New emails, but the same collections as in training |
| unseen | Phishing Pot, PhishPLENS | Apache lists, PhishPLENS | Measured the first model. PhishPLENS and Apache then helped train the second |
| final | Phishing Pot (second sample), Sicurre | Python lists, Sicurre | Final test of the second model, then of the better rules |

Exact copies are removed across all datasets. For the model, near-duplicates are grouped before
splitting: one email per group is kept, and groups that also occur in training are removed from the
tests.
