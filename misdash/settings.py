"""
All the numbers and names the system depends on, in one place.

If a reviewer asks "why 8 days?" or "what if we allow Rs 200?", this is the
only file to change. Every value is explained in docs/decisions.md.
"""

# ---------------------------------------------------------------------------
# Input files (looked for inside the --input folder)
# ---------------------------------------------------------------------------
SAP_FILE = "sap_invoices.csv"
TALLY_FILE = "tally_vouchers.csv"
BANK_FILE = "bank_statement.csv"
OPENING_BALANCES_FILE = "opening_balances.json"  # optional: we don't need it for the figures

REQUIRED_FILES = [SAP_FILE, TALLY_FILE, BANK_FILE]

# Name of the SQLite database file. It is created inside the --output folder.
DATABASE_FILE = "mis.sqlite"

# ---------------------------------------------------------------------------
# TDS (tax deducted at source)
# ---------------------------------------------------------------------------
# The only TDS rates we allow. Each party's rate is learned from the data by
# choosing from this list; no rate is written down per vendor.
TDS_RATES = [0.0, 0.001, 0.01, 0.02, 0.05, 0.10]

# Cash = gross - TDS, where TDS is rounded to the rupee. We accept a
# difference of up to Rs 1 to absorb that rounding.
TDS_AMOUNT_TOLERANCE = 1.00

# ---------------------------------------------------------------------------
# Tally voucher <-> bank line
# ---------------------------------------------------------------------------
# A bank line may come up to 5 days before or 8 days after the Tally voucher.
# (Customers' money is often booked in Tally a few days after it arrives.)
DATE_WINDOW_BEFORE_DAYS = 5
DATE_WINDOW_AFTER_DAYS = 8

# When both records carry the same cheque number, we allow a longer gap,
# because a cheque can take a while to be presented and cleared.
CHEQUE_WINDOW_DAYS = 15

# "Same transaction, amounts differ": same party, inside the date window,
# and the bank amount is within this many rupees of the voucher amount
# (or the two amounts differ by a digit typo, see decisions.md).
AMOUNT_DIFF_LIMIT = 100.00

# ---------------------------------------------------------------------------
# Combinations (one voucher for several invoices, one bank line for
# several vouchers)
# ---------------------------------------------------------------------------
# Largest group of records we try to add up to one amount.
MAX_COMBINATION_SIZE = 4

# ---------------------------------------------------------------------------
# Party names (Tally ledger names and bank names -> SAP party)
# ---------------------------------------------------------------------------
# Words that say nothing about who the party is, ignored when comparing names.
NAME_STOPWORDS = {"PVT", "PRIVATE", "LTD", "LT", "LIMITED", "LLP", "P", "THE",
                  "AND", "CO", "SRI", "M/S", "MS"}

# Name similarity runs from 0 (nothing in common) to 1 (same words).
# The best SAP party is accepted only if it scores at least NAME_MIN_SCORE
# and beats the second best by NAME_MIN_MARGIN, so we never pick between two
# look-alike names (for example two "Deccan ..." companies) by luck.
NAME_MIN_SCORE = 0.4
NAME_MIN_MARGIN = 0.2

# A Tally ledger whose invoice references point to one party at least this
# share of the time is mapped to that party, even if the name is unclear.
REFERENCE_VOTE_SHARE = 0.6

# ---------------------------------------------------------------------------
# Payment kinds that have no SAP invoice
# ---------------------------------------------------------------------------
# Checked in this order against the Tally ledger name and the bank description
# (the first that fits wins). Bank charges come first because "RTGS CHGS INCL
# GST" also contains the word GST. \b means "word boundary", so RENT does not
# match "RENTALS".
CATEGORY_RULES = [
    ("bank_charges", r"\bCHGS\b|\bBANK CHARGES\b"),
    ("interest", r"\bINT CR\b|\bINTEREST\b"),
    ("salary", r"\bSAL\b|\bSALARIES\b|\bSALARY\b"),
    ("gst", r"\bGST PMT\b|\bGST ELECTRONIC\b"),
    ("tds", r"\bTAX PMT\b|\bCBDT\b|\bTDS PAYABLE\b"),
    ("pf_esi", r"\bEPFO\b|\bPF\b|\bESI\b"),
    ("loan", r"\bLOAN\b"),
    ("rent", r"\bRENT\b"),
]

# ---------------------------------------------------------------------------
# Duplicates
# ---------------------------------------------------------------------------
# Two vouchers with the same party, amount and reference this many days
# apart (or less) are treated as a possible duplicate.
DUPLICATE_WINDOW_DAYS = 5
