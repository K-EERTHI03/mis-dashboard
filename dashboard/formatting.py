"""
Number and date formatting for the dashboard (no Streamlit here, so it is
easy to test).

Indian style: the last 3 digits, then groups of 2.
    12345678.9  ->  ₹1,23,45,678.90
Short style, for big numbers on cards and axes:
1 lakh (L) = 1,00,000 and 1 crore (Cr) = 1,00,00,000.
    50834332    ->  ₹5.08 Cr
"""

from datetime import date

RUPEE = "₹"          # the ₹ sign
LAKH = 100_000
CRORE = 10_000_000

# A Vega expression (Altair charts run it in the browser) that writes the
# axis numbers as "₹4.5 Cr" / "₹60 L" instead of "45,000,000".
AXIS_LAKH_CRORE = (
    "abs(datum.value) >= 10000000 ? '₹' + format(datum.value / 10000000, '.1f') + ' Cr'"
    " : abs(datum.value) >= 100000 ? '₹' + format(datum.value / 100000, '.0f') + ' L'"
    " : '₹' + format(datum.value, ',.0f')"
)


def rupees(value):
    """12345678.9 -> '₹1,23,45,678.90'.   None -> '-'."""
    if value is None:
        return "-"
    sign = "-" if value < 0 else ""
    whole, paise = ("%.2f" % abs(value)).split(".")
    last3, rest = whole[-3:], whole[:-3]
    groups = []
    while len(rest) > 2:                 # take 2 digits at a time from the right
        groups.insert(0, rest[-2:])
        rest = rest[:-2]
    if rest:
        groups.insert(0, rest)
    return "%s%s%s.%s" % (sign, RUPEE, ",".join(groups + [last3]), paise)


def short_rupees(value):
    """50834332 -> '₹5.08 Cr',  5900000 -> '₹59.00 L',  590 -> '₹590.00'."""
    if value is None:
        return "-"
    sign = "-" if value < 0 else ""
    size = abs(value)
    if size >= CRORE:
        return "%s%s%.2f Cr" % (sign, RUPEE, size / CRORE)
    if size >= LAKH:
        return "%s%s%.2f L" % (sign, RUPEE, size / LAKH)
    return sign + rupees(size)


def change_text(value, previous, is_count=False):
    """
    The 'vs previous month' text and its direction.
    Returns (text, direction) with direction +1 (up), -1 (down) or 0.
        50834332 vs 57558782   -> ('11.7%', -1)
        2 vs 1 (a count)       -> ('1', +1)
        0 vs 0                 -> ('No change', 0)
    """
    change = value - previous
    if abs(change) < 0.005:
        return "No change", 0
    direction = 1 if change > 0 else -1
    if is_count:
        return "%d" % abs(change), direction
    if previous == 0:                    # no percentage from zero: show the amount
        return short_rupees(abs(change)), direction
    return "%.1f%%" % (abs(change) / abs(previous) * 100), direction


def month_label(month):
    """'2026-07' -> 'July 2026'."""
    year, number = month.split("-")
    return date(int(year), int(number), 1).strftime("%B %Y")


def short_month_label(month):
    """'2026-07' -> 'Jul 2026' (for small spaces)."""
    year, number = month.split("-")
    return date(int(year), int(number), 1).strftime("%b %Y")


def initials(name):
    """'keerthika g' -> 'KG', 'reviewer' -> 'RE'."""
    words = name.split()
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return name[:2].upper()
