"""
Print a salted hash for a new dashboard password.

    python tools/make_password_hash.py

Then set the two environment variables before starting the dashboard, e.g.
in PowerShell:
    $env:MIS_DASHBOARD_USER = "keerthika"
    $env:MIS_DASHBOARD_PASSWORD_HASH = '<the printed hash>'
(Use single quotes: the hash contains '$'.)
"""

import getpass
import os
import sys

# auth.py lives in the dashboard folder
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard"))
from auth import hash_password  # noqa: E402


def main():
    password = getpass.getpass("New password: ")
    if len(password) < 8:
        sys.exit("Please use at least 8 characters.")
    if getpass.getpass("Type it again: ") != password:
        sys.exit("The two passwords are different.")
    print(hash_password(password))


if __name__ == "__main__":
    main()
