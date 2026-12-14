"""The dashboard must ask for a login, then show exactly the numbers in the
output files.

Runs the Streamlit page without a browser (Streamlit's AppTest), on the
output of a small made-up run. Skipped if Streamlit isn't installed.
"""

import json
import os
import re
import sys

import pytest

from misdash.pipeline import run_pipeline
from tests.test_matching import BANK, SAP, TALLY, write

testing = pytest.importorskip("streamlit.testing.v1")

DASHBOARD = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard")
APP = os.path.join(DASHBOARD, "app.py")
sys.path.insert(0, DASHBOARD)
from formatting import rupees, short_rupees  # noqa: E402

# One KPI card in the page's HTML: its key, big value and full value.
KPI_CARD = re.compile(r'data-kpi="(\w+)".*?class="kpi-value">([^<]*)<.*?class="kpi-full">([^<]*)<')


@pytest.fixture
def output(tmp_path, monkeypatch):
    """Run the pipeline on the made-up data; point the dashboard at it."""
    data, out = str(tmp_path / "in"), str(tmp_path / "out")
    os.makedirs(data)
    write(data, "sap_invoices.csv", SAP)
    write(data, "tally_vouchers.csv", TALLY)
    write(data, "bank_statement.csv", BANK)
    run_pipeline(data, out)
    monkeypatch.setenv("MIS_OUTPUT", out)
    monkeypatch.delenv("MIS_DASHBOARD_USER", raising=False)
    monkeypatch.delenv("MIS_DASHBOARD_PASSWORD_HASH", raising=False)
    return out


def page_html(app):
    """All the HTML the page drew with st.markdown, as one string."""
    return "".join(block.value for block in app.markdown)


def sign_in(app, username, password):
    app.text_input[0].input(username)
    app.text_input[1].input(password)
    app.button[0].click()            # the "Sign in" button
    return app.run()


def test_login_page_comes_first(output):
    app = testing.AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert "Welcome back" in page_html(app)
    assert "data-kpi=" not in page_html(app)                 # no figures before signing in
    app = sign_in(app, "reviewer", "wrong password")
    assert "Wrong username or password" in page_html(app)    # the error alert
    assert "data-kpi=" not in page_html(app)


def test_every_kpi_shown_equals_the_file(output):
    with open(os.path.join(output, "mis_summary.json"), encoding="utf-8") as handle:
        july = json.load(handle)["2026-07"]

    app = sign_in(testing.AppTest.from_file(APP, default_timeout=60).run(), "reviewer", "Zenalyst@2026")
    assert not app.exception

    cards = {key: (big, full) for key, big, full in KPI_CARD.findall(page_html(app))}
    assert len(cards) == 8
    for key, (big, full) in cards.items():
        value = july[key]
        if key == "unreconciled_count":
            assert big == str(value)
        else:
            assert full == rupees(value), key            # the exact amount, to the paisa
            assert big == short_rupees(value), key
    assert cards["revenue"][1] == "₹1,00,000.00"     # = 100000.0 in the file

    assert app.sidebar.selectbox[0].value == "2026-07"    # the month filter
    assert "reviewer" in page_html(app)                   # the account box
    assert [tab.label for tab in app.tabs] == ["Overview", "Exceptions (2)", "Reconciliation links (6)"]

    app.sidebar.button[0].click().run()                   # log out
    assert "data-kpi=" not in page_html(app)
    assert "Welcome back" in page_html(app)


def test_missing_output_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MIS_OUTPUT", str(tmp_path / "nothing here"))
    app = testing.AppTest.from_file(APP, default_timeout=60)
    app.session_state["user"] = "reviewer"                # already signed in
    app.run()
    assert not app.exception
    assert "Run the pipeline first" in page_html(app)
    assert "data-kpi=" not in page_html(app)
