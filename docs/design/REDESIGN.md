# Redesign: audit and plan

**Status on 2026-12-24:** direction B with the menu of A is chosen. Steps 1 and 2 are approved. Step 3: the dashboard is
approved. The rest of step 3 and steps 4, 6 and 7 are built and tested, and wait for approval. Step 5 is later.
The owner's decisions are in section 9.

## 1. Before the redesign: detection

**What the NO-GO covers** (`docs/evaluation/DATA_FEASIBILITY.md`, section 1): building another machine learning model. The
reasons are too few modern normal emails (135, and the test needs 1,000), labels that a person confirmed in only
61% of cases (the limit is 95%), and a test that cannot be built without those emails. It does not judge the
whole product.

**The same file also holds the number that does.** On 1,317 fresh phishing emails, the rules flagged 10.8% as High
or Critical and rated **1,009 of them (77%) Low** (`ml/evaluation/results/rules-sealed.json`, rules
`2026.12.23-2`; the publisher's labels are not fully reliable). So PhishGuard can explain an email to an
analyst, but it **is not good enough to decide that an email is harmless**. A better interface makes people
trust it more, so this comes first:

| # | Fix | Size | Effect |
|---|---|---|---|
| 1 | LOW notice (section 4) in the app and in reports | S | Certain: nobody reads LOW as "safe" |
| 2 | Use the SPF, DKIM and DMARC results of your own mail server. The app supports it, and needs the server's name | S | Not measured |
| 3 | More confirmed missed emails to write rules from, and rules for more languages. Fresh emails in other languages were flagged in 2.7% of cases | L | Not measured. The last round of rules added about 1 point |
| 4 | A new test with emails that arrive from now on. The old test is used up | M | Shows whether 2 and 3 helped |

**Decided:** 1 is done with step 1. 2 waits for the name of a mail server; until then sender checks read "not
checked". 3 and 4 stay separate from the redesign. The NO-GO stays until a new test on unseen emails meets the
targets, which are not lowered to pass. Until then, present PhishGuard as a tool for analysts, not as a filter.

## 2. Audit

React 19, TypeScript, React Router, TanStack Query, Tailwind 4, three.js, plain HTML charts. FastAPI and
PostgreSQL with 60 documented requests. Three roles, enforced in the backend.

| # | What is weak | Effect |
|---|---|---|
| 1 | Up to 8 text links in one top row, wrapping on a phone | No groups, no room for more pages |
| 2 | Page titles of 72 px on 10 pages | The work starts halfway down |
| 3 | No breadcrumbs, and the browser tab always says the same | Easy to get lost |
| 4 | Disagreements and Trusted domains are not in the menu | Hard to find |
| 5 | Every email opens a new page | Slow for many emails in a row |
| 6 | Buttons, headings and lists are styled again on each page | Small differences, slow to change |
| 7 | Nobody can read which rules exist | The heart of the product is invisible |
| 8 | Measured quality is only in files | Users may trust a LOW too much |
| 9 | Loading is a line of text | The page jumps when data arrives |
| 10 | Results of an action are easy to miss | People repeat it |

**Keep:** the result page (lit sheet, findings linked to the exact words, score ruler), all permissions, API
answers, defanged links and no raw email HTML. Detection never changes to support a visual effect. No dataset,
labelling, validation or acquisition pages. No confidence percentage, no fake data, no invented activity.

## 3. Two directions for the shell and dashboard

Both use sample data and only values that existing requests return.

**A: Instrument.** Wide sidebar with groups, one large number beside a chart per day, then the latest emails.
Clear and quick to learn. Less distinctive.

![Direction A](images/direction-a.png)

**B: Lit bench.** Narrow bar with icons and names. The newest High or Critical email lies on the bench as the lit
sheet, and every line in the chart is one email. Recognizable at once. The email needs a second request,
and above 300 emails the chart must change to bars per day.

![Direction B](images/direction-b.png)

**Chosen:** B with the menu of A. The menu can be narrowed to the bar of B. Changes to the dashboard of B, for step 3:

- Critical and High are clearly different, also for color-blind people, and Medium has its own color.
- The lit sheet shows the newest High or Critical email that nobody has decided yet. If there is none, the page says so.
- The only button is "Open the result", so people see all findings before they decide.
- "Latest emails" from A joins the page, without lines that look like dividers.
- One line per email only while it stays readable at 90 days and with many emails. Otherwise one bar per day.
- A role that cannot open an email never sees its content here.
- 0 emails has its own design.

**Pictures before building (2026-12-23, sample data, approved):** with emails on
[desktop](images/step-3-plan-emails-desktop.png) and [phone](images/step-3-plan-emails-phone.png), and without emails on
[desktop](images/step-3-plan-empty-desktop.png) and [phone](images/step-3-plan-empty-phone.png).

- **Critical and High** differ in color and shape: a Critical line is thicker and has a square on top.
- **Readable at 90 days?** No. With 400 emails the lines run into each other ([comparison](images/step-3-plan-chart-90-days.png)).
  So the page shows lines only while the busiest day fits, and one bar per day otherwise. A phone changes to bars earlier.
- **The score limits** beside the chart are a guide. Critical also needs strong findings of two kinds, so an email with
  70 points or more can be High. The color shows the rating.
- **Only analysts and administrators** can open the dashboard, as today. The server refuses it to viewers.
- **System state** stays at the bottom for administrators. It is not in the pictures, which show an analyst.

**Built (2026-12-23, sample data):** [desktop](images/step-3-dashboard-desktop.png), [tablet](images/step-3-dashboard-tablet.png) and
[phone](images/step-3-dashboard-phone.png). Different from the pictures before: the four rankings of the old dashboard stay at the
bottom, and the choice of a verdict shows its number of emails.

## 4. Design rules

- **LOW notice** beside every LOW verdict on the result page. LOW means a score under 20 and no known gap in the
  check. Some rules can match: 34 of 62 weigh less than 20. So "few or no rules matched" is close, and this is
  exact: **"Low means the rules found little or nothing. It does not mean the email is safe."**
- **Colour:** cyan is an action, red, orange, yellow and grey are the rating by the rules (Critical,
  High, Medium, Low), violet is a decision by a person. Every rating has its word. The four fills stay apart in
  simulations of the three kinds of color blindness (smallest difference 13.0, and 8 is the target).
- **Messages use no hue, so nobody confuses them with a rating:** an error is a light block with dark text, a
  warning icon and what to do. Success is an outlined block with a check mark. Delete is an outlined button with a bin
  icon, and its confirmation names what will be deleted.
- **Titles** with numbers state their period. Sidebar, breadcrumbs and browser tab use stable page names.
- **Type:** Inter and JetBrains Mono, in steps of 30, 22, 16, 14 and 12.5 px. Two exceptions: the verdict and the
  one large number of the dashboard.
- **Depth** comes from light, contrast and thin lines. No glow, glass or gradients. Two exceptions: the shield on the
  sign-in page and the scanning scene (section 5).
- **Movement** under 300 ms, only when something changed. Two exceptions: the opening of a new result, under 1 second,
  never blocking, off for reduced motion. It plays only when the result opens directly after the examination, so nothing has
  to be stored. And the numbers of the dashboard, which count, grow or glide to their new place in at most 0.9 seconds.
  They move for real changes only: another period, another verdict or a new email. The point beside "Live" beats
  while the page really renews itself.
- **Search** opens with `Ctrl K` (`⌘ K` on a Mac) or the button in the top bar. It finds emails, cases and pages with the
  existing requests, so the server decides what a person may find. Nothing typed is stored.
- **Batch page:** one line per email with the score as its height, like the dashboard, and the same preview as in
  History. The form for a new case stays at the bottom while emails are selected.
- **Shared parts** are built when a page first needs them.

**Library for dialogs, tabs, selects and tooltips** (versions read from npm on 2026-12-23):

| Option | License | Packages it needs | Notes |
|---|---|---|---|
| Browser elements (`<dialog>`, `<select>`) | none | 0 | Good keyboard support built in. No tabs or tooltips |
| Base UI 1.10 | MIT | 5 | No styling of its own, covers all four |
| Radix UI 1.9 | MIT | 55 | Covers all four, many small packages |
| React Aria Components 1.23 | Apache 2.0 | 8 | Very thorough, more code to write |
| Headless UI 2.2 | MIT | 5 | No tooltip |

**Approved:** browser elements for dialogs, the side panel and selects, and **Base UI** when the first tabs or
tooltip are needed. Step 1 needs neither. Before adding it, I check that it works with the app's strict
content policy, and ask you.

## 5. 3D

Two new scenes and a later one, with the existing three.js: loaded late, drawn only when something changes, paused when hidden, with a
still picture for no WebGL, slow devices and reduced motion. A still concept of each comes before building.

- **Sign-in shield (step 6):** thick cyan glass on a dark base, with fine lines inside and one light in the middle. Turns
  slightly with the pointer, then rests. Loads after the form. Built for PhishGuard, not copied from a picture.
- **Scanning scene (step 3, upload page):** one envelope and one line of light, small, only while an email is really
  being examined. Nobody waits for it: the result opens as soon as it is ready. It shows no step or percentage that the
  server does not report. No skulls, locks or warning words, because nothing is known about the email yet.
  Still picture, drawn with three.js, approved: [desktop](images/step-3-plan-scanning-desktop.png) and
  [phone](images/step-3-plan-scanning-phone.png). The lines on the letter are drawn shapes, not the text of the email.
- **Threat network (later):** see section 6. Points joined by thin lines, but without violet, which means a decision by a
  person. 2D on phones by default, and a table with the same data.
- **Result page:** the shield there exists and shows real checks, so it stays. It swings for 5 seconds, then rests and
  follows only the pointer.
- **Empty dashboard:** no 3D, only one still drawing and "Examine your first email".

**Decided against (2026-12-23):** a globe on the dashboard (the app does not know where an email comes from, so it would
show invented data), 3D charts of measured results, an animated GO / NO-GO, 3D loading screens, and 3D for dataset or
labelling pages, which do not exist.

## 6. Data check

| Need | Existing requests | Enough? |
|---|---|---|
| Search emails and cases | `GET /analyses?q=` (subject, sender, file name, link domain), `GET /cases?q=` (title, number) | Yes. Both respect who may see what. The text of an email is not searched |
| Worker state | `GET /status` | Yes, for administrators only. Others see nothing |
| Side panel | `GET /analyses/{id}` | Yes: result, decisions and cases |
| Human decision in lists | none | **No.** Lists do not say whether a person decided |
| Threat network | `GET /analyses/{id}/indicators`, `GET /indicators/{id}`, `GET /cases/{id}` | Yes, one step per click. Up to 20 shared items per email and 50 emails per item. Not for viewers |

**New requests and fields:**

1. `GET /rules` (step 4, done): meaning, how often it fired, how often a person decided, and how often they disagreed.
   Everyone may read the rules. Viewers get no counts, because the counts cover emails that they may not open.
2. `GET /quality` (step 4, done): measured results and the NO-GO, from `backend/app/quality.toml`. A test compares every number
   in it with `ml/evaluation/results`.
3. A new field in the answer of `GET /analyses`: the newest human decision (step 2, done). Existing fields stay.
4. A new field in the answer of `GET /stats` (step 3, done): day, rating, score and "decided" of each email, only while there are
   few enough for lines. No subject and no address.
5. The newest High or Critical email without a decision (step 3, done): a new filter `undecided` of `GET /analyses`, with the
   same permission check as History.

**Relationships in the database:** email to domain, link, sender (From and Reply-To together) and attached file
(by hash), and email to case. Not stored: which domain a link belongs to, and any link between two senders. Recipients
are left out on purpose.

**Real connections today: none.** The database holds 1 user, 0 emails, 0 cases and 0 indicators (counted read-only on
2026-12-23). A network would be empty. **Decided: later.** Check again when about 100
real emails are examined and at least 10 items appear in two or more of them. These two limits are my
suggestion.

## 7. Steps

| Step | Content | Size | Main risk |
|---|---|---|---|
| 1 | Sidebar, breadcrumbs, top bar without search, basic tokens, smaller titles, LOW notice, links to Disagreements and Trusted domains | M | Touches every page, so many browser tests change |
| 2 | History and cases: side panel, keyboard movement, skeletons, messages, opening of a result | L | Keyboard focus between list and panel |
| 3 | Dashboard, upload with the scanning scene, batches, `Ctrl K` search | L | Search must stay fast and show nothing a person may not see |
| 4 | Rules page, Detection quality page with the NO-GO. **Built**, waits for approval | M | People may read the numbers as a promise |
| 5 | Threat network. **Later**: not part of this redesign until the data check passes | L | Too little data, unreadable when crowded |
| 6 | Sign-in with the 3D shield, indicators, trusted domains, users, audit log, settings, account, reports. **Built**, waits for approval | L | Many pages, and sign-in must never become slower |
| 7 | Every page, role, state and screen size, and speed. **Done**, see section 10 | M | Late findings |

Every step ends with all tests, accessibility checks, screenshots with sample data on desktop, tablet and phone, and
your approval.

**Measured before and after step 2:** check 20 emails from history. The same 20 sample emails, one analyst, desktop.
For each email: read the verdict and its strongest finding, then go to the next. A script counts clicks, key presses and
page changes. Time is recorded only with a real person. No result is estimated.

| Way of working | Clicks | Keys | Page changes | Browser's Back button |
|---|---|---|---|---|
| Before step 2: open every result | 20 | 0 | 39 | 19 |
| After step 2: preview beside the list | 1 | 19 | 0 | 0 |
| After step 2: open every full result anyway | 40 | 0 | 39 | 19 |

The preview needs 20 actions instead of 39 and no page change. Somebody who opens every full result with the mouse now
needs one more click per email, because the first click shows the preview. Holding Ctrl opens the result in a new tab with
one click, as before. The time of a real person is not measured. The test is `frontend/e2e/twenty-emails.spec.ts`.

**How the preview works:** it stands beside the list from 1280 px, and lies over the page on smaller screens and in cases.
It shows the verdict, up to three findings, the decision of a person and the email. It has no button to decide, so people
see all findings first. The open email is in the page address, so reload, Back and a shared link keep it. The server checks
the permission for it like for the full result.

## 8. Conflicts with the code and SPEC.md

| # | Conflict | Proposal |
|---|---|---|
| 1 | **Weights for administrators only:** every result already sends the weight and points of its findings to every reader, the score ruler shows the points, and the rules file is part of the open source project | Decided: everyone who can read results can see them |
| 2 | **LOW is green**, which says "safe" and works against the notice | Decided: neutral grey |
| 3 | SPEC 12 allows one accent, cyan | Add violet for human decisions |
| 4 | SPEC 12 puts the shield on the empty dashboard, and section 10 limits three.js to the shield | Change both, the second only if step 5 is approved |
| 5 | `ROADMAP.md` postpones global search and the relationship graph | Move search into step 3 |
| 6 | "Filters kept in the address" already works in History and Cases | Only the open side panel is new |
| 7 | Your list of network nodes has no files, but the database stores them | Include files |

The changes to SPEC.md and ROADMAP.md for 2 to 5 are made.

## 9. Decisions of the owner (2026-12-23)

1. Direction B with the menu of A.
2. No mail server for now. Sender checks read "not checked", never as passed.
3. Low is grey, readable, and different from disabled text.
4. Everyone who can read results can see the rule weights.
5. The LOW wording in section 4.
6. The threat network is later.
7. Base UI for tabs and tooltips, when a page first needs them.
8. The changes to SPEC.md and ROADMAP.md.
9. Step 2, with the preview on the first click.
10. The glass shield and the scanning scene in section 5, and glow only there.
11. The pictures of the dashboard, with live animation and fluent transitions.
12. The dashboard, and the picture of the scanning scene. The rest of step 3 is built first and tested at the end.
13. On 2026-12-24: step 4, then steps 6 and 7 in one go with subagents, and one final test at the end. So the still
    picture of the sign-in shield is shown together with the built page.

## 10. Final check (step 7, 2026-12-24)

A read-only review of the finished pages found six problems. All are repaired:

| Problem | Repair |
|---|---|
| Fast typing in the search of the Rules page could lose letters | The field keeps its own text |
| A filter that closed the preview moved the keyboard focus to an old row | The focus stays, unless the preview itself is closed |
| After starting a case from a result, going back still said "not part of a case" | The result is loaded again |
| Rules page: "not sure" counted as "no disagreement" | "Not sure" is counted on its own |
| The notice about a stopped worker was too wide for small phones | A short text there, the full one for screen readers |
| One failed refresh hid the list of earlier batches | The list stays, with the error above it |

**Speed of the search** with 50,000 made-up emails in a throwaway database (median of 7): 0.3 to 0.5 seconds. Rules page:
1.1 seconds. Dashboard: 0.7 seconds.

**Pictures (sample data):** the screenshots of steps 4 and 6 are not kept in the repository. The finished pages are in
the [user guide](../USER_GUIDE.md).

**Not done:** a real person with a screen reader, a real phone, and the time a real person needs for 20 emails.
