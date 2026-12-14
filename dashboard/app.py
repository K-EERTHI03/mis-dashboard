"""
The MIS dashboard (Streamlit).

    python -m streamlit run dashboard/app.py -- --output output

It only READS the output files written by `run` (mis_summary.json, and
matches.csv / exceptions.csv in each month's folder). It calculates nothing
itself, so the numbers on screen are always the numbers in the files.

The other files:
    auth.py        login (password hashing, attempt limit, login page)
    components.py  the HTML cards, charts and tables
    formatting.py  ₹ amounts in Indian style, month names
    style.css      the design (colours, font, cards)
"""

import argparse
import json
import os
import sys

import pandas as pd
import streamlit as st

# Let "import auth" find the files next to this one.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import auth          # noqa: E402
import components    # noqa: E402
from formatting import month_label  # noqa: E402


def output_folder():
    """The folder given after `--` on the command line, else the MIS_OUTPUT
    environment variable (used by the tests), else 'output'."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default=os.environ.get("MIS_OUTPUT", "output"))
    args, _ = parser.parse_known_args()
    return args.output


def read_summary(folder):
    """mis_summary.json as a dict, or None if it isn't there yet."""
    path = os.path.join(folder, "mis_summary.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as handle:
        return json.load(handle)


def read_csv(path):
    """A CSV file as a table of text; an empty table if the file is missing."""
    return pd.read_csv(path, dtype=str) if os.path.isfile(path) else pd.DataFrame()


# ------------------------------------------------------------------ page

st.set_page_config(page_title="Mini MIS Dashboard", page_icon=":material/insights:",
                   layout="wide", initial_sidebar_state="expanded")
components.load_style()

# 1. Nobody sees data before signing in.
if not auth.logged_in_user():
    auth.show_login_page()
    st.stop()

# 2. The output files.
folder = output_folder()
summary = read_summary(folder)
months = sorted(summary) if summary else []

# 3. Sidebar: brand, reporting period, account.
with st.sidebar:
    components.sidebar_brand()
    month = None
    if months:
        components.side_section("Reporting period")
        month = st.selectbox("Month", months, index=len(months) - 1, format_func=month_label,
                             label_visibility="collapsed")
    with st.container(key="sidebar_account"):
        components.side_section("Account")
        components.user_row(auth.logged_in_user())
        if st.button("Log out", icon=":material/logout:", width="stretch"):
            auth.logout()
            st.rerun()

if not months:
    components.missing_output(folder)
    st.stop()

position = months.index(month)
previous_month = months[position - 1] if position > 0 else None
figures = summary[month]
exceptions = read_csv(os.path.join(folder, month, "exceptions.csv"))
matches = read_csv(os.path.join(folder, month, "matches.csv"))

# 4. Header.
components.page_header(month, folder)

# 5. Tabs.
overview, exceptions_tab, links_tab = st.tabs(
    ["Overview", "Exceptions (%d)" % len(exceptions), "Reconciliation links (%d)" % len(matches)])

with overview:
    components.kpi_grid(figures, summary[previous_month] if previous_month else None, previous_month)
    components.recon_strip(matches, exceptions)
    left, right = st.columns(2, gap="medium")
    with left:
        components.revenue_expenses_chart(summary, months)
    with right:
        components.balance_chart(summary, months)
    components.vendors_chart(figures["top_5_vendors"])

with exceptions_tab:
    components.exceptions_tab(exceptions, month)

with links_tab:
    components.links_tab(matches, month)
