# Progress log

Scores are for July, from `tools/check_july.py` against the answer key.
"MIS" = how many of the 9 figures are within Rs 1.

## Steps 1-4 (done together with Keerthika)

- Step 1: project skeleton, `run` / `run.cmd`, settings file, decisions file.
- Step 2: loading the 3 files into SQLite (raw tables, then clean tables).
  Loading twice gives no duplicates.
- Step 3: MIS figures that need no matching, the 3 output files, the check
  script. July: links F1 0, exceptions F1 0, MIS 5 of 9.
- Step 4: who each voucher and bank line is about (party names, payment
  kinds), references, learned TDS rates. All 51 parties got a rate. Every
  party agrees with the July key.

## Step 5: SAP invoice -> Tally voucher (`match_sap_tally.py`)

- Built: 4 passes (reference + amount, party + amount, combinations, part
  payment without a reference). It keeps a "remaining amount" per invoice,
  so the second half of a part payment finds its invoice.
- Built together with steps 6 and 7. The first full run already gave
  July: **links F1 1.000, exceptions F1 1.000, MIS 9 of 9**.
- Problems found in August/September and fixed with general rules:
  - The second half of a part payment was missed when the first half was
    only linked in a later pass. Fix: passes 2-4 repeat until nothing new
    links.
  - When the data stops at the end of July, a few things changed (test:
    `upto_jul` / `upto_aug` cut-down copies of the data):
    - two vendors got no learned TDS rate, so their paid invoices looked
      unpaid in the MIS. Fix: a party with no rate takes the rate its
      matched payments used.
    - one receipt fitted two groups of invoices. Fix: prefer the oldest
      invoices (bills are paid oldest first); still a tie if the dates are
      equal.
  - After the fixes, July is perfect with the full data, with data cut at
    August, and with data cut at July (except 2 vouchers of 31 July whose
    bank lines are in August, which then don't exist).

## Step 6: Tally voucher -> bank line (`match_tally_bank.py`)

- Built: 5 passes plus a safety net (same amount; monthly bank-charges
  journal; several vouchers for one bank line; amounts differ; several
  vouchers with a small difference; and "unknown name, only candidate").
- Problems found in August/September and fixed with general rules:
  - a receipt booked in Tally 4 days after the money arrived. Fix: the date
    window now starts 5 days before the voucher (was 3).
  - two receipts arriving as one bank credit, less the customer's bank
    charge (Rs 11.80, Rs 29.50). Fix: pass 5 allows a small difference
    for groups; each voucher gets an amount_mismatch exception.

## Step 7: exceptions (`exceptions.py`, `duplicates.py`)

- Built: duplicates (found before matching), amount mismatches,
  needs_review (wrong voucher type, real ties), unmatched. One per record.
- July: exceptions F1 1.000 (5 of 5).
- August/September: every exception is a real problem in the data
  (duplicates, RCT-0497's wrong voucher type, uncleared cheques, a cheque-
  book charge not booked, receipts with a deducted bank charge).
  0 review links in all three months.

## Step 8: MIS figures that need links

- Nothing new to build: receivables, payables and unreconciled already read
  the `link` table (step 3). With the links in place, July is **9 of 9**.
- Unreconciled was changed to a running total (Keerthika's decision): August
  and September show 2 lines / Rs 708 (July's Rs 590 ECS return charge plus
  August's Rs 118 cheque-book charge, both never booked in Tally).
- Checks: opening balance + each month's net cash flow = that month's
  closing balance, for all 3 months.

## Step 9: tuning and robustness

- July: links F1 1.000, exceptions F1 1.000, MIS 9 of 9.
- August / September (no key): party vouchers with no SAP link: 0 / 1;
  review links: 0 / 0. The one September voucher (RCT-0557) is a round-sum
  "RA bill (part payment)" with no invoice number that fits several open
  invoices; we don't guess, and it has its bank link, so no exception.
- Extra tests because we are scored on an unseen month:
  - **Data cut at the end of July / August** (so July or August is the last
    month, like October will be). July stays perfect except 2 vouchers of
    31 July whose bank lines are in August (then they can't be found).
  - **Renamed parties** (a Tally ledger and a bank name changed): July stays
    perfect. The new Tally name is found through its references; the
    unknown bank name through the "only candidate" safety net and bill
    prefixes.
- Speed: a full run takes about 16 seconds (was 44 before two small speed-ups:
  remembering cleaned names, and looking up bank lines by amount).

## Step 10: dashboard (`dashboard/app.py`)

- Built: one Streamlit page with a month filter; the 8 MIS figures; top 5
  vendors; trend charts (revenue vs expenses, closing balance) plus a table
  of all months; the month's exceptions (filter by type) and links (filter
  by type, search by record ID).
- It only reads the output files, so it can't disagree with them. Checked
  with Streamlit's test runner on the real output: for July, August and
  September all 8 figures on screen equal `mis_summary.json`, and the
  exception / link counts equal the CSV files. A test (`tests/test_dashboard.py`)
  checks this on made-up data.
- It opens on `localhost` only (the data is confidential).
- Problem: the browser tool could not take a screenshot here (the page kept
  going blank), so the layout has not been looked at by eye yet. Please open
  it once before the recording (`dashboard.cmd --output output`).
- July scores unchanged: links F1 1.000, exceptions F1 1.000, MIS 9 of 9.

## Step 11: clean-machine test and documents

- **Clean-machine test:** a fresh copy of the project, without `.venv` or
  output, in a temp folder:
  - `sh ./run` and `run.cmd` both produced all files with no installs
    (built-in Python only);
  - their files are byte-identical to each other and to `sample_output/`;
  - a fresh `.venv` + `pip install -r requirements.txt` → **74 tests pass**;
  - July check on that run: links F1 1.000, exceptions F1 1.000, MIS 9 of 9;
  - also worked: an input path with spaces. A missing input folder gives a
    clear error (exit code 1).
- Written:
  - `README.md` (how to run, rules, assumptions, layout);
  - `docs/design_note.md` (tables, indexes, scaling to 50 clients);
  - `docs/how_it_works.md` (walkthrough for the review call);
  - a "Dashboard" section in `decisions.md`;
  - `sample_output/` (July to September).
- Not done (needs Keerthika):
  - look at the dashboard in a browser;
  - the screen recording;
  - Git (commit, push to the private repo, share with Zenalyst).

## Extra: dashboard login and professional look

- **Login:**
  - a centred sign-in card;
  - passwords stored only as a salted PBKDF2 hash, checked with
    `hmac.compare_digest`;
  - the account comes from environment variables, otherwise a demo account
    (`reviewer` / `Zenalyst@2026`);
  - 5 wrong tries mean a 30-second wait;
  - Log out is in the sidebar;
  - `tools/make_password_hash.py` makes a new hash.
- **Look:**
  - a theme in `.streamlit/config.toml`;
  - the sidebar has the app name, the user, the month and Log out;
  - the header shows the month and the data source;
  - 8 KPI cards in Indian style, each with its change vs the previous month;
  - tabs for Overview (cards, top 5 vendors as chart + table, trend
    charts), Exceptions and Links (filters, search, CSV download);
  - chart axes in lakhs/crores, and friendly empty and missing-output
    messages.
- **Code:** split into `dashboard/app.py`, `auth.py`, `components.py` and
  `formatting.py`. The core (`misdash/`), the `run` command and the output
  files are unchanged.
- **Checked in Chrome:** sign in, all three tabs and log out work. The month
  labels on the trend charts were sideways and squashed the charts, so they
  are now horizontal.

## Extra: dashboard redesign

- **Design system** in `dashboard/style.css`: Inter, indigo primary, navy
  sidebar, white cards, status colours used only for meaning; Streamlit
  branding hidden.
- **Login:** split screen. On the left, a gradient panel with the logo,
  tagline and 3 features; on the right, a white card with a styled error
  alert and a "Demo access" box.
- **Dashboard:**
  - the sidebar has the logo, "Reporting period" and an account box at the
    bottom;
  - the header shows a month chip;
  - 8 HTML KPI cards in 4 groups, each with a short value, the exact value
    and a % change pill;
  - a reconciliation summary strip;
  - chart cards: grouped bars, a balance area chart, and top vendors with
    value labels;
  - exceptions and links as styled tables with pills, search and CSV
    download;
  - empty states.
- **Safety:** all text from the files is escaped with `html.escape`.
- **Tests:** the dashboard test now reads every KPI card's HTML and checks
  both amounts against `mis_summary.json`. A check on the real output
  shows all 8 cards equal the file for July, August and September.
- **Checked in Chrome:** the full width and 1280px.
  - Fixed: a gap above the login panel, the card not centred, a
    16px gap from the style block, the account box not at the bottom, long
    labels wrapping, and grey input boxes.
  - Problem: Playwright kept closing its tab, and Chrome's window was
    maximised; so the 1280px check was done by limiting the app's width
    inside Chrome.
- Screenshots in `docs/screenshots/`, shown in the README.
