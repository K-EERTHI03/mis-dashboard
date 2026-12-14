"""
Linking SAP invoices to the Tally vouchers that paid them.

Only party vouchers take part (not salaries, GST and so on), never a
duplicate voucher. A voucher only pays invoices of its own party, posted on
or before the voucher date.

Each invoice has a REMAINING amount: the cash we still expect for it
(gross - TDS at the party's rate) minus what earlier links already covered.
Matching always compares a voucher with remaining amounts, which is how the
second half of a part payment finds its invoice.

The passes, surest first. Each pass only looks at vouchers still unlinked.

  1. Reference + amount (exact, confidence 1.0)
     The narration names the invoice(s) exactly, and:
       - the amount equals their remaining amounts added up, or
       - the narration says "part payment" and the amount is less than the
         remaining amount, or
       - (one invoice) the amount is close (within Rs 100 or a digit typo);
         the bank step reports the difference.
     A reference whose amount doesn't fit is ignored: the amount wins.
  2. Party + amount (fuzzy, 0.85)
     Exactly one open invoice of the party has a remaining amount equal to
     the voucher amount.
  3. Combination (fuzzy, 0.85)
     Exactly one group of 2-4 open invoices of the party adds up to it.
  4. Part payment without a usable reference (fuzzy, 0.85)
     The narration says "part payment" and exactly one open invoice of the
     party still has more than this amount left.
  Tie-breakers, in order: invoices that look like the narration's reference
  (a typo of it), then the oldest invoices (bills are normally paid oldest
  first). Passes 2-4 are repeated until nothing new is linked, because one link can
  open the way for another (the second half of a part payment).
  When several invoices fit equally well, we link none and record a review
  link to each, so a person can decide.
"""

from misdash import settings
from misdash.money import expected_cash
from misdash.records import amounts_close, make_link, pick_one, subsets_adding_up_to
from misdash.references import ref_parts

EXACT, FUZZY = 1.0, 0.85
REVIEW_CONFIDENCE = 0.5


class InvoiceBook:
    """The open invoices and how much of each is already covered."""

    def __init__(self, invoices, rates, duplicate_invoices):
        self.invoices = invoices
        self.rates = rates                        # party_id -> learned TDS rate or None
        self.duplicates = duplicate_invoices
        self.covered = {doc: 0.0 for doc in invoices}
        self.rates_used = {}                      # party_id -> list of rates that made links
        self.by_ref = {}
        self.by_party = {}
        for invoice in invoices.values():
            self.by_ref.setdefault(invoice["ref_norm"], invoice)   # first one wins
            self.by_party.setdefault(invoice["party_id"], []).append(invoice)
        # a duplicate invoice is found by its own exact reference only
        for doc in duplicate_invoices:
            self.by_ref[invoices[doc]["ref_norm"]] = invoices[doc]

    def rates_to_try(self, party_id):
        rate = self.rates.get(party_id)
        return [rate] if rate is not None else settings.TDS_RATES

    def remaining(self, invoice, rate):
        cash = expected_cash(invoice["gross_amount"], invoice["net_amount"], rate)
        return round(cash - self.covered[invoice["document_no"]], 2)

    def open_invoices(self, voucher):
        """Invoices of the voucher's party, posted by the voucher date,
        not yet fully covered and not duplicates."""
        return [inv for inv in self.by_party.get(voucher["party_id"], [])
                if inv["posting_date"] <= voucher["voucher_date"]
                and inv["document_no"] not in self.duplicates
                and self.remaining(inv, self.rates_to_try(inv["party_id"])[0])
                > settings.TDS_AMOUNT_TOLERANCE]

    def fitting_rate(self, invoices, amount):
        """The single rate at which the invoices' remaining amounts add up
        to `amount` (within Rs 1), or None."""
        party_id = invoices[0]["party_id"]
        fits = [rate for rate in self.rates_to_try(party_id)
                if abs(sum(self.remaining(inv, rate) for inv in invoices) - amount)
                <= settings.TDS_AMOUNT_TOLERANCE]
        return fits[0] if len(fits) == 1 else None


def match_sap_to_tally(vouchers, invoices, rates, duplicate_vouchers, duplicate_invoices):
    """Returns (links, invoice book). The book's `covered` amounts are also
    stored on the links (covered_amount), which the MIS figures use."""
    book = InvoiceBook(invoices, rates, duplicate_invoices)
    candidates = sorted((v for v in vouchers.values()
                         if v["category"] == "party" and v["voucher_no"] not in duplicate_vouchers),
                        key=lambda v: (v["voucher_date"], v["voucher_no"]))
    links = []
    linked = set()

    def link_all(voucher, invoice_amounts, exact, rule, rate=None):
        """Record links from `voucher` to each (invoice, amount covered).
        `rate` is the TDS rate that made the amounts fit, if one did."""
        if rate is not None:
            book.rates_used.setdefault(voucher["party_id"], []).append(rate)
        part = "; part payment" if voucher["part_payment"] else ""
        for invoice, amount in invoice_amounts:
            if exact:
                reason = "Reference " + invoice["reference"] + " in narration" + part
            else:
                reason = "Party, amount (net of TDS) and date" + part
            links.append(make_link("sap", invoice["document_no"], "tally", voucher["voucher_no"],
                                   "exact" if exact else "fuzzy", EXACT if exact else FUZZY,
                                   reason, rule, round(amount, 2)))
            book.covered[invoice["document_no"]] += amount
        linked.add(voucher["voucher_no"])

    def review_all(voucher, groups, rule):
        """Several equally good answers: a review link to every invoice in them."""
        seen = set()
        for group in groups:
            for invoice in group:
                if invoice["document_no"] not in seen:
                    seen.add(invoice["document_no"])
                    links.append(make_link("sap", invoice["document_no"], "tally",
                                           voucher["voucher_no"], "review", REVIEW_CONFIDENCE,
                                           "Several open invoices fit this payment; check which",
                                           rule))
        linked.add(voucher["voucher_no"])

    # ---- pass 1: reference + amount
    for voucher in candidates:
        refs = [ref for ref in voucher["refs"].split(";") if ref]
        named = [book.by_ref.get(ref) for ref in refs]
        if not refs or any(inv is None or inv["party_id"] != voucher["party_id"]
                           or inv["posting_date"] > voucher["voucher_date"] for inv in named):
            continue
        rate = book.fitting_rate(named, voucher["amount"])
        if rate is not None:
            link_all(voucher, [(inv, book.remaining(inv, rate)) for inv in named], True, "1 reference",
                     rate)
            continue
        if len(named) == 1:
            invoice = named[0]
            left = book.remaining(invoice, book.rates_to_try(invoice["party_id"])[0])
            if voucher["part_payment"] and voucher["amount"] < left - settings.TDS_AMOUNT_TOLERANCE:
                link_all(voucher, [(invoice, voucher["amount"])], True, "1 reference, part payment")
            elif left > settings.TDS_AMOUNT_TOLERANCE and amounts_close(voucher["amount"], left):
                link_all(voucher, [(invoice, max(voucher["amount"], left))], True,
                         "1 reference, amount differs")

    # ---- passes 2-4 are repeated until nothing new is linked: a link made
    # in a later pass (say the first half of a part payment) can make an
    # earlier pass work for another voucher (the second half).
    while True:
        linked_before = len(linked)
        # ---- pass 2: party + amount (one invoice)
        for voucher in candidates:
            if voucher["voucher_no"] in linked:
                continue
            fits = [[inv] for inv in book.open_invoices(voucher)
                    if book.fitting_rate([inv], voucher["amount"]) is not None]
            fits = _oldest_first(_prefer_referenced(fits, voucher))
            if len(fits) == 1:
                invoice = fits[0][0]
                rate = book.fitting_rate([invoice], voucher["amount"])
                link_all(voucher, [(invoice, book.remaining(invoice, rate))], False,
                         "2 party + amount", rate)
            elif len(fits) > 1:
                review_all(voucher, fits, "2 party + amount, tie")

        # ---- pass 3: several invoices for one voucher
        for voucher in candidates:
            if voucher["voucher_no"] in linked or voucher["part_payment"]:
                continue
            open_list = book.open_invoices(voucher)
            groups = []
            for rate in book.rates_to_try(voucher["party_id"]):
                groups += subsets_adding_up_to(
                    open_list, voucher["amount"], lambda inv, r=rate: book.remaining(inv, r),
                    tolerance=settings.TDS_AMOUNT_TOLERANCE)
            groups = _oldest_first(_prefer_referenced(groups, voucher))
            group = pick_one(groups)
            if group:
                rate = book.fitting_rate(group, voucher["amount"])
                link_all(voucher, [(inv, book.remaining(inv, rate)) for inv in group], False,
                         "3 combination", rate)
            elif len(groups) > 1:
                review_all(voucher, groups[:3], "3 combination, tie")

        # ---- pass 4: part payment without a usable reference
        for voucher in candidates:
            if voucher["voucher_no"] in linked or not voucher["part_payment"]:
                continue
            bigger = [inv for inv in book.open_invoices(voucher)
                      if book.remaining(inv, book.rates_to_try(inv["party_id"])[0])
                      > voucher["amount"] + settings.TDS_AMOUNT_TOLERANCE]
            bigger = [[inv] for inv in bigger]
            bigger = _prefer_referenced(bigger, voucher)
            if len(bigger) == 1:
                link_all(voucher, [(bigger[0][0], voucher["amount"])], False, "4 part payment")
        if len(linked) == linked_before:
            break

    return links, book


def _oldest_first(groups):
    """When several groups fit, keep the one(s) whose newest invoice is the
    oldest: bills are normally paid oldest first. Still a tie if the dates
    are equal too."""
    if len(groups) <= 1:
        return groups
    newest = [max(inv["posting_date"] for inv in group) for group in groups]
    earliest = min(newest)
    return [group for group, date in zip(groups, newest) if date == earliest]


def _prefer_referenced(groups, voucher):
    """When several groups fit, keep those whose invoices look like the
    narration's references (same prefix and number, or a number with one
    digit wrong). This turns a typo like 'SBC/887/06-27' into a tie-breaker."""
    if len(groups) <= 1 or not voucher["refs"]:
        return groups
    wanted = [ref_parts(ref) for ref in voucher["refs"].split(";") if ref]

    def looks_named(invoice):
        prefix, number = ref_parts(invoice["ref_norm"])
        return any(p == prefix and _one_digit_off(n, number) for p, n in wanted)

    best = [group for group in groups if all(looks_named(inv) for inv in group)]
    return best or groups


def _one_digit_off(a, b):
    if a == b:
        return True
    if len(a) != len(b):
        return False
    differences = [i for i in range(len(a)) if a[i] != b[i]]
    return len(differences) == 1 or (
        len(differences) == 2 and differences[1] == differences[0] + 1
        and a[differences[0]] == b[differences[1]] and a[differences[1]] == b[differences[0]])
