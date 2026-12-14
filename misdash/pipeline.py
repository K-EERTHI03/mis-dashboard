"""
The whole run, step by step. Each step is a separate module:

  1. loader   load the CSV files into the database and clean them
  2. parties  who each voucher / bank line is about, and its references;
     tds      each party's TDS rate
  3. matching link invoices, vouchers and bank lines; decide exceptions
              (links and exceptions are recalculated from scratch every run)
  4. mis      calculate the monthly figures
  5. writer   write the output files
"""

import os

from misdash import settings
from misdash.database import open_database
from misdash.loader import build_clean_tables, load_raw_files
from misdash.matching import run_matching
from misdash.mis import save_all_months
from misdash.parties import identify_parties
from misdash.tds import learn_tds_rates
from misdash.writer import write_outputs


def _format_counts(counts):
    return ", ".join("%s=%s" % (key, value) for key, value in sorted(counts.items(), key=str))


def run_pipeline(input_folder, output_folder):
    os.makedirs(output_folder, exist_ok=True)
    connection = open_database(os.path.join(output_folder, settings.DATABASE_FILE))
    try:
        # 1. Load
        raw_counts = load_raw_files(connection, input_folder)
        warnings = build_clean_tables(connection)
        print("Loaded rows  : " + ", ".join(t + "=" + str(n) for t, n in raw_counts.items()))
        for warning in warnings:
            print("  warning: " + warning)

        # 2. Understand the records: who each one is about, references, TDS rates
        summary = identify_parties(connection)
        print("Vouchers     : " + _format_counts(summary["voucher"]))
        print("Bank lines   : " + _format_counts(summary["bank_line"]))
        print("Name mapping : " + _format_counts(summary["aliases"]))
        rates = learn_tds_rates(connection)
        print("TDS rates    : learned for %d parties" % len(rates))

        # 3. Matching and exceptions
        result = run_matching(connection)
        print("Links        : " + _format_counts(result["links"]))
        print("Exceptions   : " + _format_counts(result["exceptions"]))

        # 4. MIS figures
        save_all_months(connection)

        # 5. Output files
        months = write_outputs(connection, output_folder)
        print("Months       : " + ", ".join(months))
        print("Output files written to " + os.path.abspath(output_folder))
    finally:
        connection.close()
