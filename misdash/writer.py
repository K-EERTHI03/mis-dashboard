"""
Writes the output files from the database.

  <output>/mis_summary.json   every month, keyed "YYYY-MM"
  <output>/matches.csv        links of the LATEST month only (the scored month)
  <output>/exceptions.csv     exceptions of the LATEST month only
  <output>/YYYY-MM/           the same three files for each single month

Which records belong to a month (as in the data pack README):
  * a sap-tally link: its Tally voucher is dated in the month;
  * a tally-bank link: the voucher OR the bank line is dated in the month
    (so a link that crosses months appears in both months);
  * an exception: the record's own date is in the month.
"""

import csv
import json
import os

from misdash.mis import month_end, month_start, months_in_data

MATCH_COLUMNS = ["match_id", "left_source", "left_id", "right_source", "right_id",
                 "match_type", "confidence", "reason"]
EXCEPTION_COLUMNS = ["source", "record_id", "exception_type", "note"]


def links_for_month(connection, month):
    start, end = month_start(month), month_end(month)
    rows = connection.execute(
        """
        SELECT l.* FROM link l
        WHERE (l.left_source = 'sap' AND l.right_id IN
                  (SELECT voucher_no FROM voucher WHERE voucher_date BETWEEN :s AND :e))
           OR (l.left_source = 'tally' AND (
                  l.left_id IN (SELECT voucher_no FROM voucher WHERE voucher_date BETWEEN :s AND :e)
               OR l.right_id IN (SELECT txn_id FROM bank_line WHERE txn_date BETWEEN :s AND :e)))
        ORDER BY l.match_id, l.link_id
        """, {"s": start, "e": end}).fetchall()
    return [[row[column] for column in MATCH_COLUMNS] for row in rows]


def exceptions_for_month(connection, month):
    start, end = month_start(month), month_end(month)
    rows = connection.execute(
        """
        SELECT x.source, x.record_id, x.exception_type, x.note,
               COALESCE(i.posting_date, v.voucher_date, b.txn_date) AS record_date
        FROM exception_item x
        LEFT JOIN invoice   i ON x.source = 'sap'   AND i.document_no = x.record_id
        LEFT JOIN voucher   v ON x.source = 'tally' AND v.voucher_no  = x.record_id
        LEFT JOIN bank_line b ON x.source = 'bank'  AND b.txn_id      = x.record_id
        WHERE record_date BETWEEN ? AND ?
        ORDER BY x.source, x.record_id
        """, (start, end)).fetchall()
    return [[row[column] for column in EXCEPTION_COLUMNS] for row in rows]


def mis_for_month(connection, month):
    """Read one month's figures back from the database, in the answer key's
    order. The files and the dashboard both come from here, so they agree."""
    row = connection.execute("SELECT * FROM mis_month WHERE month = ?", (month,)).fetchone()
    vendors = connection.execute(
        "SELECT vendor, net_amount FROM mis_top_vendor WHERE month = ? ORDER BY rank",
        (month,)).fetchall()
    return {
        "revenue": row["revenue"],
        "expenses": row["expenses"],
        "net_cash_flow": row["net_cash_flow"],
        "closing_bank_balance": row["closing_bank_balance"],
        "receivables_outstanding": row["receivables_outstanding"],
        "payables_outstanding": row["payables_outstanding"],
        "top_5_vendors": [{"vendor": v["vendor"], "net_amount": v["net_amount"]} for v in vendors],
        "unreconciled_count": row["unreconciled_count"],
        "unreconciled_amount": row["unreconciled_amount"],
    }


def write_outputs(connection, output_folder):
    """Write all output files. Returns the list of months written."""
    months = months_in_data(connection)
    all_mis = {month: mis_for_month(connection, month) for month in months}

    for month in months:
        folder = os.path.join(output_folder, month)
        os.makedirs(folder, exist_ok=True)
        _write_csv(os.path.join(folder, "matches.csv"), MATCH_COLUMNS, links_for_month(connection, month))
        _write_csv(os.path.join(folder, "exceptions.csv"), EXCEPTION_COLUMNS,
                   exceptions_for_month(connection, month))
        _write_json(os.path.join(folder, "mis_summary.json"), {month: all_mis[month]})

    latest = months[-1] if months else None
    _write_csv(os.path.join(output_folder, "matches.csv"), MATCH_COLUMNS,
               links_for_month(connection, latest) if latest else [])
    _write_csv(os.path.join(output_folder, "exceptions.csv"), EXCEPTION_COLUMNS,
               exceptions_for_month(connection, latest) if latest else [])
    _write_json(os.path.join(output_folder, "mis_summary.json"), all_mis)
    return months


def _write_csv(path, header, rows):
    # newline="" lets the csv module choose the line endings itself (\r\n,
    # the same as the answer key) and quote values only when needed.
    with open(path, "w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
