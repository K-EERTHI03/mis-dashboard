# How it works: a walkthrough for the review call

This explains the whole project in plain English: what each file does, the
tables, every matching rule and why, how each MIS figure is calculated, how
to run things, and the questions reviewers are likely to ask.

---

## 1. The problem in one paragraph

The company's money is recorded in three places:
- **SAP** has the invoices: what customers owe us and what we owe vendors.
- **Tally** is the bank book: what our accountant says was received or paid.
- **The bank statement** shows the money that really moved.

We must connect them: invoice ↔ Tally voucher ↔ bank line. We point out
whatever doesn't connect, and calculate monthly management figures (MIS)
from the result.

Two things make it hard:
- **The same thing looks different in each system.** Names are spelled
  differently, dates are in different formats, and the customer deducts TDS
  before paying.
- **The links aren't always one-to-one.** Part payments, several invoices
  paid at once, and several vouchers paid in one bank line all happen.

---

## 2. What happens when you type `run`

```
run --input <data folder> --output <out folder>
```

`run` (Mac/Linux) and `run.cmd` (Windows) just find Python and start
`misdash/__main__.py`. That file checks the arguments and calls
`pipeline.run_pipeline`, which does five things in order:

1. **Load** the three CSV files into the database (raw tables), then
   **clean** them (real dates, real numbers, one direction field).
2. **Understand** each record:
   - work out its party;
   - read its references and cheque number;
   - learn each party's TDS rate.
3. **Match:** find duplicates, link SAP → Tally, link Tally → bank, and make
   the exceptions.
4. **Calculate the MIS figures** for every month.
5. **Write** the output files.

Every run rebuilds the result tables from scratch, so running twice gives
the same files.

---

## 3. Every file and what it does

| File | What it does |
|---|---|
| `run`, `run.cmd` | Start the program on Mac/Linux and on Windows. They only find Python and pass the arguments on. |
| `misdash/__main__.py` | Reads `--input` / `--output`, checks the folder holds the 3 files, then calls the pipeline. |
| `misdash/pipeline.py` | The five steps above, in order. Prints a short summary. |
| `misdash/settings.py` | **Every tunable number and keyword in one place:** date windows, the ₹100 limit, TDS rates, name-matching thresholds, the words that identify salary, GST and so on. |
| `misdash/schema.sql` | Creates all database tables and indexes. |
| `misdash/database.py` | Opens the SQLite file and runs `schema.sql`. |
| `misdash/parsing.py` | Turns text into values: all the date formats into `YYYY-MM-DD`, and "16,11,944.26" into 1611944.26. |
| `misdash/loader.py` | Loads the CSV files into the raw tables, then builds the clean tables (`party`, `invoice`, `voucher`, `bank_line`). |
| `misdash/references.py` | Reads text: invoice references in narrations ("against Inv 2129, 2144", "bill no SBC/897/26-27"), cheque numbers, "part payment", and splits a bank description into name + references. |
| `misdash/parties.py` | Decides **who** each voucher and bank line is about. Uses invoice references first, then name similarity. Also gives payments with no invoice a **kind**: salary, GST, TDS, PF/ESI, loan, rent, bank charges, interest. |
| `misdash/tds.py` | **Learns each party's TDS rate** from vouchers that name their invoices exactly. |
| `misdash/money.py` | Small money helpers: TDS amount, expected cash (gross − TDS), "is this invoice fully paid?". |
| `misdash/records.py` | Shared helpers: days between dates, "is this a digit typo?", "which groups of 2–4 items add up to X?", saving links with their match_id. |
| `misdash/duplicates.py` | Finds vouchers entered twice, and SAP bills entered twice. |
| `misdash/match_sap_tally.py` | The SAP → Tally passes (section 5). |
| `misdash/match_tally_bank.py` | The Tally → bank passes (section 6). |
| `misdash/exceptions.py` | Decides each record's one exception, and writes a note a finance person can act on. |
| `misdash/matching.py` | Runs the matching steps in the right order. |
| `misdash/mis.py` | Calculates the MIS figures for each month. |
| `misdash/writer.py` | Writes `matches.csv`, `exceptions.csv` and `mis_summary.json`: the top level plus one folder per month. |
| `dashboard/app.py` | The dashboard page: login check, sidebar, header, the three tabs. It only **reads** the output files. |
| `dashboard/auth.py` | The login: password hashing (PBKDF2), the check, the 5-attempts / 30-seconds lock, the login card. |
| `dashboard/components.py` | The pieces of the page, each a small function returning HTML: login panel, KPI cards, summary strip, chart cards, exceptions and links tables, empty states. Text from the files goes through `html.escape`. |
| `dashboard/formatting.py` | ₹ amounts in Indian style (₹1,23,45,678.00; ₹5.08 Cr), the % change vs the previous month, month names. |
| `dashboard/style.css` | The design: Inter font, colours, cards, sidebar, login page, tables. |
| `.streamlit/config.toml` | Dashboard theme (colours, font) and settings (localhost only, menu hidden). |
| `dashboard.cmd`, `dashboard.sh` | Start the dashboard from the project folder (so the theme is found). |
| `tools/make_password_hash.py` | Prints a salted hash for a new dashboard password. |
| `tools/check_july.py` | Compares our July output with the answer key: precision, recall and F1 for links and exceptions, plus the MIS differences. |
| `tools/sanity_check.py` | Health numbers for months without a key: vouchers with no SAP link, review links, unlinked records, exceptions by type. |
| `tests/` | 84 automatic tests (pytest). |
| `docs/decisions.md` | Every assumption and rule, with the reason. |
| `docs/design_note.md` | The database design, the indexes, and scaling to 50 clients. |
| `docs/progress.md` | What was built at each step, and the scores. |
| `sample_output/` | Our output files for July to September. |

---

## 4. The database tables

The database is one SQLite file, `<output>/mis.sqlite`, in three layers.

**Raw layer.** These tables hold each file exactly as given, as text:

| Table | Holds |
|---|---|
| `raw_sap`, `raw_tally`, `raw_bank` | One row per line of the file. The primary key is the record's own ID (Document No, Voucher No, Txn ID), so loading the same file twice **replaces** rows instead of duplicating them. |

**Clean layer.** These tables hold real values:

| Table | Holds |
|---|---|
| `party` | One row per SAP customer or vendor: ID, name, kind (customer/vendor), learned TDS rate. **The SAP ID is the master ID.** |
| `party_alias` | Every Tally ledger name and bank name we mapped to a party, and *how* (references, name similarity, or category). Useful for explaining a link. |
| `invoice` | SAP invoices: sales/purchase, party, reference, posting date, net, GST, gross. |
| `voucher` | Tally vouchers, with one amount and a direction (in/out) instead of two half-empty columns. Also: party, kind, references found, cheque number, part-payment flag. |
| `bank_line` | Bank lines, the same way, plus balance and file order (`row_order`). |

**Results layer.** These tables are rebuilt on every run:

| Table | Holds |
|---|---|
| `link` | One row per link: match_id, left/right record, exact/fuzzy/review, confidence, reason, **the rule that made it**, and the amount it covers. `UNIQUE` stops the same pair being linked twice. |
| `exception_item` | One row per flagged record. The primary key is (source, record ID), so **at most one exception per record**. |
| `mis_month`, `mis_top_vendor` | The MIS figures and the top 5 vendors per month. |

**Indexes** sit on party, date and amount columns (what the matching looks
up), and on link IDs ("is this record linked?"). Details are in
`design_note.md`.

---

## 5. SAP → Tally matching (`match_sap_tally.py`)

The key idea is that **each invoice has a "remaining amount":** gross − TDS −
what earlier links already covered. A voucher can only take money from
invoices of **its own party**, posted **on or before** its date. That is how
part payments across months are followed.

The passes run surest first. Each pass looks only at what is still open.

| Pass | Rule | Type | Why |
|---|---|---|---|
| 1 | The narration names the invoice(s) **exactly** and the amount fits: it equals the remaining amount; or it is marked part payment and is smaller; or (one invoice) it is within ₹100 / one digit off. | exact 1.0 | The surest evidence: a correct reference **and** an agreeing amount. |
| 2 | Party + amount: exactly one open invoice of this party has exactly this remaining amount. | fuzzy 0.85 | No usable reference, but the amount is very specific (paise). This also finds the **last part** of a part payment. |
| 3 | Combination: exactly one group of 2–4 open invoices of this party adds up to it. | fuzzy 0.85 | One payment for several bills (e.g. RCT-0416 = INV-2110 + INV-2112). |
| 4 | Part payment without a usable reference: exactly one open invoice has more than this left. | fuzzy 0.85 | Round-sum part payments ("RA bill"). |

- Passes 2–4 **repeat** until nothing new links, because linking one part
  can reveal the next.
- **A reference only counts if the amount agrees.** Narrations sometimes
  name the wrong invoice ("Inv 2118" for another customer's bill). Then the
  amount decides, and the link is fuzzy.
- **A reference with a typo is never exact.** "SBC/887" is not "SBC/897",
  so it falls through to pass 2 and becomes fuzzy, like the key.
- **When several invoices fit**, we break the tie in this order:
  1. an invoice that looks like a typo of the narration's reference;
  2. the oldest invoices, because bills are paid oldest first.

  If it is still a tie, we **don't guess**: `review` links plus a
  `needs_review` exception. A wrong link costs points; a review link costs
  nothing.
- **TDS:** cash = gross − round(rate × net). Rates are *learned*, never
  written per vendor:
  - For each voucher that names its invoices exactly, we try the allowed
    rates (0, 0.1%, 1%, 2%, 5%, 10%) and see which one gives the amount paid.
    Each party gets the rate most of its payments agree on.
  - A party with no such payment: matching tries every rate and accepts a
    fit only if exactly one rate works.

---

## 6. Tally → bank matching (`match_tally_bank.py`)

"Same who" means the same SAP party, or the same kind of payment (salary,
GST, TDS, PF/ESI, loan, rent, interest). The **date window** lets the bank
line be 5 days before to 8 days after the voucher. When both records carry
the same cheque number, the window is 15 days (cheques take time to clear).

| Pass | Rule | Type | Example |
|---|---|---|---|
| 1 | Same amount + same who + date window, closest dates first | exact 1.0 | most payments; interest journal ↔ interest credit |
| 1b | Name not recognised, but the voucher and line are each other's **only** possible partner (same amount, direction, window) | fuzzy 0.8 | a new vendor name in new data |
| 2 | The monthly bank-charges journal ↔ the charge lines of that month that add up to it | fuzzy 0.8 | JNL-0089 = 80 × 29.50 + 17.70 |
| 3 | Several vouchers ↔ one bank line, exactly | fuzzy 0.8 | RCT-0419 + RCT-0420 |
| 4 | One voucher ↔ one bank line, amounts differ by ≤ ₹100 or one digit | fuzzy 0.8 | ₹23.60 customer bank charge, 105686.66 vs 105668.66 |
| 5 | Several vouchers ↔ one bank line, within ₹100 | fuzzy 0.8 | two receipts in one credit, less a charge |

- For pass 2, if all the charge lines add up to more than the journal, we
  leave out the **fewest** lines that explain the difference. Those lines
  stay unmatched: "Bank charge not booked in Tally" (the ₹590 in July).
- Passes 4 and 5 also record an `amount_mismatch` exception on the
  voucher(s).
- **No fixed list of charge amounts:** the brief warned against that. The
  ₹100 and one-digit rule is general.

**match_id:** each Tally voucher's links (to invoices and to the bank) share
one ID, so a whole payment chain reads as one group.

---

## 7. Exceptions (`exceptions.py`)

Each record gets at most one exception, the most specific one:
**duplicate > amount_mismatch > needs_review > unmatched**.

| Type | When | Example note |
|---|---|---|
| duplicate (voucher) | Same party, amount and references, ≤ 5 days apart, and the bank shows only one payment. The **later** copy is flagged and gets no links. | "Same payment entered twice (see PMT-1831)" |
| duplicate (SAP bill) | Same party and gross amount, same reference written differently (HEH-752 vs HEH/752/26-27). | "...; Tally voucher PMT-2273 pays this copy, so the bill was paid twice" |
| amount_mismatch | Voucher and bank line are the same transaction, amounts differ. Flagged on the **voucher**. | "Bank credit is Rs 29.50 less than the voucher: customer's bank deducted charges" |
| needs_review | A voucher whose type contradicts the money (a "Receipt" that paid a vendor), or a real tie. | "Booked as a Receipt but the money went out...; correct the voucher type in Tally" |
| unmatched | A bank line with no voucher, or a voucher with no bank line. | "Bank charge not booked in Tally", "Cheque 000370 not yet cleared by the bank; check the next statement" |

**Not exceptions:**
- an invoice that simply isn't paid yet (that's normal business);
- a party voucher with its bank link but no invoice link.

---

## 8. The MIS figures (`mis.py`)

All amounts are rupees, rounded to 2 decimals.

| Figure | How it's calculated |
|---|---|
| revenue | Sum of **net** amounts of SAP sales invoices posted in the month. |
| expenses | Sum of net amounts of SAP purchase invoices posted in the month. |
| net_cash_flow | Bank credits − bank debits dated in the month. |
| closing_bank_balance | The balance on the month's **last** bank line (file order). |
| receivables_outstanding | Gross of sales invoices posted by month end that are **not fully received**. "Fully received" means the linked Tally vouchers dated on or before month end cover gross − TDS (within ₹1). |
| payables_outstanding | The same for purchase invoices. |
| top_5_vendors | Purchase invoices posted in the month, grouped by SAP vendor ID, summed on net, highest first, top 5. |
| unreconciled_count / amount | **Running total:** bank lines dated on or before month end with no link to a voucher dated on or before month end. The amount is the sum of absolute amounts. |

- `review` links are not trusted here.
- **Check:** opening balance + each month's net cash flow = that month's
  closing balance (true for all 3 months).

---

## 9. How to run everything

**Main command** (built-in Python 3.9+ only):
```powershell
.\run.cmd --input ..\Zenalyst_MIS_Assignment_Data\Zenalyst_MIS_Assignment_Data --output output
```
On Mac/Linux it is `./run --input ... --output ...`.

**Compare with the July key:**
```powershell
.\.venv\Scripts\python tools\check_july.py --key ..\Zenalyst_MIS_Assignment_Data\Zenalyst_MIS_Assignment_Data\answer_key_july --ours output\2026-07
```
Add `--show 20` to list missing and extra links.

**Health numbers for every month:**
```powershell
.\.venv\Scripts\python tools\sanity_check.py --output output
```

**Tests:**
```powershell
.\.venv\Scripts\python -m pytest -q
```

**Dashboard** (from the `mis-dashboard` folder):
```powershell
.\.venv\Scripts\python -m streamlit run dashboard\app.py -- --output output
```
It opens <http://localhost:8501> in the browser. Sign in with the demo
account `reviewer` / `Zenalyst@2026`, or your own (see the README).

**Fresh setup of the venv** (only for the dashboard and tests):
```powershell
py -3 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
```

**Where to change a rule live:** almost always `misdash/settings.py`. For
example, change `AMOUNT_DIFF_LIMIT = 100.00` or `DATE_WINDOW_AFTER_DAYS = 8`,
rerun, then rerun `check_july.py` to see the effect.

---

## 10. Likely questions, with answers

**Q: Did you hard-code anything for July–September?**
No:
- no IDs, names, amounts or months appear in the code;
- TDS rates are learned per party, party names are mapped by references
  and similarity, and the months come from the data;
- every tunable number is in `settings.py`.

We also tested on data cut at the end of July and of August, and on data
with renamed parties.

**Q: How do you avoid duplicates when importing twice?**
Every raw table's primary key is the record's own ID, and we load with
`INSERT OR REPLACE`. A second import replaces rows instead of adding them.
There is a test for this (`test_loading_twice_does_not_duplicate`).

**Q: Why passes, surest first?**
A sure link should claim its records before a weaker rule can take them by
mistake. Each later pass sees only what's left, so there are fewer choices
and fewer wrong guesses.

**Q: Why is a typo'd reference "fuzzy" and not "exact"?**
That is the key's convention, and it is honest: we matched on party and
amount, not on the reference.

**Q: What if a reference points at the wrong invoice?**
The amount wins. A reference counts only if the amount (net of TDS) also
agrees.

**Q: How do you handle part payments?**
Each invoice has a remaining amount. A payment marked part payment reduces
it. The final part is found because its amount equals exactly what is left
(pass 2), even months later.

**Q: How do you know the TDS rate?**
We learn it from payments that name their invoice exactly. We try each
allowed rate and see which one gives the amount paid. The rate most of a
party's payments agree on wins.

**Q: What happens with ties?**
- First, prefer an invoice that looks like a typo of the narration's
  reference.
- Then prefer the oldest invoices.
- If it is still a tie, make `review` links and a `needs_review` exception.
  A wrong link costs points; a review link doesn't.

**Q: Why is unreconciled a running total?**
- The brief says "by month end", like receivables and payables, which are
  running totals.
- A bank reconciliation carries old items forward until they are cleared.

So July's unbooked ₹590 charge still counts in later months.

**Q: The Receipt that was really a payment (RCT-0497)?**
We trust the bank and the party type (a vendor is paid, not paying), so we
match it as a payment. It gets `needs_review`, asking accounts to fix the
voucher type.

**Q: Cheques written at month end that haven't cleared?**
They stay `unmatched`, with the note "not yet cleared; check the next
statement". When the next month's bank data arrives, the 15-day cheque
window links them automatically.

**Q: Why is the July key's duplicate (PMT-1841) not linked?**
It is the second entry of the same payment, and the bank shows only one.
Linking it would double-count the money, so it gets only the `duplicate`
exception.

**Q: How fast is it? Would it scale?**
About 15 seconds for 3 months. For 50 clients × 10 lakh transactions a
month (see `design_note.md`) we would:
- move to Postgres, with a `client_id` everywhere and tables partitioned by
  client and month;
- load only new rows;
- match only open items, with the candidate search done as indexed SQL
  joins;
- run one worker per client.

**Q: Why no pandas?**
The core only needs reading CSVs and simple loops. Built-in Python means the
scored command runs on a clean machine with nothing to install. Streamlit
(for the dashboard only) brings pandas with it.

**Q: Is the output deterministic? Any AI in it?**
Yes, it is deterministic, and there is no AI or LLM call. Every loop goes in
a fixed order (dates, then IDs), so the same input gives byte-identical
files. We checked this on Windows and with the `sh` script.

**Q: How do the dashboard numbers equal the output files?**
The dashboard reads the files and calculates nothing. A test runs the page
and checks the tiles against `mis_summary.json`.

**Q: How does the login work? Are passwords safe?**
- No password is stored. We keep only a salted PBKDF2-SHA256 hash
  (600,000 rounds), made with Python's built-in `hashlib`.
- To check a password, we hash it again with the same salt and compare with
  `hmac.compare_digest`, which takes the same time wherever the difference
  is.
- The account comes from environment variables, so no secret is in the
  repo. A demo account is used only when they are not set.
- After 5 wrong tries the user waits 30 seconds.
- For real use we would add HTTPS, per-user accounts in a database, and
  ideally the company's single sign-on.

**Q: How did you make Streamlit look like this?**
- A small design system in `dashboard/style.css`.
- The cards and tables are plain HTML built by small functions in
  `components.py`.
- Streamlit's own widgets (inputs, buttons, tabs, sidebar) are coloured
  through its theme in `.streamlit/config.toml`.
- Containers get a `key`, which gives them a CSS class we can style; that is
  how the chart cards and the login panel are made.
- Anything from the data files is escaped with `html.escape` before it goes
  into HTML.

**Q: Where does "vs previous month" come from?**
It is the difference between two months in the same `mis_summary.json`. The
dashboard still calculates no MIS figure itself.

**Q: What would you improve with more time?**
- Show the "why" of a link (`link.rule`, `party_alias.method`) on the
  dashboard.
- Ask the finance team to confirm the cut-off rules (cheques near month
  end).
- Add per-client settings.
- Write more unit tests for each matching pass.
