"""
Compares our output for one month with an answer key, the way the scorer does.

    python tools/check_july.py --key <answer_key_july folder> [--ours output/2026-07]

  * Links: pairs are compared without caring about left/right order or
    match_id. Our 'review' links are left out (they neither earn nor lose).
  * Exceptions: compared on (source, record_id, exception_type).
  * MIS: every figure must be within Rs 1; top_5_vendors must have the same
    vendors in the same order (amounts within Rs 1).

If the database (mis.sqlite, one folder above --ours) is there, missing and
extra links are printed with the records' details, to see why they differ.
"""

import argparse
import csv
import json
import os
import sqlite3


# ----------------------------------------------------------------- reading

def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def link_pairs(rows, skip_review):
    """Each link as an unordered pair {(source, id), (source, id)}."""
    pairs = set()
    for row in rows:
        if skip_review and row["match_type"] == "review":
            continue
        pairs.add(frozenset([(row["left_source"], row["left_id"]),
                             (row["right_source"], row["right_id"])]))
    return pairs


def score(ours, theirs):
    """Precision, recall and F1, as fractions (1.0 = perfect)."""
    hits = len(ours & theirs)
    precision = hits / len(ours) if ours else (1.0 if not theirs else 0.0)
    recall = hits / len(theirs) if theirs else (1.0 if not ours else 0.0)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return precision, recall, f1


# ---------------------------------------------------------------- details

def describe(db, source, record_id):
    """One line about a record, read from our database (if we have it)."""
    if db is None:
        return source + " " + record_id
    if source == "sap":
        row = db.execute("SELECT i.*, p.name FROM invoice i JOIN party p USING (party_id) "
                         "WHERE document_no = ?", (record_id,)).fetchone()
        if row:
            return "sap %s %s %s gross %.2f net %.2f posted %s" % (
                record_id, row["reference"], row["name"], row["gross_amount"],
                row["net_amount"], row["posting_date"])
    elif source == "tally":
        row = db.execute("SELECT * FROM voucher WHERE voucher_no = ?", (record_id,)).fetchone()
        if row:
            return "tally %s %s %s %.2f %s | %s" % (
                record_id, row["voucher_date"], row["direction"], row["amount"],
                row["ledger"], row["narration"])
    elif source == "bank":
        row = db.execute("SELECT * FROM bank_line WHERE txn_id = ?", (record_id,)).fetchone()
        if row:
            return "bank %s %s %s %.2f | %s" % (
                record_id, row["txn_date"], row["direction"], row["amount"], row["description"])
    return source + " " + record_id + " (not found)"


def print_pairs(title, pairs, db, limit):
    print("\n" + title + " (" + str(len(pairs)) + ")")
    for pair in sorted(pairs, key=lambda p: sorted(p))[:limit]:
        first, second = sorted(pair)
        print("  - " + describe(db, *first))
        print("    " + describe(db, *second))
    if len(pairs) > limit:
        print("  ... and " + str(len(pairs) - limit) + " more (use --show)")


# -------------------------------------------------------------------- main

def main():
    parser = argparse.ArgumentParser(description="Compare our output with an answer key.")
    parser.add_argument("--key", required=True, help="Folder with the answer key files")
    parser.add_argument("--ours", default=os.path.join("output", "2026-07"),
                        help="Folder with our files for the same month (default output/2026-07)")
    parser.add_argument("--show", type=int, default=20, help="How many differences to list")
    args = parser.parse_args()

    db_path = os.path.join(os.path.dirname(os.path.abspath(args.ours)), "mis.sqlite")
    db = None
    if os.path.isfile(db_path):
        db = sqlite3.connect(db_path)
        db.row_factory = sqlite3.Row

    # ---- links
    our_rows = read_csv(os.path.join(args.ours, "matches.csv"))
    ours = link_pairs(our_rows, skip_review=True)
    theirs = link_pairs(read_csv(os.path.join(args.key, "matches.csv")), skip_review=False)
    p, r, f = score(ours, theirs)
    reviews = sum(1 for row in our_rows if row["match_type"] == "review")
    print("LINKS       precision %.3f  recall %.3f  F1 %.3f   (ours %d, key %d, our review links %d)"
          % (p, r, f, len(ours), len(theirs), reviews))

    # ---- exceptions
    def exception_set(path):
        return {(row["source"], row["record_id"], row["exception_type"]) for row in read_csv(path)}
    our_exc = exception_set(os.path.join(args.ours, "exceptions.csv"))
    key_exc = exception_set(os.path.join(args.key, "exceptions.csv"))
    p, r, f = score(our_exc, key_exc)
    print("EXCEPTIONS  precision %.3f  recall %.3f  F1 %.3f   (ours %d, key %d)"
          % (p, r, f, len(our_exc), len(key_exc)))

    # ---- MIS
    with open(os.path.join(args.key, "mis_summary.json"), encoding="utf-8") as handle:
        key_mis = json.load(handle)
    with open(os.path.join(args.ours, "mis_summary.json"), encoding="utf-8") as handle:
        our_mis = json.load(handle)
    print("\nMIS")
    passed = total = 0
    for month, key_figures in key_mis.items():
        mine = our_mis.get(month, {})
        for name, expected in key_figures.items():
            got = mine.get(name)
            total += 1
            if name == "top_5_vendors":
                ok = (got is not None and len(got) == len(expected) and all(
                    g["vendor"] == e["vendor"] and abs(g["net_amount"] - e["net_amount"]) <= 1
                    for g, e in zip(got, expected)))
                print("  %-26s %s" % (name, "OK" if ok else "DIFFERENT"))
                if not ok:
                    print("      ours: %s\n      key : %s" % (got, expected))
            else:
                ok = got is not None and abs(got - expected) <= 1
                diff = "" if got is None else "diff %.2f" % (got - expected)
                print("  %-26s ours %-16s key %-16s %s %s" % (name, got, expected,
                                                            "OK" if ok else "WRONG", diff))
            passed += ok
    print("  MIS score: %d of %d figures right" % (passed, total))

    # ---- differences, to see what to fix
    print_pairs("MISSING LINKS (in key, not ours)", theirs - ours, db, args.show)
    print_pairs("EXTRA LINKS (ours, not in key)", ours - theirs, db, args.show)
    print("\nMISSING EXCEPTIONS: " + (", ".join(sorted(map(str, key_exc - our_exc))) or "none"))
    print("EXTRA EXCEPTIONS  : " + (", ".join(sorted(map(str, our_exc - key_exc))) or "none"))


if __name__ == "__main__":
    main()
