"""Tests for the date and amount helpers. Run with:  python -m pytest"""

import pytest

from misdash.parsing import debit_credit_to_direction, parse_amount, parse_date


@pytest.mark.parametrize("text", [
    "04.07.2026",   # SAP
    "04/07/2026",   # bank
    "4-Jul-26",     # Tally
    "04-Jul-26",
    "4-Jul-2026",
    "2026-07-04",   # Tally, other style
    " 4-Jul-26 ",   # stray spaces
])
def test_every_date_format_gives_the_same_day(text):
    assert parse_date(text) == "2026-07-04"


def test_slash_dates_are_day_first():
    # 03/07/2026 is 3 July, not 7 March
    assert parse_date("03/07/2026") == "2026-07-03"


def test_empty_date_is_none():
    assert parse_date("") is None
    assert parse_date(None) is None


def test_unknown_date_is_an_error_not_a_guess():
    with pytest.raises(ValueError):
        parse_date("July 4th")


@pytest.mark.parametrize("text, expected", [
    ("16,11,944.26", 1611944.26),   # Indian grouping
    ("1,611,944.26", 1611944.26),   # Western grouping
    ("1611944.26", 1611944.26),
    ("29.50", 29.5),
    ("₹ 2,377.70", 2377.7),    # rupee sign
])
def test_amounts(text, expected):
    assert parse_amount(text) == expected


def test_empty_amount_is_none():
    assert parse_amount("") is None
    assert parse_amount("  ") is None


def test_bad_amount_is_an_error():
    with pytest.raises(ValueError):
        parse_amount("abc")


def test_direction():
    assert debit_credit_to_direction(100.0, None) == ("in", 100.0)
    assert debit_credit_to_direction(None, 50.0) == ("out", 50.0)
    with pytest.raises(ValueError):
        debit_credit_to_direction(100.0, 50.0)
    with pytest.raises(ValueError):
        debit_credit_to_direction(None, None)
