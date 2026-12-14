# Decisions and assumptions

Every choice we made where the brief left room. The numbers mentioned here
live in `misdash/settings.py`. This file will go into the README.

## Running and output

- **One command:** `run --input <folder> --output <folder>`. `run` is for
  Mac/Linux and `run.cmd` is for Windows. Both start `python -m misdash`.
- **Built-in Python only for the core** (csv, sqlite3, difflib): nothing to
  install, so the command can't fail on a missing package. It needs Python 3.9
  or newer. Only the dashboard needs an extra package (Streamlit).
- **All months are matched together**, because invoices are paid across
  months. The output is then split by month.
- **Output layout:**
  - `mis_summary.json` at the top level holds **every** month, keyed `"YYYY-MM"`.
  - `matches.csv` and `exceptions.csv` at the top level hold **only the latest
    month** in the input (the month that is scored).
  - `<output>/YYYY-MM/` holds the three files for each month.
- **Which links belong to a month** (as in the README): SAP-Tally links whose
  Tally voucher is dated in the month, and Tally-bank links where the voucher
  or the bank line is dated in the month. An exception belongs to the month of
  its record's own date.
- **The database** (`mis.sqlite`) is created in the output folder. Raw rows are
  keyed by their ID, so loading twice never duplicates. The tables we
  calculate (links, exceptions, MIS) are rebuilt on every run.

## Loading and cleaning

- Each file is first copied as text into a `raw_` table, then cleaned into
  `party`, `invoice`, `voucher` and `bank_line`.
- **One date reader for all files.** It knows dd.mm.yyyy, dd/mm/yyyy,
  d-Mon-yy, d-Mon-yyyy and yyyy-mm-dd. Slash dates are read day first
  (Indian style). An unknown format is an error, never a guess.
- **Amounts:** commas (Indian or Western), spaces and the rupee sign are
  removed. Stored as numbers rounded to 2 decimals.
- **One amount plus a direction** (`in`/`out`) instead of two Debit/Credit
  columns. In Tally, Debit = in. On the bank statement, Credit = in. The
  Tally direction is taken from the columns as booked, even when the voucher
  type disagrees (see RCT-0497 below).
- **Parties:** one row per SAP Customer/Vendor ID. Sales means customer,
  purchase means vendor.
- **A row we can't read** (bad date or amount) is skipped with a warning
  printed, so one bad row in new data never stops the whole run. The July to
  September data has no such rows.
- **Bank row order** is kept (`row_order`), because the closing balance is
  the balance on the month's last line in statement order.

## Who each record is about (parties.py, references.py)

- **The SAP Customer/Vendor ID is the master ID.** Tally ledger names and bank
  names are mapped to it, and each mapping is stored with its method in
  `party_alias`.
- **Payments with no invoice** (salaries, GST, TDS, PF/ESI, loan EMI, rent,
  bank charges, interest) are recognised by keyword rules in `settings.py`,
  checked against the Tally ledger name and the bank description. These
  records get a category and no party. Bank charges are checked first,
  because "RTGS CHGS INCL GST" also contains "GST".
- **Tally ledger → party.** In order:
  1. **Reference votes:** each reference in the ledger's narrations that is
     exactly an SAP reference votes for that invoice's party. A ledger goes
     to the party with at least 60% of the votes. That needs at least two
     votes, or one vote that the name doesn't contradict. One wrong reference
     (like "Inv 2118" for Shivalik) can't outvote the rest.
  2. **Name similarity**, otherwise.
- **Name similarity** compares words. It ignores words like Pvt, Ltd, Sri
  and LLP, and reads "&" as AND. Words match when they are the same, a short
  form ("Edu" = Educational, the bank's cut-off "SOC" = Society), plural or
  singular, two words written as one ("Saikrupa" = "Sai Krupa"), or initials
  ("RMC" = Ready Mix Concrete, "OA" = Owners Association). The best party is
  used only if it scores at least 0.4 **and** beats the second best by 0.2.
  Otherwise we don't guess.
- **Bank line → party:**
  1. The bank name (up to 22 characters after the IFSC code or cheque number)
     is compared with the SAP name and the Tally ledger names already mapped.
  2. If that is unclear, the references after the name decide. Every vendor
     has its own bill prefix in SAP (SBC = Sri Balaji Cements), and INV
     numbers belong to one customer.
- **References** are put into one spelling: "Inv 2113", "INV2113" and
  "INV-2113" all become INV-2113. An **exact** reference means the same
  spelling as in SAP, so a typo such as SBC/887/06-27 is not exact.
- **TDS rates are learned, never written down per vendor.** We use vouchers
  that name their invoice(s) exactly, belong to the same party and are not
  part payments. For each one we try every allowed rate. If exactly one rate
  gives the voucher amount (within ₹1), that rate gets a vote. Each party
  takes its most-voted rate. If two rates tie, no rate is set, and the
  matching tries every rate for that party.
- On the July–September data, every voucher and bank line is identified (none
  unknown). The mapping agrees with every party in the July answer key's
  links. All 51 parties get a rate, in the expected pattern: materials 0.1%,
  labour contractors 1% or 2%, equipment hire and customers 2%,
  consultants 10%.

## Matching

- Matching runs in passes, surest first. Each pass only looks at records still
  unmatched. Every link stores the rule that made it (`link.rule`).
- **All months are matched together**, using everything in the input. A
  payment in September can use up an invoice, and that helps decide an
  earlier tie.
- **SAP → Tally** (`match_sap_tally.py`). Only party vouchers take part, never
  duplicates. A voucher pays only invoices of its own party that were posted
  on or before the voucher date. Each invoice has a **remaining amount**:
  gross − TDS, minus what earlier links already covered.
  1. **Reference + amount (exact 1.0).** The narration names the invoice(s)
     exactly, and one of these holds:
     - the amount equals the sum of the remaining amounts;
     - it says part payment and the amount is less than the remaining
       amount;
     - (one invoice only) the amount is within ₹100 or one digit off.
  2. **Party + amount (fuzzy 0.85).** Exactly one open invoice of the party
     has exactly this remaining amount. This also finds the **last part of
     a part payment** (its amount equals what is left).
  3. **Combination (fuzzy 0.85).** Exactly one group of 2–4 open invoices of
     the party adds up to it.
  4. **Part payment without a usable reference (fuzzy 0.85).** Exactly one
     open invoice of the party has more than this amount left.

  Passes 2–4 repeat until nothing new links, because one link can make
  another possible.
- **Tie-breakers** when several invoices fit, in order:
  1. Invoices that look like a typo of the narration's reference (same
     prefix, one digit different or two swapped).
  2. **The oldest invoices**, because bills are normally paid oldest first.
  3. If it is still a tie, there is no link: a `review` link goes to each
     candidate, plus a `needs_review` exception.
- **TDS rate for a party with no learned rate:** matching tries every allowed
  rate and accepts a fit only if exactly one rate works. After matching, the
  party keeps the rate its matched payments used, if they all agree. The
  MIS needs that rate to know when an invoice is fully paid.
- **Which way the money goes:** for a party voucher, money goes out to a
  vendor and comes in from a customer, whatever the voucher type says. A
  "Receipt" booked for a payment to a vendor (RCT-0497) is therefore matched
  as a payment, and gets a `needs_review` exception.
- **Tally → bank** (`match_tally_bank.py`). "Same who" means the same SAP
  party, or the same kind of payment (salary, GST, TDS, PF/ESI, loan, rent,
  interest).
  1. **Same amount + same who + date window (exact 1.0).** Pairs are taken
     closest date first.
  1b. **Safety net for names we can't recognise (a new name in new data):**
     same amount, same direction and inside the date window, but only if the
     voucher and the bank line are each other's only possible partner
     (fuzzy 0.8).
  2. **Monthly bank-charges journal (fuzzy 0.8).** It is linked to the charge
     lines of its month that add up to it. If all of them add up to more,
     we leave out the fewest lines that make up the difference; those lines
     stay unmatched ("Bank charge not booked in Tally").
  3. **Several vouchers → one bank line (fuzzy 0.8):** exactly one group of
     2–4 that adds up exactly.
  4. **Amounts differ (fuzzy 0.8):** same who and date window, within ₹100 or
     one digit off. The closest amounts are paired first.
  5. **Several vouchers → one bank line with a small difference (fuzzy
     0.8):** the group total is within ₹100 of the bank line (for example two
     receipts in one credit, less the customer's bank charge). Every voucher
     in the group gets an `amount_mismatch` exception.
- **Date window:** the bank line can be up to **5 days before** or 8 days
  after the voucher. The 5 days before was widened from 3 after August data
  showed a receipt booked in Tally 4 days after the money arrived. With a
  matching cheque number, the window is 15 days either way; different cheque
  numbers never match.
- **The interest journal** links to its interest credit (same amount), with
  the reason "Journal books this interest credit".
- **TDS:** cash = gross − round(rate × net). The rate is learned per party from
  sure matches, choosing from 0, 0.1%, 1%, 2%, 5%, 10%. We allow ±₹1 for
  rounding.
- **A reference counts only if the amount (net of TDS) agrees.** If the
  reference points at an invoice whose amount does not fit, the amount wins
  and the link is made on party + amount (fuzzy).
- **Amounts differ:** no fixed list of charge amounts (₹17.70, ₹23.60…) is
  used, only the general ₹100 / digit-typo rule.
- **match_id:** one per Tally voucher, shared by its invoice links and its bank
  links. It is numbered in voucher date order.

## Exceptions

- At most one per record. Order of priority: `duplicate`, `amount_mismatch`,
  `needs_review`, `unmatched`.
- `needs_review` is used only for real ties. The aim is zero on July, as in
  the key, because every extra exception costs points.
- **A voucher that names a bill we can't find in SAP:** if the voucher already
  has its bank link, no exception.
- **An SAP invoice that simply isn't paid yet is not an exception.**
- **Duplicate vouchers:** the later copy gets the `duplicate` exception and no
  links.
- **Duplicate SAP invoice** (for example HEH-752 repeating HEH/752/26-27): the
  later copy gets a `duplicate` exception. If a Tally payment names it exactly
  and the amount fits (PMT-2273), it is still linked, because the money really
  left the bank. The note then says the bill was paid twice.
- **Wrong voucher type** (a "Receipt" that is really a payment, like RCT-0497):
  we trust the bank for the direction of money and match it as a payment.
  It gets a `needs_review` exception asking for the type to be corrected in
  Tally.
- **Cheques not yet cleared at the end of the data:** `unmatched`, with a note
  to check the next bank statement. The same applies to any voucher with no
  bank line.
- **Duplicate voucher test:** same party, direction, amount and references, at
  most 5 days apart, **and** the bank shows only one such payment. Paying the
  same amount twice in a week can be real, and then the bank shows it twice.
- **Duplicate SAP invoice test:** same party, same gross amount, and
  references with the same prefix and number written differently.
- **amount_mismatch notes:** "Bank credit is Rs X less than the voucher:
  customer's bank deducted charges" when less money arrived; otherwise
  "Voucher says A, bank paid/received B".

## MIS figures

- **revenue / expenses:** SAP net amount of sales / purchase invoices posted
  in the month. A duplicate SAP invoice is still counted, as the definition
  says (the exception points it out).
- **net_cash_flow:** bank credits minus bank debits dated in the month.
- **closing_bank_balance:** balance on the last bank line of the month, in
  file order.
- **receivables / payables outstanding:** invoices posted on or before month
  end and not yet fully covered, counted at full gross. "Fully covered" means
  the Tally vouchers dated on or before month end that link to the invoice
  cover gross − TDS (within ₹1).
- **top_5_vendors:** purchases posted in the month, grouped by SAP vendor ID
  and summed on net amount, highest first. The SAP vendor name is shown.
- **unreconciled is a running total.** At month end we count every bank line
  dated **on or before month end** (earlier months included) that has no
  link to a Tally voucher dated on or before month end. We report the count
  and the sum of the absolute amounts. Why:
  - The brief says "in the month" for the flow figures (revenue, expenses,
    net cash flow) but "by month end" for this one. That is the same wording
    as receivables and payables outstanding, which are running totals.
  - A bank reconciliation carries old unreconciled items forward until they
    are cleared. For example, July's ₹590 ECS return charge is never booked
    in Tally, so it still counts in August, September and October.
- **`review` links are not trusted** for the MIS figures: they don't make an
  invoice paid or a bank line reconciled.
- **TDS rounding:** TDS is rounded to the rupee, half up (₹27,792.50 →
  ₹27,793), not with Python's `round()`, which rounds a half to the even
  number.
- **Months reported:** every month that has a bank line or a Tally voucher.
  SAP also holds older open invoices (May, June). They count in the
  outstanding figures, but those months get no report of their own.
- The MIS figures are stored in the database (`mis_month`,
  `mis_top_vendor`). The JSON files and the dashboard both read from there,
  so they always show the same numbers.

## Dashboard

- The dashboard (`dashboard/app.py`) only **reads** the output files. It
  calculates nothing, so its numbers always equal the files.
- It opens on `localhost` only, because the data is confidential.
- The trend is two separate charts (revenue vs expenses; closing balance),
  never one chart with two scales. A table of all months sits under them.
- Streamlit is needed only for the dashboard. The `run` command uses
  built-in Python only, so a clean machine needs no installs to produce the
  scored files.

### Login (added after step 11)

- **Why a login:** the dashboard shows a client's confidential financial
  data, so nobody should see it just by opening the address. It still runs
  on `localhost` only.
- **How passwords are stored:** never as text. We store a salted hash
  (`pbkdf2_sha256$iterations$salt$hash`) made with Python's built-in
  `hashlib.pbkdf2_hmac`:
  - SHA-256, 600,000 rounds (OWASP's 2023 advice), so guessing is slow;
  - a random 16-byte salt per password, so equal passwords get different
    hashes and ready-made tables of common hashes are useless.
- **How a password is checked:** we hash it again with the stored salt and
  compare with `hmac.compare_digest`, which takes the same time wherever the
  difference is. The password check runs even when the username is wrong,
  so the timing doesn't reveal valid usernames.
- **Where the account comes from:** the environment variables
  `MIS_DASHBOARD_USER` and `MIS_DASHBOARD_PASSWORD_HASH`, so no secret is in
  the code or the repo. If they are not set, a **demo account** is used, so
  reviewers can log in straight away. Its username and password are in the
  README. Only the demo password's hash is in the code. It is for review
  only and must be replaced (by setting the variables) in real use.
- **The login is kept in `st.session_state`:** per browser session. Reloading
  the page or logging out asks for the password again.
- **5 wrong attempts mean a 30-second wait.** This slows down guessing. It is
  counted per browser session, which is enough for a local demo; a real
  server would count per user or IP in a shared store, and would need HTTPS
  and proper user management (or the company's single sign-on).
- **Look (redesign):**
  - **Design system:** Inter font, indigo #4F46E5 as the one primary colour,
    a dark navy sidebar, white cards (12px corners, soft shadow) on a
    #F8FAFC page, and status colours (green / red / amber / grey) used only
    for meaning: a good or bad change, exception types, match types.
  - **Where it lives:** the design is in `dashboard/style.css`, loaded once
    per page; colours Streamlit draws itself (buttons, tabs, inputs, the
    sidebar) are in `.streamlit/config.toml`. All Streamlit branding (menu,
    footer, Deploy button, header bar) is hidden.
  - **HTML cards:** cards, pills and tables are small HTML snippets in
    `components.py`. Every value that comes from the output files is passed
    through `html.escape` first, so a note can never inject HTML or script.
  - **Icons** are Material Symbols. The font ships with Streamlit, so the
    icons also work offline; Inter falls back to the system font offline.
  - **Amounts:** amounts use ₹ in Indian style: short on cards and chart
    axes (₹5.08 Cr, ₹59 L), exact underneath (₹5,08,34,332.00).
  - **Change vs the previous month:** shown as a %; a pill is green when
    the change is good for the business (for example revenue up, expenses
    or payables down), red when it is bad, and grey when there is no change
    or it is the first month. When the previous value is 0, the change is
    shown as an amount, because a % of 0 means nothing. The change is the
    difference of two numbers in the same `mis_summary.json`, so the
    dashboard still calculates no MIS figure.
  - **Chart colours:** revenue is indigo and expenses orange (#F97316). The
    pair was checked with a colour-blind simulator; every chart also has a
    legend or value labels, so colour is never the only clue.
  - **Checked widths:** checked in Chrome at 1280px and wider. Two long card
    labels were shortened ("Closing balance", "Unreconciled"); the group
    headings above them ("Cash", "Reconciliation") give the context.
