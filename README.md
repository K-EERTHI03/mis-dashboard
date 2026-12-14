# Mini MIS Dashboard

Reconciles a construction company's **SAP invoices**, **Tally bank book** and
**bank statement**. It links each invoice to the voucher that paid it and
each voucher to its bank line, flags what doesn't match, calculates the
monthly MIS figures and shows them on a dashboard.

- One command, built-in Python only. Nothing to install to run it.
- Same input → same output, every time (no LLM, no randomness).
- July result against the answer key: **links F1 1.000, exceptions F1 1.000,
  MIS figures 9 of 9**.

## How to run

Needs **Python 3.9 or newer**. The main command needs no packages.

Mac / Linux:

```sh
./run --input /path/to/data --output ./output
```

Windows (PowerShell or cmd):

```powershell
.\run.cmd --input C:\path\to\data --output .\output
```

The input folder must hold `sap_invoices.csv`, `tally_vouchers.csv` and
`bank_statement.csv` (`opening_balances.json` is optional). A run takes
about 15 seconds.

### What it writes

| File | What |
|---|---|
| `output/mis_summary.json` | MIS figures for **every** month in the input, keyed `"YYYY-MM"` |
| `output/matches.csv`, `output/exceptions.csv` | links and exceptions of the **latest** month in the input |
| `output/YYYY-MM/` | the same three files for each single month |
| `output/mis.sqlite` | the SQLite database (raw, clean and result tables) |

Our output for July to September is in `sample_output/`.

### Dashboard

```sh
pip install -r requirements.txt          # Streamlit (and pytest)
./dashboard.sh --output ./output          # Mac / Linux
```

Windows (PowerShell), from the `mis-dashboard` folder, with the virtual
environment in `.venv`:

```powershell
.\.venv\Scripts\python -m streamlit run dashboard\app.py -- --output output
```

(`.\dashboard.cmd --output output` does the same with the active Python.)
On Windows the dashboard window may print `ConnectionResetError [WinError 10054]`
when the browser refreshes or closes; it is harmless.

It opens in the browser on `localhost` (http://localhost:8501) and asks you
to sign in. Pick the month in the sidebar ("Reporting period"). There are
three tabs:
- **Overview:**
  - the 8 MIS figures as cards, in 4 groups: profit & loss, cash, working
    capital, reconciliation;
  - each card shows the short amount (₹5.08 Cr), the exact amount
    (₹5,08,34,332.00), and the change vs the previous month in green or red;
  - a reconciliation summary (links and exceptions by type);
  - charts: revenue vs expenses, closing bank balance, top 5 vendors.
- **Exceptions:** a count per type, then a table with search, a type filter
  and a CSV download.
- **Reconciliation links:** the same, with match-type pills and confidence
  as a %.

The dashboard only **reads** the output files, so its numbers are always the
file numbers.

| Sign in | Overview |
|---|---|
| ![Login page](docs/screenshots/login.jpg) | ![Overview: KPI cards](docs/screenshots/overview.jpg) |
| **Charts** | **Exceptions** |
| ![Charts](docs/screenshots/charts.jpg) | ![Exceptions tab](docs/screenshots/exceptions.jpg) |

#### Signing in

**Demo login** (used when no account is set up):

| Username | Password |
|---|---|
| `reviewer` | `Zenalyst@2026` |

After 5 wrong attempts you must wait 30 seconds.

**To use your own account and password:**

1. Make a hash of the new password. The script asks for it twice and
   prints the hash:
   ```sh
   python tools/make_password_hash.py
   ```
2. Set two environment variables before starting the dashboard. The demo
   account then stops working. Use single quotes, because the hash contains
   `$`.

   PowerShell:
   ```powershell
   $env:MIS_DASHBOARD_USER = "keerthika"
   $env:MIS_DASHBOARD_PASSWORD_HASH = 'pbkdf2_sha256$600000$...'
   ```

   Mac/Linux:
   ```sh
   export MIS_DASHBOARD_USER=keerthika
   export MIS_DASHBOARD_PASSWORD_HASH='pbkdf2_sha256$600000$...'
   ```

Passwords are never stored, only a salted PBKDF2 hash (see
[docs/decisions.md](docs/decisions.md)).

### Tests and checks

```sh
python -m pytest                                                   # all 84 tests
python tools/check_july.py --key /path/to/data/answer_key_july --ours output/2026-07   # compare with the July key
python tools/sanity_check.py                                       # health numbers for every month
```

## How it works (short)

1. **Load** each CSV into a raw table (text, as given), then clean it into
   `invoice`, `voucher` and `bank_line`. One date reader handles all formats;
   "16,11,944.26" becomes 1611944.26. Primary keys stop duplicates on
   re-import.
2. **Understand each record.**
   - Map Tally ledger names and bank names to the SAP party (by invoice
     references, then name similarity).
   - Recognise payments with no invoice (salary, GST, TDS, PF/ESI, loan,
     rent, bank charges, interest).
   - Read references, cheque numbers and "part payment" from the text.
   - Learn each party's TDS rate from payments that name their invoice.
3. **Find duplicates first**, so the second copy can't take the links.
4. **SAP → Tally**, in passes, surest first:
   1. exact reference + amount (net of TDS);
   2. party + amount, which also finds the last part of a part payment;
   3. a combination of 2–4 invoices;
   4. a part payment without a usable reference.
5. **Tally → bank**:
   1. same amount + same party + date window (−5 to +8 days; 15 days for
      the same cheque number);
   2. the monthly bank-charges journal → that month's charge lines;
   3. several vouchers → one bank line;
   4. amounts differ (within ₹100 or a one-digit typo);
   5. several vouchers → one bank line with a small difference.
6. **Exceptions**, at most one per record: duplicate > amount_mismatch >
   needs_review > unmatched.
7. **MIS figures** from the clean tables and the links.

Ties are never guessed: they become `review` links (there are none in
July–September).

## Matching rules and why

Full list with reasons: **[docs/decisions.md](docs/decisions.md)**. The most
important ones:

- **A reference only counts if the amount agrees.** Narrations sometimes name
  the wrong invoice. The amount (net of TDS) wins, and such a link is
  `fuzzy`, not `exact`.
- **Every invoice has a remaining amount** (gross − TDS − what is already
  paid). This is how part payments across months are followed.
- **TDS rates are learned**, never written per vendor. For each payment that
  names its invoice exactly, we check which allowed rate (0, 0.1, 1, 2, 5,
  10%) gives the paid amount.
- **No fixed list of charge amounts.** "Amounts differ" is a general rule:
  within ₹100 or one digit off.
- **Ties:** first a typo of the narration's reference, then the oldest
  invoices (bills are paid oldest first). Otherwise `review`, never a guess.
- **Every number lives in `misdash/settings.py`** (date windows, ₹100 limit,
  TDS rates, name thresholds, payment-kind keywords).

## Main assumptions

- Only the latest month goes in the top-level `matches.csv` and
  `exceptions.csv`, because that is the scored month. Every month goes in
  `mis_summary.json`, and every month has its own folder.
- **Unreconciled is a running total.** At month end it counts every bank
  line dated on or before month end with no link to a voucher dated on or
  before month end. Old unbooked charges are carried forward.
- An unpaid SAP invoice is not an exception. A party voucher with no SAP
  invoice gets no exception if its bank line is linked.
- **A voucher booked with the wrong type** (a "Receipt" that is really a
  payment to a vendor) is matched by the real money direction, and gets a
  `needs_review` exception.
- **A cheque with no bank line yet** is `unmatched`, with a note to check
  the next statement.
- **A duplicate SAP invoice** keeps its `duplicate` exception, but is still
  linked if a payment names it exactly (the bill was paid twice). It still
  counts in expenses and payables, as the definitions say.

## Project layout

```
run, run.cmd                 the one command (Mac/Linux, Windows)
misdash/                     the code (see docs/how_it_works.md)
  settings.py                every tunable number and keyword
  schema.sql                 the database tables and indexes
  loader.py parsing.py       load and clean the files
  references.py parties.py tds.py   understand each record
  duplicates.py match_sap_tally.py match_tally_bank.py exceptions.py matching.py
  mis.py writer.py pipeline.py __main__.py
dashboard/                   the Streamlit dashboard: app.py (page), auth.py (login),
                             components.py (HTML cards, charts, tables), formatting.py (₹, Indian numbers),
                             style.css (the design: colours, Inter font, cards)
.streamlit/config.toml       dashboard theme and settings
tools/check_july.py          compare with the July answer key
tools/sanity_check.py        health numbers per month
tools/make_password_hash.py  make a password hash for the dashboard login
tests/                       pytest tests
docs/                        decisions, design note, progress log, walkthrough
sample_output/               our output for July-September
```

The input data and the brief are **not** in this repository (confidential).
