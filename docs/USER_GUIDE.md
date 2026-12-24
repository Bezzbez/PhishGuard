# User guide

## Getting the email

Save the suspicious email as a file and upload that. Forwarding destroys the most useful evidence.

- **Outlook:** drag the email to a folder, or use Save As. You get a `.msg` file. Outlook does not keep
  the original message in it, so a few checks are missing and the result says which.
- **Gmail:** open the email's menu, then "Download message".
- **Thunderbird and Apple Mail:** Save As, format `.eml` or "Raw Message Source".

You can also paste the source of an email, or only its text. Never open its links or files first.

## Reading a result

![A result](images/result.png)

1. **The word** is the verdict: Low, Medium, High or Critical. "Not enough evidence" means there was too
   little to judge. Low is grey on purpose: green would say "safe".
2. **The ruler** shows where the points come from. Each block is one finding. The score counts evidence.
   It is not a probability: 60 does not mean "60% phishing".
3. **The email** is on the light sheet. Numbers mark the words, links and files behind each finding. Links
   are written as `hxxps://example[.]com` so that nobody can click them by accident.
4. **The findings** say what was seen, what to do, and when it could be harmless.

![What was checked](images/coverage.png)

5. **What was checked, and what was not** is as important as the verdict. An email with no findings and
   half of the checks missing has not been cleared. A sender check (SPF, DKIM or DMARC) that only the email itself
   claims to have passed is shown as "Not checked".

**Low means the rules found little or nothing. It does not mean the email is safe.** PhishGuard misses a lot of phishing, especially advertising scams, short
messages and languages other than English and French. When you are unsure, contact the sender through a
number or address you already know.

## Going through many emails

![History with the preview](images/history.png)

In **History** and in a case, click an email to see a preview: the verdict, the strongest findings and the email
itself. Click it again, or choose "Open the result", for everything else.

| Key | What it does |
|---|---|
| Down or J, Up or K | Next or previous email |
| Home, End | First or last email on the page |
| Enter | Opens the preview, and again the full result |
| Esc | Closes the preview |

On a small screen the preview covers the page and has its own buttons for the next and the previous email. The page
address keeps your filters and the open email, so you can reload it. Violet text always marks what a person decided.

## Your decision

"Record your decision" stores what you think: phishing, legitimate, spam or not sure, with the reason. It
never changes PhishGuard's own result. The **Disagreements** page shows where
people and rules differ, which is the best source for improving the rules. Verdicts and notes cannot be
edited or deleted, but you can add a new one.

## Several emails and cases

- Choose up to 100 files at once, or one CSV file. Each line on the page of the batch is one email, and its height is
  the score. Click an email to preview it. When they are done, select the dangerous ones and open a case with them.
- **Search:** press `Ctrl K` (`⌘ K` on a Mac) on any page to find emails by subject, sender, file name or link domain,
  and cases by title or number. The text of emails is not searched.
- A **case** groups related emails with notes, a person in charge and a history. It moves from New to
  Under review, Reviewed and Closed, and can be reopened.
- **Reports** describe a whole case and come as PDF, HTML or JSON. "Report" on a case, or on a result that is in a case,
  first shows what the report contains and what it leaves out. Reports quote parts of the emails, so share them with
  care.

## The dashboard

![The dashboard](images/dashboard.png)

Analysts and administrators see what was examined in a period: how many emails got each verdict, the five
newest ones, and the rules, link domains and files behind the warnings. Before the first email, the page says how
to start.

- **Newest High or Critical email without a decision** is the next one that needs a person, whatever period you chose.
  "Open the result" shows all findings, and there you record your decision. Then the next email takes its place.

- **Live** means that the numbers renew themselves every 15 seconds and that new emails appear at the top of
  the list. "Pause updates" stops this. A period that ended before today does not renew itself.
- **"24 more than the 7 days before"** compares the period with the same number of days directly before it.
  The share of High and Critical is compared only when both periods have at least 20 emails.
- **The chart:** every line is one email and its height is the score. Critical lines are thicker with a square on top, and
  a violet dot means that a person decided. When there are too many emails for lines, the chart shows one bar per
  day, week or month. Choose a verdict below it to follow only that one. Click a day to list its emails, or use the
  arrow keys and Enter. "Show as a table" gives the same numbers as text.
- Leaving the dashboard open does not keep you signed in. After an hour without use you must sign in again.

## Rules and detection quality

Everybody who can sign in can open these two pages.

**Rules** lists everything PhishGuard looks for, with the points of each rule, harmless reasons why it can match, and
what to do. Search, choose a category or change the order. Nobody can change the rules here. Analysts and
administrators also see in how many saved emails a rule matched and what people decided about those emails. People
decide about a whole email, so a disagreement does not prove that a rule was wrong.

**Detection quality** shows how the rules did on emails whose answer was known, next to the targets. In the newest
test, 142 of 1,317 phishing emails (10.8%) were rated High or Critical, and 1,009 were rated Low. So **Low
does not mean safe**: use PhishGuard as a second look beside your mail filter, never as the only one. The page also
says when the rules in use have not been measured yet, and why the project does not build a machine learning model
now.

## Indicators and trusted domains

**Indicators** are the links, domains, senders and files seen so far. A result tells you when an earlier
email used the same ones. You can classify each as malicious, suspicious or benign. That is a decision by a person, so it
is shown in violet with your name.

**Trusted domains** hide a few weak warnings about a domain for up to a year. They never hide warnings
about links, files, wording or imitation, because real accounts get stolen too.

## Your account

Click your name at the top to turn on the **second sign-in step**. You need an authenticator app on your
phone, such as Google Authenticator, Microsoft Authenticator or Aegis. Scan the square, type the code
that the app shows, and save the ten recovery codes somewhere other than that phone.

From then on, signing in asks for your password and a code. A code works once: if it is refused, wait for
the next one. If you lose the phone, sign in with a recovery code, or ask an administrator to remove
the step.

PhishGuard never asks for a code by email or phone. Check the address of the page before you type one.

## Who can do what

| | Viewer | Analyst | Administrator |
|---|---|---|---|
| Read what was shared with them | Yes | Yes | Yes |
| Read everything, examine, work on cases, export | No | Yes | Yes |
| Delete an analysis | No | Their own | Any |
| Users, settings and audit log | No | No | Yes |

## What is kept

- The uploaded email is deleted as soon as its analysis ends. An administrator can choose to keep emails
  for up to 90 days so that they can be examined again. Each result keeps its own copy: deleting the
  original of one result does not delete the copies kept with other results of the same email. Those
  stay until their own date.
- Results with short excerpts are deleted after 180 days, unless they are in an open case. The
  administrator of the server can change that number.
