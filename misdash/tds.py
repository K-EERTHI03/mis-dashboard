"""
Learning each party's TDS rate from the data. No rate is written down per
vendor: we look at the payments we are sure about and see which rate fits.

A "sure" payment: a Tally voucher whose narration names its invoice(s)
exactly, of the voucher's own party, and that is not a part payment.
For each allowed rate (settings.TDS_RATES) we work out the cash we would
expect (gross - TDS, summed over the named invoices). If exactly one rate
gives the voucher amount (within Rs 1), that is one vote for that rate.
The party's rate is the rate with the most votes.

Example: PMT-1791 names SBC/897/26-27 (net 1,90,814.34, gross 2,44,242.36)
and pays 2,44,051.36. Only 0.1% fits (TDS 191), so Sri Balaji Cements gets a
vote for 0.1%.

Parties without such a payment keep no rate (NULL); the matching steps then
try every allowed rate for them.
"""

from collections import Counter

from misdash import settings
from misdash.money import expected_cash


def learn_tds_rates(connection):
    """Store the learned rate in party.tds_rate. Returns {party_id: (rate, votes)}."""
    invoices = {row["ref_norm"]: row for row in connection.execute("SELECT * FROM invoice")}
    votes = {}

    for voucher in connection.execute(
            "SELECT * FROM voucher WHERE party_id IS NOT NULL AND refs <> '' AND part_payment = 0"):
        named = [invoices.get(ref) for ref in voucher["refs"].split(";")]
        if not named or any(inv is None or inv["party_id"] != voucher["party_id"] for inv in named):
            continue   # a reference we can't find, or one of another party: not sure enough
        fitting = [rate for rate in settings.TDS_RATES
                   if abs(sum(expected_cash(inv["gross_amount"], inv["net_amount"], rate)
                              for inv in named) - voucher["amount"]) <= settings.TDS_AMOUNT_TOLERANCE]
        if len(fitting) == 1:
            votes.setdefault(voucher["party_id"], Counter())[fitting[0]] += 1

    learned = {}
    with connection:
        connection.execute("UPDATE party SET tds_rate = NULL")
        for party_id, rate_votes in votes.items():
            ranked = rate_votes.most_common()
            if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
                continue   # two rates equally often: don't choose
            rate, count = ranked[0]
            connection.execute("UPDATE party SET tds_rate = ? WHERE party_id = ?", (rate, party_id))
            learned[party_id] = (rate, count)
    return learned
