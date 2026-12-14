"""Tests for the TDS maths and the month helpers."""

from misdash.mis import month_end
from misdash.money import expected_cash, fully_covered, tds_amount


def test_worked_example_1_customer_tds_2_percent():
    # Brief: net 13,89,607.00 at 2% -> TDS 27,792 -> cash 16,11,944.26
    assert tds_amount(1389607.00, 0.02) == 27792
    assert expected_cash(1639736.26, 1389607.00, 0.02) == 1611944.26


def test_worked_example_3_vendor_tds_0_1_percent():
    # Brief: net 1,90,814.34 at 0.1% -> TDS 191 -> cash 2,44,051.36
    assert tds_amount(190814.34, 0.001) == 191
    assert expected_cash(244242.36, 190814.34, 0.001) == 244051.36


def test_tds_rounds_half_up():
    assert tds_amount(25.0, 0.1) == 3      # 2.5 -> 3 (Python's round() would give 2)


def test_unknown_rate_means_no_tds():
    assert expected_cash(1000.0, 800.0, None) == 1000.0


def test_fully_covered_allows_one_rupee():
    assert fully_covered(1611943.50, 1639736.26, 1389607.00, 0.02)
    assert not fully_covered(1600000.00, 1639736.26, 1389607.00, 0.02)


def test_month_end():
    assert month_end("2026-07") == "2026-07-31"
    assert month_end("2026-09") == "2026-09-30"
    assert month_end("2028-02") == "2028-02-29"   # leap year
