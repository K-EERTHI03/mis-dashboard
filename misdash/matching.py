"""
Runs the whole reconciliation, in this order:

  1. read invoices, vouchers and bank lines from the database
  2. work out each voucher's real direction (money in or out)
  3. find duplicates (duplicates.py), so they can't take links
  4. SAP invoice  -> Tally voucher   (match_sap_tally.py)
  5. Tally voucher -> bank line      (match_tally_bank.py)
  6. save the links, then decide and save the exceptions (exceptions.py)
"""

from misdash.duplicates import find_duplicate_invoices, find_duplicate_vouchers
from misdash.exceptions import build_exceptions, save_exceptions
from misdash.match_sap_tally import match_sap_to_tally
from misdash.match_tally_bank import match_tally_to_bank
from misdash.records import effective_direction, load, save_links


def learn_rates_from_matches(connection, rates, rates_used):
    """A party with no learned TDS rate (no payment named its invoice
    exactly) takes the rate its matched payments actually used, if they all
    agree. The MIS figures need it to know when an invoice is fully paid."""
    with connection:
        for party_id, used in rates_used.items():
            if rates.get(party_id) is None and len(set(used)) == 1:
                rates[party_id] = used[0]
                connection.execute("UPDATE party SET tds_rate = ? WHERE party_id = ?",
                                   (used[0], party_id))


def run_matching(connection):
    invoices = {row["document_no"]: row for row in load(connection, "SELECT * FROM invoice")}
    vouchers = {row["voucher_no"]: row for row in load(connection, "SELECT * FROM voucher")}
    bank_lines = {row["txn_id"]: row for row in load(connection, "SELECT * FROM bank_line")}
    parties = load(connection, "SELECT * FROM party")
    party_kinds = {p["party_id"]: p["kind"] for p in parties}
    party_names = {p["party_id"]: p["name"] for p in parties}
    rates = {p["party_id"]: p["tds_rate"] for p in parties}

    direction_of = {no: effective_direction(v, party_kinds) for no, v in vouchers.items()}
    duplicate_vouchers = find_duplicate_vouchers(vouchers, bank_lines, direction_of)
    duplicate_invoices = find_duplicate_invoices(invoices)

    sap_links, book = match_sap_to_tally(vouchers, invoices, rates,
                                         duplicate_vouchers, duplicate_invoices)
    learn_rates_from_matches(connection, rates, book.rates_used)
    bank_links, mismatches = match_tally_to_bank(vouchers, bank_lines, direction_of,
                                                 duplicate_vouchers)
    links = sap_links + bank_links
    save_links(connection, links, vouchers)

    found = build_exceptions(invoices, vouchers, bank_lines, links, duplicate_vouchers,
                             duplicate_invoices, mismatches, direction_of, party_names)
    save_exceptions(connection, found)

    def count(items, key):
        result = {}
        for item in items:
            result[key(item)] = result.get(key(item), 0) + 1
        return result

    return {
        "links": count(links, lambda l: l["left_source"] + "-" + l["right_source"] + " " + l["match_type"]),
        "exceptions": count(found.values(), lambda x: x[0]),
    }
