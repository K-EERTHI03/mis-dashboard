"""
Working out WHO each Tally voucher and bank line is about.

The same company has a different name in each system:
    SAP    "Sri Balaji Cements Pvt Ltd"   (the master name, ID V20104)
    Tally  "Balaji Cements (Sri)"
    Bank   "BALAJI CEMENTS"
and some records are not about a company at all (salaries, GST, bank
charges...). For every voucher and bank line we fill in:

    party_id      the SAP party, when we are sure
    category      'party', or a kind of payment with no invoice
                  (salary, gst, tds, pf_esi, loan, rent, bank_charges,
                  interest), or 'unknown'
    refs, cheque_no, part_payment   what the text tells us (references.py)

How a Tally ledger name is mapped to an SAP party:
  1. Kind of payment: if the ledger name fits a category rule (settings),
     it is not a party.
  2. Reference votes: each invoice reference in that ledger's narrations
     that is exactly an SAP reference is one vote for that invoice's party.
     A clear majority wins. This is the strongest evidence we have.
  3. Name similarity: otherwise, the SAP name most like the ledger name,
     if it is clearly the best (see name_similarity()).

How a bank line is mapped:
  1. Kind of payment from the description (charges, tax, salary...).
  2. Name similarity of the bank's name to the SAP name and the Tally
     ledger names we already mapped.
  3. If the name is unclear, the references after the name: a vendor's own
     bill prefix (SBC- is always Sri Balaji Cements) or an INV number.
"""

import re
from collections import Counter
from functools import lru_cache

from misdash import settings
from misdash.references import (bank_refs, narration_cheque_no, narration_refs,
                                ref_parts, says_part_payment, split_bank_description)


# ----------------------------------------------------------- name similarity

@lru_cache(maxsize=None)   # remember the answer for each name: names repeat a lot
def name_words(name):
    """'Balaji Cements (Sri)' -> ('BALAJI', 'CEMENTS')
    Capitals, & read as AND, punctuation removed, and words that say nothing
    about who it is (Pvt, Ltd, Sri...) and one-letter words dropped."""
    text = re.sub(r"[^A-Z0-9 ]", " ", (name or "").upper().replace("&", " AND "))
    return tuple(word for word in text.split()
                 if word not in settings.NAME_STOPWORDS and len(word) > 1
                 and not re.search(r"\d", word))


def _singular(word):
    return word[:-1] if len(word) > 3 and word.endswith("S") else word


@lru_cache(maxsize=None)
def words_match(a, b):
    """Same word, allowing a plural 's' and short forms:
    EDU = EDUCATIONAL, COMM = COMMERCIAL, SOC = SOCIETY (bank names are cut
    short), LABS = LABORATORIES, DIESELS = DIESEL."""
    a, b = _singular(a), _singular(b)
    shorter, longer = sorted((a, b), key=len)
    return len(shorter) >= 3 and longer.startswith(shorter)


def name_similarity(alias, full_name):
    """How alike two names are, from 0 to 1.

    Each word of the alias is matched to a word of the full name: the same
    word or a short form (words_match), two words written as one
    (SAIKRUPA = SAI KRUPA, ROADLINES = ROAD LINES), or initials
    (RMC = Ready Mix Concrete, OA = Owners Association).
    Score = matched words on both sides / all words on both sides.
    """
    a_words, b_words = name_words(alias), name_words(full_name)
    if not a_words or not b_words:
        return 0.0
    used = set()           # positions in b_words already matched
    matched_a = matched_b = 0

    def free(positions):
        return all(p not in used for p in positions)

    for word in a_words:
        found = None
        for j, other in enumerate(b_words):                       # same word / short form
            if j not in used and words_match(word, other):
                found = [j]
                break
        if found is None:                                         # two words glued together
            for j in range(len(b_words) - 1):
                if free([j, j + 1]) and word == b_words[j] + b_words[j + 1]:
                    found = [j, j + 1]
                    break
        if found is None and 2 <= len(word) <= 4:                 # initials
            for size in range(2, 5):
                for j in range(len(b_words) - size + 1):
                    span = list(range(j, j + size))
                    if free(span) and word == "".join(b_words[k][0] for k in span):
                        found = span
                        break
                if found:
                    break
        if found:
            used.update(found)
            matched_a += 1
            matched_b += len(found)
    return (matched_a + matched_b) / (len(a_words) + len(b_words))


def best_party_by_name(alias, names_by_party):
    """Pick the party whose name (any of its names) is most like `alias`.

    Returns (party_id, score) when the best is good enough AND clearly better
    than the runner-up; otherwise (None, best score).
    """
    scores = sorted(((max(name_similarity(alias, name) for name in names), party_id)
                     for party_id, names in names_by_party.items()), reverse=True)
    if not scores:
        return None, 0.0
    best_score, best_party = scores[0]
    second_score = scores[1][0] if len(scores) > 1 else 0.0
    if best_score >= settings.NAME_MIN_SCORE and best_score - second_score >= settings.NAME_MIN_MARGIN:
        return best_party, best_score
    return None, best_score


def category_of(text):
    """The kind of payment (salary, gst, ...) if the text fits a rule, else None."""
    upper = (text or "").upper()
    for category, pattern in settings.CATEGORY_RULES:
        if re.search(pattern, upper):
            return category
    return None


# ---------------------------------------------------------------- the step

def identify_parties(connection):
    """Fill in party_id, category, refs, cheque_no and part_payment for every
    voucher and bank line, and record each alias in party_alias.
    Returns a short summary for printing."""
    parties = {row["party_id"]: row["name"] for row in connection.execute("SELECT * FROM party")}
    invoice_party = {row["ref_norm"]: row["party_id"] for row in
                     connection.execute("SELECT ref_norm, party_id FROM invoice")}
    # Each vendor's bill prefix (SBC, VST, ...), only if just one party uses it.
    prefix_owners = {}
    for ref, party_id in invoice_party.items():
        prefix_owners.setdefault(ref_parts(ref)[0], set()).add(party_id)
    bill_prefix = {prefix: owners.pop() for prefix, owners in prefix_owners.items()
                   if prefix and len(owners) == 1}

    with connection:
        connection.execute("DELETE FROM party_alias")
        tally_aliases = _identify_vouchers(connection, parties, invoice_party)
        _identify_bank_lines(connection, parties, invoice_party, bill_prefix, tally_aliases)
    return _summary(connection)


def _identify_vouchers(connection, parties, invoice_party):
    vouchers = connection.execute("SELECT * FROM voucher").fetchall()

    # What each narration says, and the reference votes per ledger.
    votes = {}
    for voucher in vouchers:
        refs = narration_refs(voucher["narration"])
        connection.execute(
            "UPDATE voucher SET refs = ?, cheque_no = ?, part_payment = ? WHERE voucher_no = ?",
            (";".join(refs), narration_cheque_no(voucher["narration"]),
             int(says_part_payment(voucher["narration"])), voucher["voucher_no"]))
        ledger_votes = votes.setdefault(voucher["ledger"], Counter())
        for ref in refs:
            if ref in invoice_party:
                ledger_votes[invoice_party[ref]] += 1

    names_by_party = {party_id: [name] for party_id, name in parties.items()}
    mapped = {}   # ledger -> party_id, for the bank step
    for ledger, ledger_votes in votes.items():
        party_id, method, score = None, "unknown", None
        category = category_of(ledger)
        if category:
            method = "category"
        else:
            name_party, name_score = best_party_by_name(ledger, names_by_party)
            if ledger_votes:
                top_party, top_count = ledger_votes.most_common(1)[0]
                share = top_count / sum(ledger_votes.values())
                # A single vote is enough only if the name doesn't point elsewhere.
                if share >= settings.REFERENCE_VOTE_SHARE and (
                        top_count >= 2 or name_party in (None, top_party)):
                    party_id, method, score = top_party, "reference votes", round(share, 2)
            if party_id is None and name_party:
                party_id, method, score = name_party, "name", round(name_score, 2)
            category = "party" if party_id else "unknown"
            if party_id:
                mapped[ledger] = party_id

        connection.execute("INSERT INTO party_alias VALUES ('tally', ?, ?, ?, ?)",
                           (ledger, party_id, method, score))
        connection.execute("UPDATE voucher SET party_id = ?, category = ? WHERE ledger = ?",
                           (party_id, category, ledger))
    return mapped


def _identify_bank_lines(connection, parties, invoice_party, bill_prefix, tally_aliases):
    # Every name we know for each party: the SAP name and its Tally ledger names.
    names_by_party = {party_id: [name] for party_id, name in parties.items()}
    for ledger, party_id in tally_aliases.items():
        names_by_party[party_id].append(ledger)

    name_cache = {}   # the same bank name appears many times; score it once
    for line in connection.execute("SELECT * FROM bank_line").fetchall():
        name, reference_text, cheque_no = split_bank_description(line["description"])
        refs = bank_refs(reference_text)
        party_id = None
        category = category_of(line["description"])

        if not category and name:
            if name not in name_cache:
                name_cache[name] = best_party_by_name(name, names_by_party)
            party_id, score = name_cache[name]
            method = "name"
            if party_id is None:
                # Name unclear: do the references all point at one party?
                owners = set()
                for ref in refs:
                    prefix, number = ref_parts(ref)
                    if prefix in bill_prefix:
                        owners.add(bill_prefix[prefix])
                    elif "INV-" + number in invoice_party and prefix in ("", "INV"):
                        owners.add(invoice_party["INV-" + number])
                if len(owners) == 1:
                    party_id, method, score = owners.pop(), "bill prefix", None
                else:
                    method = "unknown"
            connection.execute("INSERT OR IGNORE INTO party_alias VALUES ('bank', ?, ?, ?, ?)",
                               (name, party_id, method, None if score is None else round(score, 2)))
            category = "party" if party_id else "unknown"
        elif not category:
            category = "unknown"

        connection.execute(
            "UPDATE bank_line SET counterparty = ?, party_id = ?, category = ?, refs = ?,"
            " cheque_no = ?, part_payment = ? WHERE txn_id = ?",
            (name, party_id, category, ";".join(refs), cheque_no,
             int(says_part_payment(reference_text)), line["txn_id"]))


def _summary(connection):
    def counts(table):
        return dict(connection.execute(
            "SELECT category, COUNT(*) FROM " + table + " GROUP BY category").fetchall())
    return {"voucher": counts("voucher"), "bank_line": counts("bank_line"),
            "aliases": dict(connection.execute(
                "SELECT source || ' ' || method, COUNT(*) FROM party_alias GROUP BY 1").fetchall())}
