"""
The monthly MIS figures. Each figure follows the brief's definition; the
comments say exactly which records count.

A month is written "2026-07". Dates in the database are "YYYY-MM-DD" text,
so "dated in July" is simply: date BETWEEN '2026-07-01' AND '2026-07-31'.
"""

import calendar

from misdash.money import fully_covered


# ------------------------------------------------------------- month helpers

def month_start(month):
    return month + "-01"


def month_end(month):
    """'2026-07' -> '2026-07-31' (knows the length of every month)."""
    year, number = int(month[:4]), int(month[5:7])
    last_day = calendar.monthrange(year, number)[1]
    return "%s-%02d" % (month, last_day)


def months_in_data(connection):
    """Every month that has a bank line or a Tally voucher, oldest first.
    (SAP also holds older open invoices from before the period; those months
    are not reported on their own.)"""
    rows = connection.execute(
        "SELECT substr(txn_date, 1, 7) FROM bank_line "
        "UNION SELECT substr(voucher_date, 1, 7) FROM voucher ORDER BY 1").fetchall()
    return [row[0] for row in rows]


# ------------------------------------------------------------------ figures

def compute_month(connection, month):
    """All MIS figures for one month, as a dict in the answer key's order."""
    start, end = month_start(month), month_end(month)
    return {
        "revenue": _invoice_net_total(connection, "sales", start, end),
        "expenses": _invoice_net_total(connection, "purchase", start, end),
        "net_cash_flow": _net_cash_flow(connection, start, end),
        "closing_bank_balance": _closing_balance(connection, start, end),
        "receivables_outstanding": _outstanding(connection, "sales", end),
        "payables_outstanding": _outstanding(connection, "purchase", end),
        "top_5_vendors": _top_vendors(connection, start, end),
        **_unreconciled(connection, start, end),
    }


def _invoice_net_total(connection, doc_type, start, end):
    """revenue / expenses: net amount (before GST) of SAP sales / purchase
    invoices posted in the month."""
    total = connection.execute(
        "SELECT SUM(net_amount) FROM invoice "
        "WHERE doc_type = ? AND posting_date BETWEEN ? AND ?", (doc_type, start, end)).fetchone()[0]
    return round(total or 0.0, 2)


def _net_cash_flow(connection, start, end):
    """Bank credits (money in) minus bank debits (money out) in the month."""
    total = connection.execute(
        "SELECT SUM(CASE direction WHEN 'in' THEN amount ELSE -amount END) "
        "FROM bank_line WHERE txn_date BETWEEN ? AND ?", (start, end)).fetchone()[0]
    return round(total or 0.0, 2)


def _closing_balance(connection, start, end):
    """Balance on the last bank line of the month, in statement order."""
    row = connection.execute(
        "SELECT balance FROM bank_line WHERE txn_date BETWEEN ? AND ? "
        "ORDER BY row_order DESC LIMIT 1", (start, end)).fetchone()
    return round(row[0], 2) if row and row[0] is not None else None


def _outstanding(connection, doc_type, end):
    """receivables / payables outstanding: gross amount of invoices posted
    by month end that are not yet fully received / paid.

    "Fully" means the cash from Tally vouchers dated on or before month end,
    linked to the invoice, covers gross minus TDS. Links marked 'review' are
    not trusted, so they don't count.
    """
    rows = connection.execute(
        """
        SELECT i.net_amount, i.gross_amount, p.tds_rate,
               COALESCE((SELECT SUM(l.covered_amount)
                         FROM link l JOIN voucher v ON v.voucher_no = l.right_id
                         WHERE l.left_source = 'sap' AND l.left_id = i.document_no
                           AND l.match_type <> 'review'
                           AND v.voucher_date <= ?), 0) AS covered
        FROM invoice i JOIN party p ON p.party_id = i.party_id
        WHERE i.doc_type = ? AND i.posting_date <= ?
        """, (end, doc_type, end)).fetchall()
    total = sum(row["gross_amount"] for row in rows
                if not fully_covered(row["covered"], row["gross_amount"],
                                     row["net_amount"], row["tds_rate"]))
    return round(total, 2)


def _top_vendors(connection, start, end):
    """Top 5 vendors by net purchase amount posted in the month. Grouped by
    the SAP vendor ID, shown with the SAP name. A tie is broken by name so
    the order never changes between runs."""
    rows = connection.execute(
        """
        SELECT p.party_id, p.name, ROUND(SUM(i.net_amount), 2) AS total
        FROM invoice i JOIN party p ON p.party_id = i.party_id
        WHERE i.doc_type = 'purchase' AND i.posting_date BETWEEN ? AND ?
        GROUP BY p.party_id
        ORDER BY total DESC, p.name
        LIMIT 5
        """, (start, end)).fetchall()
    return [{"vendor": row["name"], "net_amount": row["total"], "party_id": row["party_id"]}
            for row in rows]


def _unreconciled(connection, start, end):
    """A running total, like receivables: every bank line dated ON OR BEFORE
    month end (earlier months included) that, at month end, has no link to a
    Tally voucher dated on or before month end. Old unlinked lines are carried
    forward until they are cleared. 'review' links don't count.
    Amount = sum of the absolute amounts (our amounts are already positive).
    (`start` is not used: this figure is not limited to the month.)"""
    row = connection.execute(
        """
        SELECT COUNT(*), SUM(b.amount) FROM bank_line b
        WHERE b.txn_date <= ?
          AND NOT EXISTS (
              SELECT 1 FROM link l JOIN voucher v ON v.voucher_no = l.left_id
              WHERE l.left_source = 'tally' AND l.right_source = 'bank'
                AND l.right_id = b.txn_id AND l.match_type <> 'review'
                AND v.voucher_date <= ?)
        """, (end, end)).fetchone()
    return {"unreconciled_count": row[0], "unreconciled_amount": round(row[1] or 0.0, 2)}


# ------------------------------------------------------------------ saving

def save_all_months(connection):
    """Calculate every month and store the figures in mis_month / mis_top_vendor."""
    with connection:
        connection.execute("DELETE FROM mis_top_vendor")
        connection.execute("DELETE FROM mis_month")
        for month in months_in_data(connection):
            figures = compute_month(connection, month)
            connection.execute(
                "INSERT INTO mis_month (month, revenue, expenses, net_cash_flow,"
                " closing_bank_balance, receivables_outstanding, payables_outstanding,"
                " unreconciled_count, unreconciled_amount) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (month, figures["revenue"], figures["expenses"], figures["net_cash_flow"],
                 figures["closing_bank_balance"], figures["receivables_outstanding"],
                 figures["payables_outstanding"], figures["unreconciled_count"],
                 figures["unreconciled_amount"]))
            for rank, vendor in enumerate(figures["top_5_vendors"], start=1):
                connection.execute(
                    "INSERT INTO mis_top_vendor (month, rank, party_id, vendor, net_amount)"
                    " VALUES (?, ?, ?, ?, ?)",
                    (month, rank, vendor["party_id"], vendor["vendor"], vendor["net_amount"]))
