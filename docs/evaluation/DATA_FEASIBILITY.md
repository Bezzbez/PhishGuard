# Is there enough data for machine learning?

Research of 2026-12-23. No email collection was downloaded, no model was trained and the app was not
changed. This document replaces earlier plans for collecting data.

Each finding is marked:

| Mark | Meaning |
|---|---|
| **V** | Verified: measured in this project, or read on the source's own page |
| **S** | The source says so, and nobody here has checked it |
| **E** | Our estimate |
| **A** | Assumption, not verified |
| **R** | Recommendation |

## 1. Summary and decision

# NO-GO

**Do not develop another model now.** Three requirements are not met, and each one alone is enough:

1. **Too few modern normal emails.** The project has used 135 modern everyday ones, 69 of them in
   English (V). The test alone needs 1,000. No open collection of receipts, password resets, sign-in
   alerts and delivery notices was found among 20 sources.
2. **The labels are not good enough.** In a first check, a person confirmed only 61% of them. The limit is
   95% (V, section 7).
3. **The test cannot be built yet.** Without point 1, false alarms on everyday mail cannot be measured.

This is a decision about today's data, not about machine learning in general. Section 13 says what
would change it.

**Update:** the fresh phishing test (1,318 files that Phishing Pot added since the version used here) was
used once on 2026-12-23. The rules flagged 10.8% (V).

## 2. What the project already has

**Emails:** none on disk. All collections were deleted on 2026-12-23. The scripts in `ml/evaluation/`
can download them again and check them against recorded hashes (V).

| Used for | Phishing | Normal | Where the normal emails come from |
|---|---|---|---|
| Tuning rules (`dev`) | 642 | 1,639 | SpamAssassin, 2002 to 2003 |
| Newer emails, same phishing source (`holdout`) | 846 | 2,472 | SpamAssassin, 2002 to 2003 |
| First model, unseen sources | 1,615 | 1,714 | Apache lists, 133 from PhishPLENS |
| Final test of the rules | 1,578 | 335 | Python lists, 30 made-up French texts |

All numbers are after removing copies (V). The first model trained on 5,760 emails, 1,558 of them
phishing.

**Results so far (V):**

| | Phishing caught | False alarms |
|---|---|---|
| Rules today, fresh sources | 9.9% (157 of 1,578), 95% interval 8.5 to 11.5% | 0 of 335 |
| Rules today, PhishPLENS in English | 35.6% (42 of 118), tuned on these | 2 of 69, interval 0.4 to 10.1% |
| First model, random split | 98.4% | 1.0% |
| First model alone, unseen sources | 9.9% | 0.8% |
| Second model with rules, strict limit | 7.7% | 0 of 325 |

**Why results do not carry over to new sources:**

- The model learned the source. A simple classifier names the collection of a cleaned normal email in
  96% of cases (V).
- Nearly all normal training email is over 20 years old or from technical lists, and phishing is recent
  (V). Account messages therefore look like phishing to the model.
- About half of the Phishing Pot emails used are not in English (V).
- Labels differ between sources (section 6).

**Code that can be reused:** parsing with limits, hash checks, removal of exact copies, grouping of
near-copies, cleaning of names and links, and tests on left-out sources. **Missing:** a place for a
person's label next to the original one, email categories, and grouping by sender and template.

## 3. Sources investigated

Limit: 20 sources. APPROVED means that terms and content are clear enough for the use named, not that
its labels are correct.

### Phishing, or both kinds

| Source | What it offers | Terms | Status and use |
|---|---|---|---|
| [Phishing Pot](https://github.com/rf-peixoto/phishing_pot) | 14,182 raw emails from honeypots, many languages, still growing (V) | CC BY-NC 4.0 (V) | **APPROVED** for measuring only, after a label check |
| [Nazario](https://monkey.org/~jose/phishing/) | One person's inbox, sorted by hand, up to 2025. No 2026 file yet (V). "It could contain errors" (S) | CC BY 4.0 (V) | **APPROVED**. The rules are tuned on it, so it is no independent test |
| [PhishPLENS](https://zenodo.org/records/23579138) | 787 emails, 2022 to 2026, Polish and English: 386 phishing, 142 spam, 259 normal, of which 111 were written by the authors (S) | CC BY 4.0 (V) | **APPROVED**. Already used for tuning |
| [Cambridge Cybercrime Centre](https://www.cambridgecybercrime.uk/process.html) | Phishing, spam and advance-fee emails, collected over many years (S) | Agreement signed by a research institution, no commercial use, yearly renewal (V) | **CONDITIONAL**: needs an institution |
| [APWG eCX](https://apwg.org/ecx/) | Very large and current. A [2026 study](https://arxiv.org/abs/2609.30683) used 2.9 million emails from it (S) | Membership from $1,500 a year, or a research grant on request. Free email addresses are refused (S) | **CONDITIONAL**: needs an institution |
| [SpaPhish](https://data.mendeley.com/datasets/hz2d6gz7pc) | 731 phishing and 664 normal emails in Spanish, 2014 to 2025, from the authors' inboxes (S) | CC BY 4.0 (V) | **CONDITIONAL**: wrong language, but a good example of careful labelling |
| [PhishFuzzer](https://github.com/DataPhish/PhishFuzzer) | 3,300 emails from Kaggle, SpamAssassin and private mail, plus 19,800 variants written by a language model (S) | CC BY-NC 4.0, parts under other terms (V) | **REJECTED**: mostly generated, mixed origin |
| [MeAJOR](https://zenodo.org/records/18471483) | 108,685 texts merged from TREC 2005 to 2007, Nazario and "Nigerian Fraud" (V) | CC BY 4.0 for the merged file. TREC's own terms are unclear | **REJECTED**: old, contains Nazario, and has only two labels although its sources contain spam |
| Merged tables: [Zenodo 17314806](https://zenodo.org/records/17314806), [IEEE DataPort](https://ieee-dataport.org/documents/multi-source-phishing-spam-ham-email-dataset-spf-url-and-structural-features) | Copies of older collections. The second contains MeAJOR, Nazario and Phishing Pot (V) | CC BY for the merged file | **REJECTED**: would leak test emails into training |

### Normal email

| Source | What it offers | Terms | Status and use |
|---|---|---|---|
| [PrivacyMail](https://zenodo.org/records/6509751) | Over 500,000 raw newsletters from about two years, published in 2022. German is "heavily over-represented" (S) | No license. Access on request for research, no sharing (V) | **CONDITIONAL**: newsletters only (section 4) |
| [ElectionEmails 2020](https://electionemails2020.org/) | About 948,000 emails from 16,082 US political senders (S) | On request. Terms not found | **CONDITIONAL**: one topic, one year |
| Disposable mailbox study, [Hu 2020](https://gangw.cs.illinois.edu/hang-thesis-2020.pdf) | 89,329 sign-up, password reset and code emails: exactly what is missing (S) | "We keep the dataset strictly to ourselves" (V) | **REJECTED**: not available. Collecting it again would mean reading strangers' mailboxes |
| Apache and Python mailing lists | Modern technical discussion | Public archives, senders keep their rights | **APPROVED** for measuring. Easy emails, no everyday notices |
| [Webis Gmane 2019](https://zenodo.org/records/3766985) | 153 million mailing list emails over 20 years (S) | Restricted | **REJECTED**: more of what we already have |
| SpamAssassin | 2002 to 2003 | Published for testing filters | **APPROVED** for old comparisons only |
| Enron | About 2000 to 2002 | Offered to researchers | **REJECTED** for new work: too old, real people's private mail |

### French and Arabic

| Source | What it offers | Terms | Status and use |
|---|---|---|---|
| [Sicurre](https://huggingface.co/datasets/Mikolinton/sicurre-french-emails) | 144 made-up French texts (V) | CC BY 4.0 (V) | **APPROVED** as a smoke test, never as proof |
| [French email threads, CRAC 2020](https://aclanthology.org/2020.crac-1.17/) | 100 anonymized professional threads (S) | "Freely for scientific exploitation" (S). The exact license of the emails is not verified | **CONDITIONAL**: real French business mail, but small |
| [Norwegian and Arabic set](https://data.mendeley.com/datasets/6yv6nhk92n) | English emails translated into both languages (S) | CC BY 4.0 (V) | **REJECTED** as evidence: translations are not independent emails |
| [English and Arabic parallel corpus](https://salford-repository.worktribe.com/output/1732444/a-new-englisharabic-parallel-corpus-for-phishing-emails) | 1,258 emails, the Arabic side translated by volunteers (S) | Not found | **REJECTED**: translations, unclear terms |

Seen in search results and set aside because they are made up, simulated or tiny: UniqueData,
darkknight25, NEST-Phish, Zenodo 25444729 and arXiv 2612.13187. TREC 2007 and CEAS 2008 were rejected
earlier because no official source with clear terms was found.

## 4. Modern normal email: what exists for each kind

| Kind | Now | Open source found | How it could be obtained |
|---|---|---|---|
| Newsletters and offers | Few | PrivacyMail, on request | Request it, plus test accounts |
| Sign-up, sign-in alerts, codes, password resets | A handful | None | Test accounts |
| Cloud, developer and other online services | A handful | None | Test accounts |
| Support tickets, bookings, appointments | None known | None | Partly test accounts |
| Receipts, invoices, deliveries, payments | A handful | None | **Only from real purchases**: the owner's own or donated mail, with consent |
| Banks | None known | None | Same |
| Business and HR mail | Few, from PhishPLENS | CRAC 2020, French only | Donated mail |

"A handful" is an estimate from errors read by hand (E). Emails were never counted by kind.

**PrivacyMail does not solve the problem.** `ml/DATASETS.md` called it "the best match for what is
missing". That was too optimistic: it has newsletters only, many in German, none newer than 2022. It
would help to measure false alarms on advertising, and nothing else.

## 5. Phishing sources: how independent are they?

| Source | Collected by | Already used here | Fresh part left |
|---|---|---|---|
| Phishing Pot | Honeypots and contributors | 3,000 files | About 9,900 older files. The 1,318 files added after 2026-12-11 were used for the final test |
| Nazario | One inbox | All of 2015 to 2025 | None until the 2026 file appears |
| PhishPLENS | One university and private inboxes | All | None |

- With today's access, only **one** fresh phishing source is left. Independent means at least two, so
  this is a further gap.
- Files added recently were not necessarily received recently. The date inside each email decides
  whether it counts for a test over time.
- The new Phishing Pot files are **sealed** (R): not read, not used for rules, opened only for one
  final measurement. That measurement took place on 2026-12-23, so they are used up.

## 6. Labels

### Definitions

| Label | Meaning |
|---|---|
| PHISHING | Pretends to be someone else, or deceives, to get credentials, codes, sensitive information or a payment |
| LEGITIMATE | Genuine and without deceit, wanted or not: notices, receipts, newsletters someone signed up for |
| SPAM_NON_PHISHING | Unwanted advertising without a phishing attempt |
| OTHER_FRAUD | Deceit that is not phishing: inheritance and advance-fee stories, "I hacked you" threats, investment schemes |
| UNCERTAIN | Not enough evidence to decide |

Pressure, links, attachments, money words, sign-in requests or advertising are never enough by
themselves.

### Border cases

| Email | Label | Reason |
|---|---|---|
| "Your cloud storage payment failed", from someone who is not that company | PHISHING | Impersonation to get card details |
| Fake boss asks for a transfer or gift cards | PHISHING | Impersonation to get a payment |
| "Confirm your wallet recovery phrase" | PHISHING | Asks for a secret |
| Fake parcel fee | PHISHING | Impersonation to get a payment |
| Casino or insurance offer that names its real business | SPAM_NON_PHISHING | Advertising |
| "You won a phone" in the name of a known shop | PHISHING | Impersonation to get data |
| Prize or donation from an unknown rich person | OTHER_FRAUD | Advance-fee story |
| Genuine alert with bad wording | LEGITIMATE | Style is not evidence |
| Only an image or a bare link, without context | UNCERTAIN | The email alone does not show the intent |

**One gap for the owner to decide:** emails that trick someone into opening malware fit none of the five
labels exactly. Proposal (R): PHISHING when the sender pretends to be someone else, otherwise
OTHER_FRAUD. The first batch uses this proposal. PhishGuard keeps detecting OTHER_FRAUD, but reports it separately.

### How a person checks 300 emails

- **Sample:** English emails, chosen by the hash of the file name and not by hand. At most three per
  template.

| Source | Emails | Given label |
|---|---|---|
| Phishing Pot, from the first sample already used | 120 | phishing |
| Nazario 2025 | 60 | phishing |
| PhishPLENS phishing | 51 | phishing |
| PhishPLENS normal, all in English | 69 | normal |

- **View:** plain text, links written as `hxxps://example[.]com`, no images, no attachments.
- **Hidden from the reviewer:** the source, PhishGuard's own result and the original label. No label is
  proposed at all, so that nothing influences the reviewer.
- **Recorded for each email:** original and confirmed label, doubts, reason, date and source. Original
  labels are never overwritten.
- **First batch:** 100 emails with the same proportions (40, 20, 17 and 23), prepared on 2026-12-23 with
  `ml/review/prepare.py`. 100 emails give a rough answer only.
- **Second look:** the reviewer repeats 30 emails on another day, without seeing the first answers.

### Limits, fixed before anyone looks

- **Pass:** at least 95% of the original labels are confirmed. UNCERTAIN counts as not confirmed and is
  also shown separately.
- **Per source:** below 90%, that source may only be used with labels confirmed one by one.
- 285 of 300 is exactly 95%, but the real share could then be anywhere from about 92 to 97%. Per source
  the result is rougher still.

## 7. Label quality today

**The limit of 95% is clearly missed.** The owner labelled 51 of the first 100 emails on 2026-12-23. Numbers
come from `ml/review/compare.py` and are in `ml/evaluation/results/labels-2026-12-23-a.json` (V).

| Source | Original label | Confirmed | 95% interval | Otherwise |
|---|---|---|---|---|
| Nazario 2025 | phishing | 10 of 10 | 69 to 100% | |
| PhishPLENS phishing | phishing | 6 of 6 | 54 to 100% | |
| Phishing Pot | phishing | 14 of 22 | 41 to 83% | 6 spam, 1 other fraud, 1 legitimate |
| PhishPLENS normal | normal | **1 of 13** | 0 to 36% | 6 phishing, 6 uncertain |
| All | | 31 of 51 (61%) | 46 to 74% | |

**What this means:**

- **Phishing Pot contains much that is not phishing**, about a third here. Even so, the rules miss most real
  phishing: they flagged 11 of the 36 emails the reviewer called phishing (31%, interval 16 to 48%).
  This mix is easier than the fresh test, because it includes Nazario, whose family the rules were tuned
  on.
- **A rough correction (E):** if about a third of Phishing Pot is not phishing, and no flagged email was
  among it, the 13.4% for its English emails would be at most about 21%. Still far from 85%.
- **The normal emails are the real surprise.** From sender and link addresses alone, some look like
  genuine company mail (a crypto service, a phone maker, an EU newsletter), and others like invitations to
  doubtful conferences, which we would call spam. So probably both the publisher and the reviewer are
  wrong in part (A). Nobody can settle this from the text alone.
- **Even a careful person cannot confirm "legitimate" from an email's text.** For normal emails, the proof
  must come from how they were collected, as with test accounts where we signed up ourselves.
- **PhishPLENS false alarm rates are unreliable** until this is settled.

One reviewer, about 15 seconds per email, no second look: treat these numbers as a first impression.

## 8. What can be obtained, and how

**Proposed download 1, for the label check only.** Needs the owner's approval.

| Collection | Download | License | Privacy |
|---|---|---|---|
| Phishing Pot, 120 files | 14.5 MB | CC BY-NC 4.0 | Honeypot addresses were replaced (S) |
| Nazario 2025 | 18 MB | CC BY 4.0 | Newer files are not anonymized (S) |
| PhishPLENS | 13.1 MB | CC BY 4.0 | Pseudonymized (S) |

Approved by the owner on 2026-12-23, and used again the same day to improve the rules. The originals are read in memory and never written to disk. Only
their harmless text is stored, in `ml/data/review/`, which git ignores, and deleted after the review. Phishing Pot and
Nazario contain live links and original attachments, which are never opened.

**Requests that only the owner can send:** PrivacyMail and ElectionEmails 2020, with a short description
of the research. Cambridge and APWG only make sense together with a university or another institution.

**Test accounts made for this purpose:**

- A new mailbox used for nothing else. Sign up by hand and only where the terms allow it. No made-up
  payments, no automatic sign-ups. Keep a list of service, kind, date and terms.
- A useful test needs about 100 senders with 10 different emails each (R). At 10 minutes per service, that
  is around 17 hours of work, and the emails would take 2 to 3 months to arrive (E).
- **It cannot give real receipts, invoices, deliveries or bank notices**, and training would need
  another group of senders.

**Conclusion:** 1,000 varied emails for a test are possible with months of patience and some donated
mail. The planned 10,000 to 20,000 normal emails for training are **not realistic** for this project
without a partner (E).

## 9. Privacy, security and licenses

| Risk | Rule |
|---|---|
| Real people's data in collections | Stay in `ml/data/` on one computer, on an encrypted disk, never in git, reports or screenshots. Delete after use |
| Donated mail | Written consent, only selected emails, the donor can withdraw. Never whole mailboxes |
| Removing personal data destroys evidence | Rules need senders, links and headers. Keep originals local and protected, and remove personal data only in copies that are shown or shared |
| Automatic removal misses something | A person checks every email before it is shown to someone else |
| Codes and reset links in test accounts | Let them expire before use, replace the secret part, close the accounts afterwards |
| Hostile emails | Read as data only. Links are never opened, and attachments are never opened or unpacked |
| Outside services | No email, address or link is sent to any. Reputation checks stay off and are never used for labels |
| Emails uploaded to PhishGuard | Never used for training |
| Phishing Pot is non-commercial | Remove it if PhishGuard is ever sold, and measure again |

An open license on a collection does not settle the rights of the people who wrote the emails. That is
why nothing is passed on. This is not legal advice.

## 10. Copies, templates and leaks

1. Remove exact copies, then group near-copies (about 70% shared wording). Both exist today.
2. Also group by sender domain, campaign, template, translation and quoted or forwarded text. Missing.
3. Decide the split for whole groups and whole sources, never for single emails.
4. Never use merged collections. They bring test emails back under another name.
5. Allow at most five emails per template in the normal test set.
6. Check that a classifier cannot name the source. Report the result if it can.

**Templates matter more than the count.** If ten emails share each template and errors come in groups
(correlation 0.5, A), 1,000 emails tell us only as much as about 180 independent ones.

## 11. How a future test must look

| Set | Content | Rule |
|---|---|---|
| Training | Sources and senders of its own | Needs its own normal emails |
| Validation | Other sources | Choose settings and limits here |
| Source test | Sources never seen, all labels confirmed by a person | Opened once |
| Time test | Emails dated after all others. Sealed Phishing Pot files and later test-account mail | Opened once |
| Language tests | English, French and Arabic apart | Never one mixed number |

**False alarms.** With 1,000 normal emails, at most **11** may be flagged. Then we can be 95% sure that the
real rate is below 2%, if the emails are independent and typical:

| Normal emails | Errors allowed | Chance that a system with a real rate of 1% passes |
|---|---|---|
| 200 | 0 | 13% |
| 335 (today's test) | 1 | 15% |
| 500 | 3 | 26% |
| **1,000** | **11** | 70% |
| 2,000 | 27 | 95% |

The errors come from the two-sided 95% interval, which is slightly stricter than the one-sided one (12
of 1,000).

**Recall.** To be 95% sure that recall is at least 85%, a system must catch 439 of 500 confirmed phishing
emails (87.8%) or 869 of 1,000 (86.9%).

**Always report:** counts, recall, precision, false positive rate, F1, PR-AUC, the confusion matrix and
intervals, for each source, kind, language and period, with the number of senders and templates. Show
MEDIUM ratings and OTHER_FRAUD separately.

**French and Arabic are not ready.** There are 76 real French phishing emails, 6 real French normal
messages (V) and no real Arabic ones. No native Arabic collection was found.

## 12. If the decision becomes GO: what to compare

A plan only. Nothing here is built.

| Candidate | Idea | Main risk |
|---|---|---|
| Rules today | The baseline | |
| Rules made more sensitive | A second baseline. It equalled the first model | |
| A. Language model | A multilingual text encoder, trained further | Learns the source, large download |
| B. Features | Sender, authentication, headers, links, structure | Shortcuts such as list headers |
| C. Combination | Rules with A or B and a calibrated decision | More parts, harder to explain |

A candidate wins only if it catches clearly more than **equally sensitive rules** at the same false alarm
rate, on the source test and the time test. The settings are fixed before either test is opened.

## 13. What blocks us, and what would change the decision

| Requirement for GO | Today |
|---|---|
| 1,000 varied modern normal emails for the test, labels confirmed | **No**: 69 in English |
| Separate normal emails for training | **No** |
| Labels pass the 95% limit, 300 checked by a person | **No**: 61% of the first 51 |
| At least two independent fresh phishing sources | **No**: one |
| Clear licenses | Yes for the approved sources |
| Test by source and by time | Partly: possible for phishing, not for normal mail |
| Privacy rules | Written here, not all built |
| Design of the test | Yes, section 11 |

**What to do instead (R):** improve the rules engine, in this order.

1. **Use confirmed phishing only.** The first label check is done (section 7).
2. **Trust your own mail server.** Set `PHISHGUARD_TRUSTED_AUTHSERV_IDS`, so that SPF, DKIM and DMARC
   results count. This is not measurable with public collections.
3. **Write rules for confirmed misses:** fake guest complaints and others are done. Purchase orders,
   quotations and short messages without pressure remain.
4. **Use what PhishGuard has already seen,** such as a first email from a sender who imitates a known
   one.
5. **Protect account notices.** Look at the two false alarms among 69 English emails.
6. **Only if wanted:** a check against lists of known bad links, off by default, because it tells an
   outside service which link is being examined.

85% recall with rules alone is unlikely (E). It remains the long-term goal.

## 14. Next steps

| Step | Who | Needs |
|---|---|---|
| 1. Decide the malware label | Owner | Open. The proposal in section 6 is used until then |
| 2. Prepare emails as safe text | Assistant | Done |
| 3. Label the emails | A person | 51 done, enough for a first answer |
| 4. Measure label quality and the rules on confirmed labels | Assistant | Done, section 7 |
| 5. Improve the rules from confirmed misses | Assistant | Done for the 19 confirmed misses: 6 now flagged, little gain on other emails (`docs/evaluation/BASELINE.md`) |
| 6. Optional: request PrivacyMail and start test accounts | Owner | Time |
| 7. Open the sealed Phishing Pot files once, for the final number | Assistant | Done: 10.8% flagged, 14.9% in English (`docs/evaluation/BASELINE.md`) |
| 8. Decide GO or NO-GO again | Owner | 1,000 normal emails |

**Search limits:** 20 of 20 sources and one of two planning rounds are used. The search ends here. More
sources need a reason and a new approval.
