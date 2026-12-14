"""Tests for the matching helpers and a small end-to-end run on made-up data."""

import csv
import os

from misdash.pipeline import run_pipeline
from misdash.records import amounts_close, digit_typo, subsets_adding_up_to


def test_digit_typo():
    assert digit_typo(105686.66, 105668.66)       # two neighbouring digits swapped
    assert digit_typo(105686.66, 105786.66)       # one digit changed
    assert not digit_typo(105686.66, 105686.66)   # the same
    assert not digit_typo(105686.66, 150686.69)   # too different


def test_amounts_close():
    assert amounts_close(292500.00, 292476.40)    # Rs 23.60 apart
    assert amounts_close(292500.00, 292300.00)    # one digit different: a typo
    assert not amounts_close(292500.00, 291000.00)  # Rs 1,500 and two digits apart


def test_subsets_adding_up_to():
    values = [10.0, 20.0, 30.0, 45.0]
    groups = subsets_adding_up_to(values, 50.0, lambda x: x)
    assert sorted(map(sorted, groups)) == [[20.0, 30.0]]
    assert subsets_adding_up_to(values, 1000.0, lambda x: x) == []


# ------------------------------------------------------------- end to end

SAP = [
    ["Posting Date", "Document No", "Document Type", "Customer/Vendor ID", "Customer/Vendor Name",
     "Reference", "Net Amount", "GST Amount", "Gross Amount", "Due Date"],
    # customer invoice: net 100000, gross 118000, cash at 2% TDS = 116000
    ["01.07.2026", "9001", "Sales", "C1", "Kanchi Educational Society", "INV-1001",
     "100000.00", "18000.00", "118000.00", "31.07.2026"],
    # vendor bill: net 50000, gross 59000, cash at 0.1% TDS = 58950
    ["01.07.2026", "5001", "Purchase", "V1", "Sri Balaji Cements Pvt Ltd", "SBC/101/26-27",
     "50000.00", "9000.00", "59000.00", "31.07.2026"],
]
TALLY = [
    ["Date", "Voucher Type", "Voucher No", "Party Ledger", "Narration", "Debit", "Credit"],
    # paid in two parts: the first names the invoice, the second only says "part payment"
    ["5-Jul-26", "Receipt", "RCT-1", "Kanchi Edu Society",
     "Recd from Kanchi Edu Society against Inv 1001 (part payment), TDS deducted", "60,000.00", ""],
    ["20-Jul-26", "Receipt", "RCT-2", "Kanchi Edu Society",
     "Recd from Kanchi Edu Society towards RA bill (part payment), TDS deducted", "56,000.00", ""],
    ["6-Jul-26", "Payment", "PMT-1", "Balaji Cements (Sri)",
     "Being payment to Balaji Cements (Sri) against bill no SBC/101/26-27", "", "58,950.00"],
    # the same payment entered again the next day
    ["7-Jul-26", "Payment", "PMT-2", "Balaji Cements (Sri)",
     "Being payment to Balaji Cements (Sri) against bill no SBC/101/26-27", "", "58,950.00"],
]
BANK = [
    ["Txn Date", "Value Date", "Description", "Ref / Cheque No", "Debit", "Credit", "Balance", "Txn ID"],
    ["05/07/2026", "05/07/2026", "NEFT CR-KARB0626117-KANCHI EDUCATIONAL SOC INV-1001", "R1",
     "", "60000.00", "1060000.00", "T1"],
    ["07/07/2026", "07/07/2026", "NEFT DR-HDFC0966203-BALAJI CEMENTS", "R2",
     "58950.00", "", "1001050.00", "T2"],
    ["21/07/2026", "21/07/2026", "NEFT CR-KARB0626117-KANCHI EDUCATIONAL SOC", "R3",
     "", "56000.00", "1057050.00", "T3"],
    ["31/07/2026", "31/07/2026", "SMS ALERT CHGS JUL26", "",
     "17.70", "", "1057032.30", "T4"],
]


def write(folder, name, rows):
    with open(os.path.join(folder, name), "w", encoding="utf-8", newline="") as handle:
        csv.writer(handle).writerows(rows)


def read(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_end_to_end(tmp_path):
    data, out = str(tmp_path / "in"), str(tmp_path / "out")
    os.makedirs(data)
    write(data, "sap_invoices.csv", SAP)
    write(data, "tally_vouchers.csv", TALLY)
    write(data, "bank_statement.csv", BANK)
    run_pipeline(data, out)

    pairs = {(r["left_id"], r["right_id"], r["match_type"]) for r in read(os.path.join(out, "matches.csv"))}
    assert ("9001", "RCT-1", "exact") in pairs      # first part: named in the narration
    assert ("9001", "RCT-2", "fuzzy") in pairs      # last part: amount = what was left
    assert ("5001", "PMT-1", "exact") in pairs
    assert ("RCT-1", "T1", "exact") in pairs
    assert ("PMT-1", "T2", "exact") in pairs
    assert ("RCT-2", "T3", "exact") in pairs
    assert not any("PMT-2" in (left, right) for left, right, _ in pairs)   # the duplicate gets no link

    exceptions = {(r["record_id"], r["exception_type"]) for r in read(os.path.join(out, "exceptions.csv"))}
    assert exceptions == {("PMT-2", "duplicate"), ("T4", "unmatched")}

    with open(os.path.join(out, "mis_summary.json"), encoding="utf-8") as handle:
        import json
        july = json.load(handle)["2026-07"]
    assert july["revenue"] == 100000.0
    assert july["receivables_outstanding"] == 0.0     # fully received in two parts
    assert july["payables_outstanding"] == 0.0
    assert july["unreconciled_count"] == 1 and july["unreconciled_amount"] == 17.7

    # running it again gives the same files
    before = open(os.path.join(out, "matches.csv")).read()
    run_pipeline(data, out)
    assert open(os.path.join(out, "matches.csv")).read() == before
