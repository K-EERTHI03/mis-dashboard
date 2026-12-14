-- Database structure (SQLite).
--
-- Two layers:
--   1. raw_*   : each input file exactly as given, every value kept as text.
--   2. cleaned : the same records with real dates (YYYY-MM-DD) and numbers,
--                one amount plus a direction ('in' or 'out').
--
-- Every table has a PRIMARY KEY on the record's own ID, so loading the same
-- file twice can never create two copies of a record.
-- "IF NOT EXISTS" makes this script safe to run on every start.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------- raw layer

CREATE TABLE IF NOT EXISTS raw_sap (
    document_no   TEXT PRIMARY KEY,   -- "Document No"
    posting_date  TEXT,
    document_type TEXT,
    party_id      TEXT,               -- "Customer/Vendor ID"
    party_name    TEXT,               -- "Customer/Vendor Name"
    reference     TEXT,
    net_amount    TEXT,
    gst_amount    TEXT,
    gross_amount  TEXT,
    due_date      TEXT,
    source_row    INTEGER             -- line number in the file (1 = first data row)
);

CREATE TABLE IF NOT EXISTS raw_tally (
    voucher_no    TEXT PRIMARY KEY,   -- "Voucher No"
    date          TEXT,
    voucher_type  TEXT,
    party_ledger  TEXT,
    narration     TEXT,
    debit         TEXT,               -- money into the bank, e.g. "16,11,944.26"
    credit        TEXT,               -- money out of the bank
    source_row    INTEGER
);

CREATE TABLE IF NOT EXISTS raw_bank (
    txn_id        TEXT PRIMARY KEY,   -- "Txn ID"
    txn_date      TEXT,
    value_date    TEXT,
    description   TEXT,
    ref_no        TEXT,               -- "Ref / Cheque No"
    debit         TEXT,               -- money out
    credit        TEXT,               -- money in
    balance       TEXT,
    source_row    INTEGER
);

-- ----------------------------------------------------------- cleaned layer

-- One row per SAP customer or vendor. The SAP ID is the master ID that the
-- Tally and bank names will be mapped to (in a later step).
CREATE TABLE IF NOT EXISTS party (
    party_id  TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    kind      TEXT NOT NULL CHECK (kind IN ('customer', 'vendor')),
    tds_rate  REAL                -- learned during matching, e.g. 0.02; NULL until known
);

CREATE TABLE IF NOT EXISTS invoice (
    document_no   TEXT PRIMARY KEY,
    doc_type      TEXT NOT NULL CHECK (doc_type IN ('sales', 'purchase')),
    party_id      TEXT NOT NULL REFERENCES party (party_id),
    reference     TEXT,               -- e.g. INV-2113 or SBC/897/26-27
    ref_norm      TEXT,               -- the same reference in standard spelling (references.py)
    posting_date  TEXT NOT NULL,      -- YYYY-MM-DD
    due_date      TEXT,
    net_amount    REAL NOT NULL,
    gst_amount    REAL NOT NULL,
    gross_amount  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS voucher (
    voucher_no    TEXT PRIMARY KEY,
    voucher_date  TEXT NOT NULL,      -- YYYY-MM-DD
    voucher_type  TEXT NOT NULL,      -- Receipt / Payment / Journal, as in Tally
    ledger        TEXT,               -- Tally's party name
    narration     TEXT,
    direction     TEXT NOT NULL CHECK (direction IN ('in', 'out')),  -- from Debit/Credit
    amount        REAL NOT NULL CHECK (amount > 0),
    -- Filled in by parties.py (what we understood from the text):
    party_id      TEXT REFERENCES party (party_id),  -- SAP party, if this is one
    category      TEXT,               -- 'party', or salary / gst / tds / bank_charges / ...
    refs          TEXT,               -- invoice references in the narration, joined by ';'
    cheque_no     TEXT,
    part_payment  INTEGER NOT NULL DEFAULT 0   -- 1 if the narration says part payment
);

CREATE TABLE IF NOT EXISTS bank_line (
    txn_id        TEXT PRIMARY KEY,
    txn_date      TEXT NOT NULL,      -- YYYY-MM-DD
    value_date    TEXT,
    description   TEXT,
    ref_no        TEXT,
    direction     TEXT NOT NULL CHECK (direction IN ('in', 'out')),
    amount        REAL NOT NULL CHECK (amount > 0),
    balance       REAL,
    row_order     INTEGER NOT NULL,   -- order in the statement, used for the closing balance
    -- Filled in by parties.py:
    counterparty  TEXT,               -- the name part of the description
    party_id      TEXT REFERENCES party (party_id),
    category      TEXT,
    refs          TEXT,               -- references after the name, joined by ';'
    cheque_no     TEXT,
    part_payment  INTEGER NOT NULL DEFAULT 0
);

-- Every other name a party is known by, and how we worked it out.
-- e.g. ('tally', 'Balaji Cements (Sri)') -> V20104, method 'reference votes'
CREATE TABLE IF NOT EXISTS party_alias (
    source    TEXT NOT NULL CHECK (source IN ('tally', 'bank')),
    alias     TEXT NOT NULL,
    party_id  TEXT REFERENCES party (party_id),   -- NULL: not an SAP party
    method    TEXT NOT NULL,          -- 'name', 'reference votes', 'bill prefix', 'category', 'unknown'
    score     REAL,                   -- name similarity, or share of reference votes
    PRIMARY KEY (source, alias)
);

-- ------------------------------------------------------- results layer
-- Calculated from the cleaned tables. Emptied and refilled on every run.

-- One row per link between two records (sap-tally or tally-bank).
CREATE TABLE IF NOT EXISTS link (
    link_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id       TEXT NOT NULL,     -- shared by all links of one payment
    left_source    TEXT NOT NULL CHECK (left_source IN ('sap', 'tally')),
    left_id        TEXT NOT NULL,
    right_source   TEXT NOT NULL CHECK (right_source IN ('tally', 'bank')),
    right_id       TEXT NOT NULL,
    match_type     TEXT NOT NULL CHECK (match_type IN ('exact', 'fuzzy', 'review')),
    confidence     REAL NOT NULL CHECK (confidence BETWEEN 0 AND 1),
    reason         TEXT NOT NULL,     -- written to matches.csv
    rule           TEXT NOT NULL,     -- which matching pass made it (for us, not scored)
    covered_amount REAL,              -- sap-tally only: cash from the voucher counted against the invoice
    UNIQUE (left_source, left_id, right_source, right_id)   -- the same pair can't be linked twice
);

-- One row per flagged record. The primary key allows only one exception per record.
CREATE TABLE IF NOT EXISTS exception_item (
    source          TEXT NOT NULL CHECK (source IN ('sap', 'tally', 'bank')),
    record_id       TEXT NOT NULL,
    exception_type  TEXT NOT NULL
                    CHECK (exception_type IN ('unmatched', 'duplicate', 'amount_mismatch', 'needs_review')),
    note            TEXT NOT NULL,
    PRIMARY KEY (source, record_id)
);

-- The MIS figures, one row per month ("2026-07").
CREATE TABLE IF NOT EXISTS mis_month (
    month                    TEXT PRIMARY KEY,
    revenue                  REAL NOT NULL,
    expenses                 REAL NOT NULL,
    net_cash_flow            REAL NOT NULL,
    closing_bank_balance     REAL,
    receivables_outstanding  REAL NOT NULL,
    payables_outstanding     REAL NOT NULL,
    unreconciled_count       INTEGER NOT NULL,
    unreconciled_amount      REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS mis_top_vendor (
    month       TEXT NOT NULL REFERENCES mis_month (month),
    rank        INTEGER NOT NULL,     -- 1 = biggest
    party_id    TEXT NOT NULL,
    vendor      TEXT NOT NULL,        -- SAP vendor name
    net_amount  REAL NOT NULL,
    PRIMARY KEY (month, rank)
);

-- ----------------------------------------------------------------- indexes
-- An index is a sorted lookup list, like the index at the back of a book.
-- The matching steps keep asking "which invoices belong to this party?",
-- "which bank lines have this amount?" and "what happened in this month?",
-- so we index exactly those columns.

CREATE INDEX IF NOT EXISTS idx_invoice_party   ON invoice (party_id);
CREATE INDEX IF NOT EXISTS idx_invoice_posting ON invoice (posting_date);
CREATE INDEX IF NOT EXISTS idx_invoice_ref     ON invoice (ref_norm);
CREATE INDEX IF NOT EXISTS idx_voucher_party   ON voucher (party_id);
CREATE INDEX IF NOT EXISTS idx_bank_party      ON bank_line (party_id);
CREATE INDEX IF NOT EXISTS idx_voucher_date    ON voucher (voucher_date);
CREATE INDEX IF NOT EXISTS idx_voucher_amount  ON voucher (amount);
CREATE INDEX IF NOT EXISTS idx_bank_date       ON bank_line (txn_date);
CREATE INDEX IF NOT EXISTS idx_bank_amount     ON bank_line (amount);
-- "Is this record linked?" is asked for every invoice, voucher and bank line.
CREATE INDEX IF NOT EXISTS idx_link_left       ON link (left_id);
CREATE INDEX IF NOT EXISTS idx_link_right      ON link (right_id);
