"""Tests for the dashboard's number formatting and login."""

import os
import sys

import pytest

pytest.importorskip("streamlit")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard"))

import auth                                                    # noqa: E402
import components                                              # noqa: E402
from formatting import change_text, initials, month_label, rupees, short_rupees  # noqa: E402

DEMO_PASSWORD = "Zenalyst@2026"


# ------------------------------------------------------------ Indian numbers

def test_rupees_indian_grouping():
    assert rupees(12345678.9) == "\u20b91,23,45,678.90"
    assert rupees(100000) == "\u20b91,00,000.00"
    assert rupees(999) == "\u20b9999.00"
    assert rupees(0) == "\u20b90.00"
    assert rupees(-19604077.61) == "-\u20b91,96,04,077.61"
    assert rupees(None) == "-"


def test_short_rupees_lakhs_and_crores():
    assert short_rupees(50834332) == "\u20b95.08 Cr"
    assert short_rupees(5900000) == "\u20b959.00 L"
    assert short_rupees(590) == "\u20b9590.00"
    assert short_rupees(-19604077.61) == "-\u20b91.96 Cr"


def test_change_text_and_month():
    assert change_text(50834332, 57558782) == ("11.7%", -1)     # down 11.7 %
    assert change_text(110, 100) == ("10.0%", 1)
    assert change_text(708.0, 708.0) == ("No change", 0)
    assert change_text(2, 1, is_count=True) == ("1", 1)
    assert change_text(590, 0) == ("\u20b9590.00", 1)          # no % from zero
    assert month_label("2026-07") == "July 2026"
    assert initials("keerthika g") == "KG" and initials("reviewer") == "RE"


def test_html_from_files_is_escaped():
    assert components.pill("<script>", "bad") == '<span class="pill pill-bad">&lt;script&gt;</span>'
    assert components.esc('A & "B"') == "A &amp; &quot;B&quot;"


# ------------------------------------------------------------ login

@pytest.fixture(autouse=True)
def demo_account(monkeypatch):
    monkeypatch.delenv("MIS_DASHBOARD_USER", raising=False)
    monkeypatch.delenv("MIS_DASHBOARD_PASSWORD_HASH", raising=False)


def test_hash_is_salted_and_checks_out():
    first, second = auth.hash_password("secret123"), auth.hash_password("secret123")
    assert first != second                         # different salt each time
    assert "secret123" not in first                # the password itself is not stored
    assert auth.verify_password("secret123", first)
    assert not auth.verify_password("secret124", first)
    assert not auth.verify_password("secret123", "not a hash")


def test_right_and_wrong_password():
    state = {}
    assert auth.try_login(state, "reviewer", "wrong")[0] is False
    assert "4 attempt(s) left" in auth.try_login({}, "reviewer", "wrong")[1]
    assert auth.try_login(state, "someone", DEMO_PASSWORD)[0] is False     # wrong user
    ok, _ = auth.try_login(state, "reviewer", DEMO_PASSWORD)
    assert ok and state["user"] == "reviewer"


def test_five_wrong_attempts_lock_for_30_seconds():
    state = {}
    for _ in range(5):
        ok, message = auth.try_login(state, "reviewer", "wrong", now=1000)
    assert not ok and "wait 30 seconds" in message
    ok, message = auth.try_login(state, "reviewer", DEMO_PASSWORD, now=1010)   # still locked
    assert not ok and "Try again in" in message
    assert auth.try_login(state, "reviewer", DEMO_PASSWORD, now=1031)[0]       # 31 s later


def test_account_from_environment(monkeypatch):
    monkeypatch.setenv("MIS_DASHBOARD_USER", "keerthika")
    monkeypatch.setenv("MIS_DASHBOARD_PASSWORD_HASH", auth.hash_password("new-password"))
    assert auth.try_login({}, "keerthika", "new-password")[0]
    assert not auth.try_login({}, "reviewer", DEMO_PASSWORD)[0]   # demo is off now
