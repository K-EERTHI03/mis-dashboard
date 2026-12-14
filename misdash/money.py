"""
Money helpers shared by matching and MIS.

TDS (tax deducted at source): the payer keeps a share of the NET amount and
pays it to the government, so the cash that moves is:

    cash = gross - TDS,   where TDS = rate x net, rounded to the rupee

Example (brief, worked example 1): net 13,89,607.00, rate 2%
    TDS  = 27,792.14 -> 27,792
    cash = 16,39,736.26 - 27,792 = 16,11,944.26
"""

import math

from misdash import settings


def tds_amount(net, rate):
    """TDS in whole rupees. We round half up (27,792.50 -> 27,793), the way
    people do, instead of Python's round(), which rounds 0.5 to the even number."""
    return float(math.floor(net * rate + 0.5))


def expected_cash(gross, net, rate):
    """Cash we expect to move for an invoice when TDS is deducted at `rate`."""
    return round(gross - tds_amount(net, rate or 0.0), 2)


def same_amount(a, b, tolerance=0.005):
    """True when two amounts are equal to the paisa (or within `tolerance`)."""
    return abs(a - b) <= tolerance


def fully_covered(covered, gross, net, rate):
    """True when the cash counted against an invoice reaches what we expect
    (gross minus TDS), allowing the Rs 1 rounding tolerance."""
    return covered >= expected_cash(gross, net, rate) - settings.TDS_AMOUNT_TOLERANCE
