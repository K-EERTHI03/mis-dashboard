"""
Deciding the exceptions: at most one per record, of the most specific type.

Priority (the first that applies wins):
  duplicate        a record entered twice (found in duplicates.py)
  amount_mismatch  a voucher whose bank line has a different amount
  needs_review     something a person must decide: a voucher booked with the
                   wrong type (a 'Receipt' that is really a payment), or a
                   voucher that only has 'review' links (a real tie)
  unmatched        a bank line with no Tally voucher, or a voucher with no
                   bank line

NOT exceptions:
  * an SAP invoice that simply hasn't been paid yet;
  * a party voucher with no SAP invoice, if its bank line is linked (the
    money movement is accounted for).

Every note says what happened and what to do, for a finance person.
"""

from misdash import settings

PRIORITY = ["duplicate", "amount_mismatch", "needs_review", "unmatched"]


def build_exceptions(invoices, vouchers, bank_lines, links, duplicate_vouchers,
                     duplicate_invoices, mismatches, direction_of, party_names):
    found = {}   # (source, record_id) -> (type, note)

    def flag(source, record_id, exception_type, note):
        key = (source, record_id)
        if key not in found or PRIORITY.index(exception_type) < PRIORITY.index(found[key][0]):
            found[key] = (exception_type, note)

    linked_vouchers = {l["left_id"] for l in links if l["left_source"] == "tally" and l["match_type"] != "review"}
    linked_lines = {l["right_id"] for l in links if l["right_source"] == "bank" and l["match_type"] != "review"}
    sap_links = {}
    for l in links:
        if l["left_source"] == "sap":
            sap_links.setdefault(l["right_id"], []).append(l)
    paid_invoices = {l["left_id"]: l["right_id"] for l in links
                     if l["left_source"] == "sap" and l["match_type"] != "review"}

    # duplicates
    for later, earlier in duplicate_vouchers.items():
        flag("tally", later, "duplicate", "Same payment entered twice (see %s)" % earlier)
    for later, earlier in duplicate_invoices.items():
        note = "Same bill entered twice in SAP (see %s, %s)" % (earlier, invoices[earlier]["reference"])
        if later in paid_invoices:
            note += "; Tally voucher %s pays this copy, so the bill was paid twice" % paid_invoices[later]
        flag("sap", later, "duplicate", note)

    # amount differences between a voucher and its bank line
    for group, line in mismatches:
        total = round(sum(v["amount"] for v in group), 2)
        difference = round(total - line["amount"], 2)
        what = "the voucher" if len(group) == 1 else (
            "vouchers " + " + ".join(v["voucher_no"] for v in group))
        if line["direction"] == "in" and 0 < difference <= settings.AMOUNT_DIFF_LIMIT:
            note = ("Bank credit is Rs %.2f less than %s: customer's bank deducted charges"
                    % (difference, what))
        else:
            verb = "received" if line["direction"] == "in" else "paid"
            says = "Voucher says" if len(group) == 1 else what[0].upper() + what[1:] + " total"
            note = "%s %.2f, bank %s %.2f" % (says, total, verb, line["amount"])
        for voucher in group:
            flag("tally", voucher["voucher_no"], "amount_mismatch", note)

    # things a person must decide
    for voucher in vouchers.values():
        number = voucher["voucher_no"]
        if direction_of[number] != voucher["direction"]:
            flag("tally", number, "needs_review",
                 "Booked as a %s but the money went %s (%s); correct the voucher type in Tally"
                 % (voucher["voucher_type"], direction_of[number], voucher["narration"]))
        own = sap_links.get(number, [])
        if own and all(l["match_type"] == "review" for l in own):
            flag("tally", number, "needs_review",
                 "Several open invoices fit this amount (%s); choose the right one"
                 % ", ".join(sorted(l["left_id"] for l in own)))

    # nothing found
    for line in bank_lines.values():
        if line["txn_id"] not in linked_lines:
            flag("bank", line["txn_id"], "unmatched", _bank_note(line, party_names))
    for voucher in vouchers.values():
        number = voucher["voucher_no"]
        if number not in linked_vouchers and number not in duplicate_vouchers:
            if voucher["cheque_no"]:
                note = ("Cheque %s not yet cleared by the bank; check the next statement"
                        % voucher["cheque_no"])
            else:
                note = "No matching bank line found; check the bank statement"
            flag("tally", number, "unmatched", note)
    return found


def _bank_note(line, party_names):
    if line["category"] == "bank_charges":
        return "Bank charge not booked in Tally"
    if line["category"] == "interest":
        return "Interest credit not booked in Tally"
    if line["party_id"]:
        what = "Receipt from" if line["direction"] == "in" else "Payment to"
        return "%s %s not recorded in Tally" % (what, party_names[line["party_id"]])
    return "No Tally entry for this bank line (%s)" % line["description"]


def save_exceptions(connection, found):
    with connection:
        connection.execute("DELETE FROM exception_item")
        for (source, record_id), (exception_type, note) in sorted(found.items()):
            connection.execute("INSERT INTO exception_item VALUES (?, ?, ?, ?)",
                               (source, record_id, exception_type, note))
