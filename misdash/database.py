"""Opening the SQLite database and creating the tables."""

import os
import sqlite3

SCHEMA_FILE = os.path.join(os.path.dirname(__file__), "schema.sql")


def open_database(path):
    """Open (or create) the database file and make sure all tables exist."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row  # lets us read columns by name: row["amount"]
    with open(SCHEMA_FILE, encoding="utf-8") as schema:
        connection.executescript(schema.read())
    return connection
