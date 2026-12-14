"""Tests for loading: loading the same files twice must not duplicate anything."""

import os

from misdash.database import open_database
from misdash.loader import build_clean_tables, load_raw_files

SAP = (
    "Posting Date,Document No,Document Type,Customer/Vendor ID,Customer/Vendor Name,"
    "Reference,Net Amount,GST Amount,Gross Amount,Due Date\n"
    "21.05.2026,9000045129,Sales,C10061,Kanchi Educational Society,INV-2113,"
    "1389607.00,250129.26,1639736.26,05.07.2026\n"
)
TALLY = (
    "Date,Voucher Type,Voucher No,Party Ledger,Narration,Debit,Credit\n"
    '4-Jul-26,Receipt,RCT-0417,Kanchi Edu Society,"against Inv 2113, TDS deducted","16,11,944.26",\n'
    '2026-07-05,Payment,PMT-0001,Someone,paid,,"1,000.00"\n'
)
BANK = (
    "Txn Date,Value Date,Description,Ref / Cheque No,Debit,Credit,Balance,Txn ID\n"
    "04/07/2026,04/07/2026,RTGS CR-KARB0626117-KANCHI EDUCATIONAL SOC INV-2113,"
    "KARBN1,,1611944.26,32428694.35,T26070400053\n"
)


def write_input_folder(folder):
    for name, text in (("sap_invoices.csv", SAP), ("tally_vouchers.csv", TALLY),
                       ("bank_statement.csv", BANK)):
        with open(os.path.join(folder, name), "w", encoding="utf-8") as handle:
            handle.write(text)


def count(connection, table):
    return connection.execute("SELECT COUNT(*) FROM " + table).fetchone()[0]


def test_loading_twice_does_not_duplicate(tmp_path):
    write_input_folder(str(tmp_path))
    connection = open_database(str(tmp_path / "test.sqlite"))
    for _ in range(2):
        load_raw_files(connection, str(tmp_path))
        assert build_clean_tables(connection) == []  # no warnings
    assert count(connection, "raw_sap") == 1
    assert count(connection, "invoice") == 1
    assert count(connection, "voucher") == 2
    assert count(connection, "bank_line") == 1


def test_values_are_cleaned(tmp_path):
    write_input_folder(str(tmp_path))
    connection = open_database(str(tmp_path / "test.sqlite"))
    load_raw_files(connection, str(tmp_path))
    build_clean_tables(connection)

    receipt = connection.execute("SELECT * FROM voucher WHERE voucher_no='RCT-0417'").fetchone()
    assert receipt["voucher_date"] == "2026-07-04"
    assert receipt["direction"] == "in"
    assert receipt["amount"] == 1611944.26

    payment = connection.execute("SELECT * FROM voucher WHERE voucher_no='PMT-0001'").fetchone()
    assert payment["voucher_date"] == "2026-07-05"
    assert payment["direction"] == "out"

    line = connection.execute("SELECT * FROM bank_line").fetchone()
    assert line["direction"] == "in" and line["amount"] == 1611944.26

    party = connection.execute("SELECT * FROM party").fetchone()
    assert (party["party_id"], party["kind"]) == ("C10061", "customer")
