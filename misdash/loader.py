"""
Step 1 of the pipeline: load the three CSV files into the database.

  load_raw_files()     copies each file, as text, into raw_sap / raw_tally / raw_bank
  build_clean_tables() turns the raw rows into party / invoice / voucher / bank_line
                       with real dates and numbers

Both are safe to run again and again:
  * raw tables use "INSERT OR REPLACE": a record whose ID is already there
    is replaced, not added a second time;
  * clean tables are emptied and rebuilt from the raw tables every run.
"""

import csv
import os

from misdash import settings
from misdash.parsing import debit_credit_to_direction, parse_amount, parse_date
from misdash.references import normalize_ref

# For each input file: the raw table it goes into, and which CSV column goes
# into which table column. The first pair is the record's ID.
RAW_FILES = [
    (settings.SAP_FILE, "raw_sap", [
        ("Document No", "document_no"),
        ("Posting Date", "posting_date"),
        ("Document Type", "document_type"),
        ("Customer/Vendor ID", "party_id"),
        ("Customer/Vendor Name", "party_name"),
        ("Reference", "reference"),
        ("Net Amount", "net_amount"),
        ("GST Amount", "gst_amount"),
        ("Gross Amount", "gross_amount"),
        ("Due Date", "due_date"),
    ]),
    (settings.TALLY_FILE, "raw_tally", [
        ("Voucher No", "voucher_no"),
        ("Date", "date"),
        ("Voucher Type", "voucher_type"),
        ("Party Ledger", "party_ledger"),
        ("Narration", "narration"),
        ("Debit", "debit"),
        ("Credit", "credit"),
    ]),
    (settings.BANK_FILE, "raw_bank", [
        ("Txn ID", "txn_id"),
        ("Txn Date", "txn_date"),
        ("Value Date", "value_date"),
        ("Description", "description"),
        ("Ref / Cheque No", "ref_no"),
        ("Debit", "debit"),
        ("Credit", "credit"),
        ("Balance", "balance"),
    ]),
]


# --------------------------------------------------------------- raw layer

def load_raw_files(connection, input_folder):
    """Copy every row of the three CSV files into the raw tables.
    Returns {table name: number of rows read}."""
    counts = {}
    with connection:  # one transaction: all of it is saved, or none of it
        for file_name, table, column_map in RAW_FILES:
            path = os.path.join(input_folder, file_name)
            counts[table] = _load_one_file(connection, path, table, column_map)
    return counts


def _load_one_file(connection, path, table, column_map):
    # "utf-8-sig" also copes with the invisible marker Excel puts at the start of CSVs
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        headers = [h.strip() for h in (reader.fieldnames or [])]
        missing = [csv_name for csv_name, _ in column_map if csv_name not in headers]
        if missing:
            raise SystemExit(os.path.basename(path) + " is missing column(s): " + ", ".join(missing))

        columns = [column for _, column in column_map] + ["source_row"]
        sql = ("INSERT OR REPLACE INTO " + table + " (" + ", ".join(columns) + ") "
               "VALUES (" + ", ".join("?" for _ in columns) + ")")

        count = 0
        for row_number, row in enumerate(reader, start=1):
            row = {(key or "").strip(): (value or "").strip() for key, value in row.items()}
            if not row.get(column_map[0][0]):
                continue  # skip blank lines and rows without an ID
            values = [row.get(csv_name, "") for csv_name, _ in column_map] + [row_number]
            connection.execute(sql, values)
            count += 1
    return count


# ----------------------------------------------------------- cleaned layer

def build_clean_tables(connection):
    """Rebuild party, invoice, voucher and bank_line from the raw tables.

    A row we cannot read (a bad date or amount) is skipped and described in
    the returned list of warnings, so one bad row never stops the whole run.
    """
    warnings = []
    with connection:
        # Children first, then the parent table they point to.
        for table in ("invoice", "voucher", "bank_line", "party_alias", "party"):
            connection.execute("DELETE FROM " + table)
        _build_parties_and_invoices(connection, warnings)
        _build_vouchers(connection, warnings)
        _build_bank_lines(connection, warnings)
    return warnings


def _build_parties_and_invoices(connection, warnings):
    rows = connection.execute("SELECT * FROM raw_sap ORDER BY source_row").fetchall()

    # Parties: one per SAP ID. Sales invoices mean a customer, purchases a vendor.
    for row in rows:
        kind = "customer" if row["document_type"].lower() == "sales" else "vendor"
        connection.execute(
            "INSERT OR IGNORE INTO party (party_id, name, kind) VALUES (?, ?, ?)",
            (row["party_id"], row["party_name"], kind))

    for row in rows:
        try:
            doc_type = row["document_type"].lower()
            if doc_type not in ("sales", "purchase"):
                raise ValueError("unknown Document Type " + repr(row["document_type"]))
            net = parse_amount(row["net_amount"])
            gst = parse_amount(row["gst_amount"]) or 0.0
            gross = parse_amount(row["gross_amount"])
            if abs(net + gst - gross) > 0.01:
                warnings.append("SAP " + row["document_no"] + ": net + GST does not equal gross")
            connection.execute(
                "INSERT INTO invoice (document_no, doc_type, party_id, reference, ref_norm,"
                " posting_date, due_date, net_amount, gst_amount, gross_amount)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row["document_no"], doc_type, row["party_id"], row["reference"],
                 normalize_ref(row["reference"]), parse_date(row["posting_date"]),
                 parse_date(row["due_date"]), net, gst, gross))
        except (ValueError, TypeError) as problem:
            warnings.append("SAP " + row["document_no"] + " skipped: " + str(problem))


def _build_vouchers(connection, warnings):
    for row in connection.execute("SELECT * FROM raw_tally ORDER BY source_row").fetchall():
        try:
            # In Tally's bank book, Debit = money in and Credit = money out.
            direction, amount = debit_credit_to_direction(
                parse_amount(row["debit"]), parse_amount(row["credit"]))
            connection.execute(
                "INSERT INTO voucher (voucher_no, voucher_date, voucher_type, ledger, narration,"
                " direction, amount) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (row["voucher_no"], parse_date(row["date"]), row["voucher_type"],
                 row["party_ledger"], row["narration"], direction, amount))
        except (ValueError, TypeError) as problem:
            warnings.append("Tally " + row["voucher_no"] + " skipped: " + str(problem))


def _build_bank_lines(connection, warnings):
    for row in connection.execute("SELECT * FROM raw_bank ORDER BY source_row").fetchall():
        try:
            # On the bank statement, Credit = money in and Debit = money out.
            direction, amount = debit_credit_to_direction(
                parse_amount(row["credit"]), parse_amount(row["debit"]))
            connection.execute(
                "INSERT INTO bank_line (txn_id, txn_date, value_date, description, ref_no,"
                " direction, amount, balance, row_order) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (row["txn_id"], parse_date(row["txn_date"]), parse_date(row["value_date"]),
                 row["description"], row["ref_no"], direction, amount,
                 parse_amount(row["balance"]), row["source_row"]))
        except (ValueError, TypeError) as problem:
            warnings.append("Bank " + row["txn_id"] + " skipped: " + str(problem))
