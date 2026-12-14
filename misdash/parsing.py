"""
Small helpers that turn text from the files into proper dates and numbers.

Every date in every file goes through the same parse_date(), so "4-Jul-26",
"2026-07-04", "04.07.2026" and "04/07/2026" all become "2026-07-04".
"""

from datetime import datetime

# The date formats we have seen. They are tried in this order.
#   %d = day, %m = month number, %b = short month name (Jul),
#   %y = 2-digit year (26), %Y = 4-digit year (2026)
# Slash dates are read as day/month (Indian style), never month/day.
DATE_FORMATS = [
    "%d.%m.%Y",   # SAP:   21.05.2026
    "%d/%m/%Y",   # bank:  04/07/2026
    "%d-%b-%y",   # Tally: 4-Jul-26
    "%d-%b-%Y",   # Tally, in case the year has 4 digits: 4-Jul-2026
    "%Y-%m-%d",   # Tally, some rows: 2026-07-04
]


def parse_date(text):
    """Turn a date written in any of the known formats into 'YYYY-MM-DD'.

    Returns None for an empty value. Raises ValueError for anything else
    we don't recognise, so a bad date is never silently guessed.
    """
    text = (text or "").strip()
    if not text:
        return None
    for date_format in DATE_FORMATS:
        try:
            return datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue  # not this format, try the next one
    raise ValueError("Unrecognised date: " + repr(text))


def parse_amount(text):
    """Turn an amount like "16,11,944.26" or "1611944.26" into 1611944.26.

    Commas (Indian or Western grouping), spaces and a rupee sign are removed.
    Returns None for an empty value. Raises ValueError if it isn't a number.
    """
    text = (text or "").strip()
    for unwanted in (",", " ", "₹", "Rs.", "Rs", "INR"):
        text = text.replace(unwanted, "")
    if not text:
        return None
    return round(float(text), 2)


def debit_credit_to_direction(money_in, money_out):
    """Given the 'money in' and 'money out' amounts of a row (one of them
    empty), return (direction, amount), for example ('in', 1611944.26).

    Raises ValueError if both or neither are filled in.
    """
    if money_in and not money_out:
        return "in", money_in
    if money_out and not money_in:
        return "out", money_out
    raise ValueError("Expected exactly one of money in / money out, got "
                     + repr(money_in) + " and " + repr(money_out))
