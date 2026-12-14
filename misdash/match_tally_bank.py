"""
Linking Tally vouchers to the bank lines where the money actually moved.

Duplicate vouchers don't take part. Directions must agree (money in with
money in), using the voucher's real direction (records.effective_direction).

"Same who": both have the same SAP party, or both are the same kind of
payment with no party (salary with salary, GST with GST, interest with
interest...).

"Date window": the bank line is at most 3 days before or 8 days after the
voucher. When the voucher and the bank line carry the same cheque number,
up to 15 days either way. Different cheque numbers never match.

The passes, surest first; each only looks at what is still unlinked:

  1. Same amount + same who + date window            exact 1.0
     (an interest journal and its credit: "Journal books this interest credit")
     Pairs are taken closest-date first, so the nearest bank line wins.
  1b. Safety net: if we couldn't recognise the party of one side (a new
     name), same amount + direction + date window is enough, but only when
     the two are each other's only possible partner.   fuzzy 0.8
  2. Monthly bank-charges journal -> that month's charge lines   fuzzy 0.8
     The charge lines of the journal's month that add up to the journal.
     If all of them add up to more, we leave out the fewest lines whose
     amounts make up the difference (those stay unmatched).
  3. Several vouchers -> one bank line                fuzzy 0.8
     2-4 unlinked vouchers of the same who, inside the date window, that add
     up exactly to one bank line.
  4. Same who + date window, amounts differ           fuzzy 0.8
     Within Rs 100 (settings) or a one-digit typo. The voucher gets an
     amount_mismatch exception (see exceptions.py).
  5. Several vouchers -> one bank line, small difference   fuzzy 0.8
     Like pass 3, but the total may differ from the bank line by up to
     Rs 100 (one credit for two receipts, less the customer's bank charge).
     Each voucher in the group gets an amount_mismatch exception.
"""

from misdash import settings
from misdash.records import amounts_close, days_between, make_link, subsets_adding_up_to

SAME_REASON = "Same amount, party and date window"
INTEREST_REASON = "Journal books this interest credit"
CHARGES_REASON = "Monthly journal books this bank charge"
SEVERAL_REASON = "One bank line for several vouchers"
DIFFER_REASON = "Same transaction, amounts differ (see exceptions)"
UNKNOWN_REASON = "Same amount and date window; party name not recognised, only candidate"


def _who(record):
    return ("party", record["party_id"]) if record["party_id"] else ("kind", record["category"])


def _in_window(voucher, line):
    days = days_between(voucher["voucher_date"], line["txn_date"])
    if voucher["cheque_no"] and line["cheque_no"]:
        return voucher["cheque_no"] == line["cheque_no"] and abs(days) <= settings.CHEQUE_WINDOW_DAYS
    return -settings.DATE_WINDOW_BEFORE_DAYS <= days <= settings.DATE_WINDOW_AFTER_DAYS


def _could_be_same(voucher, line, direction_of):
    return (direction_of[voucher["voucher_no"]] == line["direction"]
            and _who(voucher) == _who(line)
            and voucher["category"] not in ("bank_charges", "unknown")
            and _in_window(voucher, line))


def match_tally_to_bank(vouchers, bank_lines, direction_of, duplicate_vouchers):
    """Returns (links, amount_mismatches) where amount_mismatches is a list of
    ([vouchers], bank line) linked in passes 4 and 5."""
    open_vouchers = {no: v for no, v in vouchers.items() if no not in duplicate_vouchers}
    open_lines = dict(bank_lines)
    links, mismatches = [], []

    def take(voucher, line, match_type, confidence, reason, rule):
        links.append(make_link("tally", voucher["voucher_no"], "bank", line["txn_id"],
                               match_type, confidence, reason, rule))

    # Bank lines grouped by amount, so "lines with this exact amount" is a
    # quick lookup instead of a look at every line.
    lines_by_amount = {}
    for line in open_lines.values():
        lines_by_amount.setdefault(round(line["amount"], 2), []).append(line)

    # ---- pass 1: same amount, same who, date window (closest dates first)
    pairs = []
    for voucher in open_vouchers.values():
        for line in lines_by_amount.get(round(voucher["amount"], 2), []):
            if _could_be_same(voucher, line, direction_of):
                distance = abs(days_between(voucher["voucher_date"], line["txn_date"]))
                pairs.append((distance, voucher["voucher_date"], voucher["voucher_no"], line["txn_id"]))
    for _distance, _date, voucher_no, txn_id in sorted(pairs):
        if voucher_no in open_vouchers and txn_id in open_lines:
            voucher = open_vouchers.pop(voucher_no)
            line = open_lines.pop(txn_id)
            reason = INTEREST_REASON if voucher["category"] == "interest" else SAME_REASON
            take(voucher, line, "exact", 1.0, reason, "1 same amount")

    # ---- pass 1b: safety net for names we couldn't recognise
    # One side's party is unknown: link only if they are each other's ONLY
    # possible partner (same direction, same amount, date window).
    def unknown(record):
        return record["category"] == "unknown"
    options = {}
    for voucher in open_vouchers.values():
        if voucher["category"] == "bank_charges":
            continue
        for line in lines_by_amount.get(round(voucher["amount"], 2), []):
            if (line["txn_id"] in open_lines and (unknown(voucher) or unknown(line))
                    and direction_of[voucher["voucher_no"]] == line["direction"]
                    and _in_window(voucher, line)):
                options.setdefault(voucher["voucher_no"], []).append(line["txn_id"])
                options.setdefault(line["txn_id"], []).append(voucher["voucher_no"])
    for voucher_no in sorted(no for no in options if no in open_vouchers):
        lines = options[voucher_no]
        if len(lines) == 1 and options[lines[0]] == [voucher_no]:
            take(open_vouchers.pop(voucher_no), open_lines.pop(lines[0]), "fuzzy", 0.8,
                 UNKNOWN_REASON, "1b unknown name, only candidate")

    # ---- pass 2: monthly bank-charges journals
    for voucher in sorted(open_vouchers.values(), key=lambda v: v["voucher_date"]):
        if voucher["category"] != "bank_charges":
            continue
        month = voucher["voucher_date"][:7]
        charges = [line for line in open_lines.values()
                   if line["category"] == "bank_charges" and line["txn_date"][:7] == month
                   and line["direction"] == direction_of[voucher["voucher_no"]]]
        chosen = _lines_making_up(charges, voucher["amount"])
        if chosen:
            open_vouchers.pop(voucher["voucher_no"])
            for line in chosen:
                open_lines.pop(line["txn_id"])
                take(voucher, line, "fuzzy", 0.8, CHARGES_REASON, "2 charges journal")

    # ---- pass 3: several vouchers paid by one bank line
    for line in sorted(open_lines.values(), key=lambda l: l["row_order"]):
        candidates = [v for v in open_vouchers.values() if _could_be_same(v, line, direction_of)]
        if len(candidates) < 2:
            continue
        groups = subsets_adding_up_to(candidates, line["amount"], lambda v: v["amount"])
        if len(groups) == 1:
            open_lines.pop(line["txn_id"])
            for voucher in groups[0]:
                open_vouchers.pop(voucher["voucher_no"])
                take(voucher, line, "fuzzy", 0.8, SEVERAL_REASON, "3 several vouchers")

    # ---- pass 4: same transaction, amounts differ (closest amounts first)
    pairs = []
    for voucher in open_vouchers.values():
        for line in open_lines.values():
            if _could_be_same(voucher, line, direction_of) and amounts_close(voucher["amount"], line["amount"]):
                pairs.append((abs(voucher["amount"] - line["amount"]),
                              abs(days_between(voucher["voucher_date"], line["txn_date"])),
                              voucher["voucher_no"], line["txn_id"]))
    for _diff, _days, voucher_no, txn_id in sorted(pairs):
        if voucher_no in open_vouchers and txn_id in open_lines:
            voucher = open_vouchers.pop(voucher_no)
            line = open_lines.pop(txn_id)
            take(voucher, line, "fuzzy", 0.8, DIFFER_REASON, "4 amounts differ")
            mismatches.append(([voucher], line))

    # ---- pass 5: several vouchers -> one bank line, small difference
    # (one credit for two receipts, less the customer's bank charge)
    for line in sorted(open_lines.values(), key=lambda l: l["row_order"]):
        candidates = [v for v in open_vouchers.values() if _could_be_same(v, line, direction_of)]
        if len(candidates) < 2:
            continue
        groups = subsets_adding_up_to(candidates, line["amount"], lambda v: v["amount"],
                                      tolerance=settings.AMOUNT_DIFF_LIMIT)
        if len(groups) == 1:
            open_lines.pop(line["txn_id"])
            for voucher in groups[0]:
                open_vouchers.pop(voucher["voucher_no"])
                take(voucher, line, "fuzzy", 0.8, SEVERAL_REASON, "5 several vouchers, amounts differ")
            mismatches.append((groups[0], line))

    return links, mismatches


def _lines_making_up(lines, amount):
    """The charge lines a monthly journal books: all of them if they add up
    to the journal; otherwise all but the fewest lines that make up the
    difference. None if nothing fits."""
    total = round(sum(line["amount"] for line in lines), 2)
    if abs(total - amount) <= 0.005:
        return lines
    extra = round(total - amount, 2)
    if extra <= 0:
        return None
    for size in range(1, 4):
        left_out = _first_group_of_size(lines, extra, size)
        if left_out is not None:
            ids = {line["txn_id"] for line in left_out}
            return [line for line in lines if line["txn_id"] not in ids]
    return None


def _first_group_of_size(lines, target, size):
    """A group of exactly `size` lines adding up to `target` (the biggest
    lines first, which leaves out the odd one rather than many small ones)."""
    ordered = sorted(lines, key=lambda l: (-l["amount"], l["row_order"]))

    def search(start, chosen, total):
        if len(chosen) == size:
            return list(chosen) if abs(total - target) <= 0.005 else None
        for index in range(start, len(ordered)):
            chosen.append(ordered[index])
            result = search(index + 1, chosen, total + ordered[index]["amount"])
            chosen.pop()
            if result:
                return result
        return None

    return search(0, [], 0.0)
