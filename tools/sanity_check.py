"""
Quick health numbers for every month, including months with no answer key.

    python tools/sanity_check.py [--output output]

Per month (by the voucher / bank line date):
  * party vouchers with no SAP link (excluding duplicates)
  * review links
  * vouchers and bank lines with no link between Tally and the bank
  * exceptions by type
"""

import argparse
import os
import sqlite3


def main():
    parser = argparse.ArgumentParser(description="Health numbers per month.")
    parser.add_argument("--output", default="output", help="The run's output folder")
    args = parser.parse_args()
    db = sqlite3.connect(os.path.join(args.output, "mis.sqlite"))

    def one(sql, *params):
        return db.execute(sql, params).fetchone()[0]

    months = [row[0] for row in db.execute(
        "SELECT DISTINCT substr(txn_date, 1, 7) FROM bank_line ORDER BY 1")]
    print("%-8s %12s %8s %14s %14s  %s" % ("month", "no SAP link", "review", "voucher no bank",
                                           "bank no voucher", "exceptions"))
    for month in months:
        like = month + "%"
        no_sap = one("""SELECT COUNT(*) FROM voucher v WHERE v.category = 'party'
                        AND v.voucher_date LIKE ?
                        AND NOT EXISTS (SELECT 1 FROM link l WHERE l.right_id = v.voucher_no
                                        AND l.left_source = 'sap')
                        AND NOT EXISTS (SELECT 1 FROM exception_item x WHERE x.record_id = v.voucher_no
                                        AND x.exception_type = 'duplicate')""", like)
        review = one("""SELECT COUNT(*) FROM link l JOIN voucher v
                        ON v.voucher_no = CASE l.left_source WHEN 'sap' THEN l.right_id ELSE l.left_id END
                        WHERE l.match_type = 'review' AND v.voucher_date LIKE ?""", like)
        voucher_no_bank = one("""SELECT COUNT(*) FROM voucher v WHERE v.voucher_date LIKE ?
                        AND NOT EXISTS (SELECT 1 FROM link l WHERE l.left_id = v.voucher_no
                                        AND l.right_source = 'bank')""", like)
        bank_no_voucher = one("""SELECT COUNT(*) FROM bank_line b WHERE b.txn_date LIKE ?
                        AND NOT EXISTS (SELECT 1 FROM link l WHERE l.right_id = b.txn_id
                                        AND l.right_source = 'bank')""", like)
        exceptions = db.execute("""
            SELECT x.exception_type, COUNT(*) FROM exception_item x
            LEFT JOIN invoice i ON x.source = 'sap' AND i.document_no = x.record_id
            LEFT JOIN voucher v ON x.source = 'tally' AND v.voucher_no = x.record_id
            LEFT JOIN bank_line b ON x.source = 'bank' AND b.txn_id = x.record_id
            WHERE COALESCE(i.posting_date, v.voucher_date, b.txn_date) LIKE ?
            GROUP BY 1 ORDER BY 1""", (like,)).fetchall()
        print("%-8s %12d %8d %14d %14d  %s" % (month, no_sap, review, voucher_no_bank, bank_no_voucher,
                                               ", ".join("%s=%d" % row for row in exceptions)))


if __name__ == "__main__":
    main()
