"""
Shared helpers for the matching steps.

The matching works on plain Python dictionaries (one per invoice, voucher and
bank line) read from the database, and collects the links it makes in a list.
At the end, save_links() writes them all to the `link` table.
"""

from datetime import date

from misdash import settings


def days_between(first, second):
    """Days from date `first` to date `second` (both 'YYYY-MM-DD').
    Positive when `second` is later."""
    return (date.fromisoformat(second) - date.fromisoformat(first)).days


def load(connection, sql):
    """Run a query and return the rows as a list of plain dictionaries."""
    return [dict(row) for row in connection.execute(sql).fetchall()]


def effective_direction(voucher, party_kinds):
    """Which way the money really goes for a voucher.

    For a party voucher, money always goes OUT to a vendor and comes IN from
    a customer, whatever the voucher type says (a 'Receipt' booked for a
    payment to a vendor is a booking mistake). For other vouchers we keep the
    direction as booked (Debit = in, Credit = out)."""
    kind = party_kinds.get(voucher["party_id"])
    if kind == "vendor":
        return "out"
    if kind == "customer":
        return "in"
    return voucher["direction"]


def subsets_adding_up_to(items, target, value_of, max_size=None, tolerance=0.005):
    """Every group of 2 to max_size items whose values add up to `target`.

    Used for "one voucher pays several invoices" and "one bank line covers
    several vouchers". The groups are tried smallest first, and we stop
    early once a sum is already too big (items are sorted by value)."""
    max_size = max_size or settings.MAX_COMBINATION_SIZE
    items = sorted(items, key=value_of)
    found = []

    def extend(start, chosen, total):
        if len(chosen) >= 2 and abs(total - target) <= tolerance:
            found.append(list(chosen))
        if len(chosen) == max_size:
            return
        for index in range(start, len(items)):
            value = value_of(items[index])
            if total + value > target + tolerance:
                break          # sorted, so every later item is too big as well
            chosen.append(items[index])
            extend(index + 1, chosen, total + value)
            chosen.pop()

    extend(0, [], 0.0)
    return found


def digit_typo(a, b):
    """True when two amounts differ only by one changed digit or two
    neighbouring digits swapped (105686.66 vs 105668.66)."""
    x, y = "%.2f" % a, "%.2f" % b
    if len(x) != len(y) or x == y:
        return False
    differences = [i for i in range(len(x)) if x[i] != y[i]]
    if len(differences) == 1:
        return True
    if len(differences) == 2:
        i, j = differences
        return j == i + 1 and x[i] == y[j] and x[j] == y[i]
    return False


def amounts_close(a, b):
    """'Same transaction, different amount': within the Rs limit in settings,
    or a one-digit typo."""
    return abs(a - b) <= settings.AMOUNT_DIFF_LIMIT or digit_typo(a, b)


def make_link(left_source, left_id, right_source, right_id, match_type, confidence,
              reason, rule, covered_amount=None):
    return {"left_source": left_source, "left_id": left_id,
            "right_source": right_source, "right_id": right_id,
            "match_type": match_type, "confidence": confidence, "reason": reason,
            "rule": rule, "covered_amount": covered_amount}


def save_links(connection, links, vouchers):
    """Write the links. Every link has exactly one Tally voucher in it, so all
    links of one voucher (its invoices and its bank lines) share one
    match_id: M00001, M00002, ... in voucher date order."""
    order = sorted(vouchers.values(), key=lambda v: (v["voucher_date"], v["voucher_no"]))
    number_of = {v["voucher_no"]: i for i, v in enumerate(order, start=1)}
    with connection:
        connection.execute("DELETE FROM link")
        for link in links:
            voucher_no = link["right_id"] if link["left_source"] == "sap" else link["left_id"]
            connection.execute(
                "INSERT OR IGNORE INTO link (match_id, left_source, left_id, right_source, right_id,"
                " match_type, confidence, reason, rule, covered_amount)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                ("M%05d" % number_of[voucher_no], link["left_source"], link["left_id"],
                 link["right_source"], link["right_id"], link["match_type"], link["confidence"],
                 link["reason"], link["rule"], link["covered_amount"]))


def pick_one(groups):
    """The only group, or None if there are none or several (a tie)."""
    return groups[0] if len(groups) == 1 else None
