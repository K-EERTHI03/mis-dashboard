"""
Finding invoice references, cheque numbers and "part payment" in free text.

Shapes of references we have seen:
  SAP:              INV-2113   SBC/897/26-27   HEH-752
  Tally narration:  "against Inv 2113"  "against Inv 2129, 2144"
                    "against bill no SBC/897/26-27, SBC/899/26-27"
                    "vide chq no 000341"  "(part payment)"
  Bank description: "INV-2113"  "INV 2103 INV 2140"  "INV2110"  "SBC-887"
                    "BTS886"  "AHS/890/26-27"  a bare "636"  "2132 PART"

Every reference is turned into one standard spelling by normalize_ref(), so
"Inv 2113", "INV2113" and "INV-2113" are all "INV-2113". Two references are
an EXACT match only if their standard spellings are equal. ref_parts() gives
the (prefix, number) of a reference, used to find near matches and typos.
"""

import re

# A vendor-style reference: letters, then / or -, then digits, then an
# optional financial year (/26-27). Example: SBC/897/26-27 or HEH-752.
VENDOR_REF = r"[A-Z]{2,6}[/-]\d{2,5}(?:/\d{2}-\d{2})?"


def normalize_ref(text):
    """Standard spelling of a reference: capitals, no spaces, and customer
    invoices always as INV-<number>."""
    text = re.sub(r"\s+", "", (text or "").upper())
    match = re.fullmatch(r"INV[-/]?(\d+)", text)
    if match:
        return "INV-" + match.group(1)
    return text


def ref_parts(ref):
    """('SBC', '897') for 'SBC/897/26-27'; ('', '636') for a bare '636'."""
    match = re.match(r"([A-Z]*)[/\- ]?(\d+)", normalize_ref(ref))
    return (match.group(1), match.group(2)) if match else ("", "")


# ------------------------------------------------------------ Tally narration

def narration_refs(narration):
    """All invoice references written in a Tally narration, in standard spelling.

    "against Inv 2129, 2144"            -> ["INV-2129", "INV-2144"]
    "against bill no SBC/897/26-27"     -> ["SBC/897/26-27"]
    "bill no MSW/744/26-27, MSW/749/26-27" -> both
    """
    text = narration or ""
    refs = []
    # "Inv 2129, 2144": the word Inv followed by a list of numbers
    for match in re.finditer(r"\bInv\.?\s*((?:\d+\s*,\s*)*\d+)", text, re.IGNORECASE):
        refs += ["INV-" + number for number in re.findall(r"\d+", match.group(1))]
    # "bill no A, B": a list of vendor-style references
    for match in re.finditer(r"\bbill\s+no\.?\s*((?:" + VENDOR_REF + r"\s*,?\s*)+)",
                             text, re.IGNORECASE):
        refs += [normalize_ref(ref) for ref in re.findall(VENDOR_REF, match.group(1).upper())]
    return refs


def narration_cheque_no(narration):
    """'vide chq no 000341' -> '000341' (or None)."""
    match = re.search(r"\bch(?:e)?q(?:ue)?\.?\s*no\.?\s*(\d+)", narration or "", re.IGNORECASE)
    return match.group(1) if match else None


def says_part_payment(text):
    """True for '(part payment)' in Tally or 'PART' at the bank."""
    return bool(re.search(r"\bpart\b", text or "", re.IGNORECASE))


# ---------------------------------------------------------- bank description

# How a bank description starts, and what follows it.
#   RTGS CR-KARB0626117-<name and references>      (transfer in / out)
#   CHQ PAID-000341-<name>  or  CLG CR-605730-<name>  (cheque out / in)
TRANSFER = re.compile(r"^(?:RTGS|NEFT|IMPS)\s+(?:CR|DR)-[A-Z]{4}0[A-Z0-9]{6}-(.*)$")
CHEQUE = re.compile(r"^(?:CHQ PAID|CLG CR)-(\d+)-(.*)$")

# Bank names are cut to this many characters; references come after.
BANK_NAME_LENGTH = 22


def split_bank_description(description):
    """Split a bank description into (counterparty name, reference text, cheque no).

    'RTGS CR-KARB0626117-KANCHI EDUCATIONAL SOC INV-2113'
        -> ('KANCHI EDUCATIONAL SOC', 'INV-2113', None)
    'CHQ PAID-000341-SAI KRUPA EARTHWORKS' -> ('SAI KRUPA EARTHWORKS', '', '000341')
    Lines of other kinds (charges, tax, salary...) give ('', '', None).
    """
    text = (description or "").strip()
    cheque_no = None
    match = TRANSFER.match(text)
    if match:
        tail = match.group(1)
    else:
        match = CHEQUE.match(text)
        if not match:
            return "", "", None
        cheque_no, tail = match.group(1), match.group(2)

    # The name is at most 22 characters. A shorter name can be followed
    # straight away by references ("BALAJI CEMENTS SBC-887"), so from the
    # first 22 characters we keep only the words that have no digits and
    # aren't reference words.
    head, rest = tail[:BANK_NAME_LENGTH], tail[BANK_NAME_LENGTH:]
    words = head.split()
    name_length = 0
    while (name_length < len(words) and not re.search(r"\d", words[name_length])
           and words[name_length] not in ("INV", "PART")):
        name_length += 1
    name = " ".join(words[:name_length])
    reference_text = (" ".join(words[name_length:]) + " " + rest).strip()
    return name, reference_text, cheque_no


def bank_refs(reference_text):
    """References in the part of a bank description after the name.

    'INV 2103 INV 2140' -> ['INV-2103', 'INV-2140']
    'SBC-887' -> ['SBC-887'];  'BTS886 BTS889' -> ['BTS-886', 'BTS-889']
    'AHS/890/26-27' -> ['AHS/890/26-27'];  '636' -> ['636'];  '2132 PART' -> ['2132']
    """
    text = (reference_text or "").upper()
    refs = []
    # full vendor references first, then remove them so their digits aren't read twice
    for ref in re.findall(r"[A-Z]{2,6}/\d{2,5}/\d{2}-\d{2}", text):
        refs.append(ref)
    text = re.sub(r"[A-Z]{2,6}/\d{2,5}/\d{2}-\d{2}", " ", text)
    for prefix, number in re.findall(r"\b([A-Z]{2,6})?[\s/-]?(\d{3,5})\b", text):
        prefix = prefix.strip()
        if prefix == "INV":
            refs.append("INV-" + number)
        elif prefix:
            refs.append(prefix + "-" + number)
        else:
            refs.append(number)
    return refs
