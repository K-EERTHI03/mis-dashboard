"""
Finding records that were entered twice. This runs BEFORE matching, so the
second copy can't take the links that belong to the first.

Duplicate Tally voucher (reported on the later copy, which gets no links):
  same party, same direction, same amount and the same references, at most
  DUPLICATE_WINDOW_DAYS apart, AND the bank shows fewer such payments than
  there are vouchers. The bank check matters: paying the same amount to the
  same vendor twice in a week can be real, and then the bank shows it twice.

Duplicate SAP invoice (reported on the later one):
  same party, same gross amount, and references with the same prefix and
  number written differently (HEH-752 and HEH/752/26-27). The later invoice
  can still be linked, but only to a voucher that names it exactly: then the
  bill really was paid twice.
"""

from misdash import settings
from misdash.records import days_between
from misdash.references import ref_parts


def find_duplicate_vouchers(vouchers, bank_lines, direction_of):
    """Returns {later voucher_no: earlier voucher_no}."""
    groups = {}
    for voucher in vouchers.values():
        if voucher["category"] != "party":
            continue
        key = (voucher["party_id"], direction_of[voucher["voucher_no"]],
               round(voucher["amount"], 2), voucher["refs"])
        groups.setdefault(key, []).append(voucher)

    duplicates = {}
    for (party_id, direction, amount, _refs), group in groups.items():
        group.sort(key=lambda v: (v["voucher_date"], v["voucher_no"]))
        for earlier, later in zip(group, group[1:]):
            if days_between(earlier["voucher_date"], later["voucher_date"]) > settings.DUPLICATE_WINDOW_DAYS:
                continue
            # How many bank lines could be these payments?
            on_bank = [line for line in bank_lines.values()
                       if line["party_id"] == party_id and line["direction"] == direction
                       and abs(line["amount"] - amount) <= 0.005
                       and -settings.DATE_WINDOW_BEFORE_DAYS
                       <= days_between(earlier["voucher_date"], line["txn_date"])
                       <= days_between(earlier["voucher_date"], later["voucher_date"])
                       + settings.DATE_WINDOW_AFTER_DAYS]
            if len(on_bank) < 2:
                duplicates[later["voucher_no"]] = duplicates.get(earlier["voucher_no"],
                                                                 earlier["voucher_no"])
    return duplicates


def find_duplicate_invoices(invoices):
    """Returns {later document_no: earlier document_no}."""
    seen = {}
    duplicates = {}
    for invoice in sorted(invoices.values(), key=lambda i: (i["posting_date"], i["document_no"])):
        key = (invoice["party_id"], round(invoice["gross_amount"], 2), ref_parts(invoice["ref_norm"]))
        if key in seen:
            duplicates[invoice["document_no"]] = seen[key]
        else:
            seen[key] = invoice["document_no"]
    return duplicates
