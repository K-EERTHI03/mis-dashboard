# Design note

## Database structure (SQLite, `misdash/schema.sql`)

Three layers, each a set of small tables (not one wide table):

| Layer | Tables | What they hold |
|---|---|---|
| Raw | `raw_sap`, `raw_tally`, `raw_bank` | Each file exactly as given, as text, plus its line number. The key is the record's own ID, so a re-import replaces rows and never duplicates them. |
| Clean | `party`, `party_alias`, `invoice`, `voucher`, `bank_line` | Real dates (`YYYY-MM-DD`) and amounts. One amount plus a direction (`in`/`out`). The SAP party ID is the master; `party_alias` records every Tally and bank name mapped to it, and how. Vouchers and bank lines also store their party, payment kind, references, cheque number and part-payment flag. |
| Results | `link`, `exception_item`, `mis_month`, `mis_top_vendor` | One row per link, with match_id, type, confidence, reason and the **rule** that made it. One row per exception (the primary key allows only one per record). The MIS figures per month. |

Constraints do real work:
- `CHECK`s on direction, match type and exception type.
- `UNIQUE (left, right)` on links, so a pair can't be linked twice.
- Foreign keys from invoices, vouchers and bank lines to `party`.

The results layer is rebuilt on every run. Matching is deterministic (no
randomness, no LLM), so the same input always gives the same output.

## Indexes and why

| Index | Used by |
|---|---|
| `invoice(party_id)`, `voucher(party_id)`, `bank_line(party_id)` | "open invoices of this party", "this party's payments" in every matching pass |
| `invoice(ref_norm)` | exact reference lookup (pass 1) |
| `voucher(amount)`, `bank_line(amount)` | "same amount" candidates (Tally ↔ bank) |
| `invoice(posting_date)`, `voucher(voucher_date)`, `bank_line(txn_date)` | month filters for the MIS figures and the per-month output |
| `link(left_id)`, `link(right_id)` | "is this record linked?" for exceptions, outstanding and unreconciled |

## What we would change for 50 clients × 10 lakh transactions a month

That is about 5 crore new rows a month, and much more over a year.

1. **Postgres instead of SQLite.** SQLite allows only one writer at a time and
   lives on one machine.
2. **A `client_id` on every table**, as the first column of every primary key
   and index. Postgres row-level security stops one client from ever seeing
   another's data.
3. **Partition the big tables** (vouchers, bank lines, links) by client and
   month. Most queries touch one client's open month, so they read one small
   partition. Closed months can be archived.
4. **Incremental loading.** Keep a `load_batch` table (file name, hash, row
   count, time) and load only new or changed rows. Use `INSERT ... ON
   CONFLICT` upserts, as today, and `COPY` for bulk speed.
5. **Match only open items.** Today every run starts from scratch. At scale,
   records that are already reconciled stay linked, and each run only
   matches records that are still open, inside the date window. Store the
   invoice's remaining balance instead of recalculating it.
6. **Do the candidate search in SQL.** Today the "same amount / same party /
   date window" search runs in Python dictionaries. At scale it becomes an
   indexed join on `(client_id, party_id, amount, date)`. Only the small
   leftovers (combinations, ties) go to Python.
7. **One worker per client.** Clients are independent, so a job queue (for
   example Celery or a Postgres-backed queue) runs them in parallel. One slow
   client then doesn't hold up the others.
8. **Version the rules.** Store the settings (date windows, ₹100 limit, TDS
   rates) per client with a version on each link. A finance user can then
   see which rule version made a link, and we can re-run a month after a
   rule change.
9. **Dashboards read pre-calculated tables** (`mis_month` per client), and
   later a BI tool (for example Metabase), never the raw transactions.
