"""Tests for reading references and matching party names."""

import pytest

from misdash.parties import best_party_by_name, category_of, name_similarity
from misdash.references import (bank_refs, narration_cheque_no, narration_refs,
                                normalize_ref, ref_parts, says_part_payment,
                                split_bank_description)


# ------------------------------------------------------------- references

def test_normalize_ref():
    assert normalize_ref("Inv 2113") == "INV-2113"
    assert normalize_ref("INV2113") == "INV-2113"
    assert normalize_ref("sbc/897/26-27") == "SBC/897/26-27"


def test_ref_parts():
    assert ref_parts("SBC/897/26-27") == ("SBC", "897")
    assert ref_parts("HEH-752") == ("HEH", "752")
    assert ref_parts("636") == ("", "636")


@pytest.mark.parametrize("narration, expected", [
    ("Recd from Kanchi Edu Society against Inv 2113, TDS deducted", ["INV-2113"]),
    ("Recd from X against Inv 2129, 2144, TDS deducted", ["INV-2129", "INV-2144"]),
    ("Being payment to X against bill no SBC/897/26-27", ["SBC/897/26-27"]),
    ("Being payment to X against bill no MSW/744/26-27, MSW/749/26-27 vide chq no 000354",
     ["MSW/744/26-27", "MSW/749/26-27"]),
    ("Being payment to X against bill no HEH-752", ["HEH-752"]),
    ("Recd from X towards RA bill, TDS deducted", []),
    ("Being payment to X", []),
])
def test_narration_refs(narration, expected):
    assert narration_refs(narration) == expected


def test_cheque_and_part_payment():
    assert narration_cheque_no("Being payment to X vide chq no 000341") == "000341"
    assert narration_cheque_no("Being payment to X") is None
    assert says_part_payment("against Inv 2122 (part payment), TDS deducted")
    assert says_part_payment("2132 PART")
    assert not says_part_payment("Being payment to Kaveri RMC")


@pytest.mark.parametrize("description, expected", [
    ("RTGS CR-KARB0626117-KANCHI EDUCATIONAL SOC INV-2113",
     ("KANCHI EDUCATIONAL SOC", "INV-2113", None)),
    ("NEFT DR-HDFC0966203-BALAJI CEMENTS SBC-887", ("BALAJI CEMENTS", "SBC-887", None)),
    ("RTGS CR-BARB0629091-NILGIRI REALTY PRIVATE 2112 INV2110",
     ("NILGIRI REALTY PRIVATE", "2112 INV2110", None)),
    ("CHQ PAID-000341-SAI KRUPA EARTHWORKS", ("SAI KRUPA EARTHWORKS", "", "000341")),
    ("CLG CR-605730-BRAHMAPUTRA WAREHOUSIN", ("BRAHMAPUTRA WAREHOUSIN", "", "605730")),
    ("SMS ALERT CHGS JUL26", ("", "", None)),
])
def test_split_bank_description(description, expected):
    assert split_bank_description(description) == expected


@pytest.mark.parametrize("text, expected", [
    ("INV 2103 INV 2140", ["INV-2103", "INV-2140"]),
    ("2112 INV2110", ["2112", "INV-2110"]),
    ("BTS886 BTS889", ["BTS-886", "BTS-889"]),
    ("MBB/870/26-27 874", ["MBB/870/26-27", "874"]),
    ("2132 PART", ["2132"]),
    ("", []),
])
def test_bank_refs(text, expected):
    assert bank_refs(text) == expected


# ---------------------------------------------------------------- names

@pytest.mark.parametrize("alias, sap_name", [
    ("Balaji Cements (Sri)", "Sri Balaji Cements Pvt Ltd"),
    ("BALAJI CEMENTS", "Sri Balaji Cements Pvt Ltd"),
    ("Kanchi Edu Society", "Kanchi Educational Society"),
    ("KANCHI EDUCATIONAL SOC", "Kanchi Educational Society"),
    ("Kaveri RMC Pvt Ltd", "Kaveri Ready Mix Concrete Pvt Ltd"),        # initials
    ("Mahanadi Residency OA", "Mahanadi Residency Owners Association"),  # initials
    ("Saikrupa Earth Works", "Sai Krupa Earthworks"),                    # glued words
    ("Nandi Road Lines", "Nandi Roadlines"),
    ("Greenleaf Labs", "GreenLeaf Testing Laboratories"),
])
def test_names_that_should_match(alias, sap_name):
    assert name_similarity(alias, sap_name) >= 0.6


def test_look_alike_names_are_not_guessed():
    parties = {"C1": ["Deccan Logistics Parks Pvt Ltd"], "V1": ["Deccan Paints & Coatings"]}
    assert best_party_by_name("Deccan Paints", parties)[0] == "V1"
    assert best_party_by_name("Deccan", parties)[0] is None   # equally like both


@pytest.mark.parametrize("text, expected", [
    ("Salaries Payable", "salary"),
    ("BULK SAL UPLOAD JUL26 HDFC", "salary"),
    ("RTGS CHGS INCL GST 89356459", "bank_charges"),   # charge, not GST
    ("GST PMT CPIN 62512932379464", "gst"),
    ("TDS Payable", "tds"),
    ("Rent - Indiranagar Office", "rent"),
    ("NEFT DR-IOBA0350963-RAGHAVENDRA SCAFFOLDIN RSR514", None),   # not RENT
    ("Raghavendra Scaffolding Rentals", None),
    ("ECS DR-HDFC BANK LOAN 84471203", "loan"),
    ("SWEEP FD INT CR JUL26 A/C 50300099187", "interest"),
    ("Balaji Cements (Sri)", None),
])
def test_categories(text, expected):
    assert category_of(text) == expected
