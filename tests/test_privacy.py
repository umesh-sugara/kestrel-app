"""Contact details never leave this computer, and private life never reaches a page."""

import time
from datetime import date

import pytest

from kestrel import config, privacy, store


@pytest.mark.parametrize(
    "contact",
    [
        "+91 90000 00000",
        "+91-90000-00000",
        "9000000000",
        "090000 00000",
        "90000.00000",
        "(022) 2765 4321",
        "+91 (22) 2765-4321",
        "९०००० ०००००",
        "９０００００００００",
        "90000\u200b00000",
        "9 0 0 0 0 0 0 0 0 0",
        "90000/00000",
        "90000\u201300000",
        "90000, 00000",
        "90000:00000",
        "90000 \u00b7 00000",
        "90000    00000",
        "90000_00000",
        "900 (00) 00000",
        "k.reddy@godavari.example",
        "K_Reddy+work@mail.godavari.co.in",
        "k.reddy @ godavari.example",
        "k.reddy[at]godavari.example",
        "k.reddy (at) godavari.example",
        "90000      00000",
        "90,000,00,000",
        "9000, 0000, 00",
        "9,000,000,000",
        "9,00,00,00,000",
        "Invoice 9000000000",
        "k.reddy@  godavari.example",
        "k.reddy @ godavari . example",
        "k.reddy@godavari\u3002example",
        "k.reddy[at]godavari[dot]example",
        "k.reddy at godavari dot co dot in",
        "k.reddy at godavari.com",
        "k.reddy at mail.godavari.co.in",
        "k.reddy at godavari[dot]example",
        "k.reddy@godavari dot com",
        "k.reddy {at} godavari.example",
        "k.reddy<at>godavari.example",
        "k.reddy(@)godavari.example",
        "k.reddy @godavari .example",
        "₹90000 00000",
        "4321 8837 2210",
    ],
)
@pytest.mark.parametrize("around", ["Call {} today", "{}", "Mob{}, thanks", "order 7802 {}."])
def test_a_contact_is_found_and_removed(contact, around):
    text = around.format(contact)
    assert privacy.has_contact(text)
    cleaned = privacy.clean(text)
    assert not privacy.has_contact(cleaned)
    assert "removed]" in cleaned
    assert "00000" not in cleaned and "4321" not in cleaned and "reddy" not in cleaned.lower()


@pytest.mark.parametrize(
    "text",
    [
        "Whatsapp 6123 4567 after six",
        "WhatsApp: 612-34567",
        "Call his office on 2654 3210",
        "call her direct line: (265) 43210",
        "Tel. no. 265432",
        "Reach him at 555 26713",
        "landline 2654-3210, ask for Meena",
        "See linkedin.com/in/kreddy-77",
        "https://wa.me/6123456",
        "skype: k.reddy77",
        "His telegram id is @kreddy",
    ],
)
def test_a_short_number_or_a_name_next_to_a_contact_word_is_removed(text):
    assert privacy.has_contact(text)
    cleaned = privacy.clean(text)
    assert "removed]" in cleaned and not privacy.has_contact(cleaned)
    assert not any(part in cleaned for part in ("4567", "3210", "5432", "2671", "reddy", "wa.me"))


@pytest.mark.parametrize(
    "text",
    [
        "Late delivery, order 7731 (third late order this quarter)",
        "Orders fell from ₹42 lakh to ₹21 lakh, minus 50%",
        "Promised 2026-10-07, delivered 2026-10-19",
        "Invoice of ₹1,30,45,000 is open",
        "Meet @ 4 pm on 12/11/2026",
        "Scanned 2026-12-01 1230",
        "Late: 2026-10-07 (42 units), 2026-11-16",
        "Orders 7731, 7740, 7802 are late",
        "Orders were 142, 138, 129, 121 lakh",
        "Worth ₹12,30,45,000 today",
        "Orders were 55,00,000, 51,00,000, 54,00,000",
        "Orders 55,00,000/51,00,000 or 5,500,000-6,000,000",
        "Paid Rs 1234567.89, Rs.12345678 and ₹123456789. Thanks",
        "Total 1234567.89, tax 222222.10",
        "PO-2024-00123456 and invoice no. 4400123456 are open",
        "Qty 100000000, SKU 1234567890",
        "Late from 15-03-2024 - 16-03-2024, 10:30",
        "Late from 15.03.2024 - 16.03.2024",
        "40 units @ 2.5 lakh, 5 nos @ Rs.500",
        "Meet at noon. Dot the list",
        "Call on 14/10/2026 about order 773112",
        "Call him on 2026-10-14 at 10:30",
        "Phone order 773112 is late",
        "Orders will reach 500000 units",
        "Seal ring 250320 and fuel cell 12",
        "Call 7731, 7740 and 7802 back",
        "WhatsApp: asked for a quote. Skype call at 4 pm",
        "Met the buyer at Godavari. In two weeks we meet at Pune",
        "Stored at plant 2.5 km away, 40 units @ 2.5 lakh",
    ],
)
def test_ordinary_numbers_stay(text):
    assert not privacy.has_contact(text)
    assert privacy.clean(text) == text


@pytest.mark.parametrize(
    "price_list",
    [
        "SKF 6205 ₹450, SKF 6206 ₹520, SKF 6207 ₹1,610.50",
        "Bearing A Rs. 450/- each; bearing B Rs 520/-; valve C INR 12,400",
        "6205 at 450 per piece, 6206 at 520 per piece, seal kit at 1,200 per set",
        "Belt 340/kg\nSplice 90/pc\nMotor 18500/unit",
        "6205-2RS\t450.00\n6206-2RS\t520.00\n6207-2RS\t610.00",
        "| 6205-2RS | 450.00 |\n| 6206-2RS | 520.00 |\n| 6207-2RS | 610.00 |",
        "Belt 340 per mtr, grease 450 per bag, seal 520 apiece",
        "Belt 450.00, grease 520.00, seal 610.00",
        "Washer\t4.50\nRing\t5.20\nPin\t61.00",
        "SKF 6205 at 450 rs, SKF 6206 at 520Rs., SKF 6207 at 610 rupees",
        "SKF 6205 Rs 450\nSKF 6206 Rs. 520\nSKF 6207 rupees 610",
    ],
)
def test_the_prices_of_a_pasted_price_list_are_removed(price_list):
    cleaned = privacy.clean(f"He sent our list. {price_list}. Wants an answer by Friday.")
    assert cleaned.count("[price removed]") == config.PRICE_LIST_FROM == 3
    assert "Wants an answer by Friday" in cleaned and "He sent our list" in cleaned
    for price in ("450", "520", "610", "12,400", "1,200", "340", "90/", "18500"):
        assert price not in cleaned
    assert privacy.shown(f"List: {price_list}") == privacy.clean(f"List: {price_list}")


@pytest.mark.parametrize(
    "text",
    [
        "The invoice of ₹40,000 is open, and the credit note of ₹2,500 is missing.",
        "Deals of ₹60 lakh, ₹20 lakh, ₹8 lakh and ₹1.5 crore are open.",
        "Shafts of 25.40 mm, 30.15 mm and 45.00 mm came late.",
        "Orders 7731, 7740 and 7802 were late by 3, 5 and 9 days.",
        "On time in Q1 98.50%, Q2 91.25% and Q3 80.00%.",
        "Visits on 12.11, 14.11 and 18.11, each time at 10.30.",
        "We met.  12.11 was fine.  14.11 was not.  18.11 is open.",
        "Pipes of 1.25 inch, 1.50 inch and 2.25 inch, and a motor of 5.50 kW.",
        "Bearings 6205-2RS, 6206 2RS, 6207RS and 6208-2RS came late.",
        "Send 100 each of the 6205, 200 each of the 6206 and 50 each of the seals.",
    ],
)
def test_a_few_amounts_deals_and_sizes_are_no_price_list(text):
    assert privacy.clean(text) == text


@pytest.mark.parametrize(
    "phone",
    [
        "Rs 90000 00000",
        "rupees 90000-00000",
        "rupees 080-20000000",
        "rupees 90000  00000",
        "call 90000 00000 rs",
        "+91 90000 00000 rupees",
        "90000 00000 per piece",
    ],
)
def test_a_phone_number_next_to_a_price_word_goes_as_a_whole(phone):
    cleaned = privacy.clean(f"Seal ₹450, belt ₹520, pump ₹610, {phone}")
    assert cleaned.count("[price removed]") == 3 and cleaned.count("[phone removed]") == 1
    assert not any(letter.isdigit() for letter in cleaned)


def test_prices_that_stand_in_a_row_of_numbers_still_make_a_price_list():
    cleaned = privacy.clean("₹465; 1252/-; 90000 00000; ₹826")
    assert "465" not in cleaned and "1252" not in cleaned and "826" not in cleaned


def test_a_rupee_word_at_the_end_of_a_line_does_not_save_the_phone_number_below():
    assert privacy.clean("They pay 745 rs\n90000-00000") == "They pay 745 rs\n[phone removed]"


def test_a_very_long_text_does_not_block_the_scan():
    started = time.monotonic()
    privacy.clean("a" * 10_000)
    privacy.clean("9 a " * 2_500)
    privacy.clean("9" + " " * 10_000 + "a@" + "b." * 5_000)
    privacy.clean("1,23," * 2_000)
    privacy.clean("call on " * 2_000 + "1 " * 2_000)
    privacy.clean("a at b.c dot " * 1_000)
    privacy.clean("skype: " + "a." * 5_000 + "linkedin.com/" * 500)
    privacy.clean("₹" + "1," * 5_000 + " per" * 2_000 + "₹1 " * 3_000)
    privacy.clean("1 rs " * 2_000 + "|  1" * 2_000 + "\t" * 5_000)
    assert time.monotonic() - started < 0.5


def test_no_contact_is_left_in_any_note_or_case_of_the_data():
    for account_id in store.accounts():
        data = store.account_data(account_id, date(2026, 12, 1))
        texts = [note.body for note in data.activities] + [case.subject for case in data.cases]
        assert not any(privacy.has_contact(privacy.clean(text)) for text in texts)


@pytest.mark.parametrize(
    "text",
    [
        "He is on medical leave after surgery",
        "his WIFE is taking some calls",
        "Her father passed away",
        "Buyer is pregnant, back in May",
        "She was hospitalised last week",
        "Diagnosed with diabetes",
        "Out for his daughter's wedding",
        "Heart trouble, back next month",
        "She is in the ICU",
        "The buyer is unwell",
        "Away for health reasons",
        "His health is poor",
        "Goes to dialysis twice a week",
        "A kidney transplant is planned",
        "He had a stroke in May",
        "On leave for a personal emergency",
        "His brothers run the plant while his sons are away",
        "His family is at the hospital",
        "Mr. Reddy died in May",
    ],
)
def test_health_and_family_are_private(text):
    assert privacy.has_private_details(text)


@pytest.mark.parametrize(
    "text",
    [
        "Plant head unhappy about delivery delays",
        "Heat treatment of the kiln seal",
        "The order goes to their sister concern in Pune",
        "Happy with service. Asked for a quote on three more valve lines",
        "Parts for the person in charge",
        "Stroke length of the new cylinder is wrong",
        "Quality is at the heart of this contract",
        "Health and safety audit on Friday",
        "Orders recover after Diwali",
        "Kirloskar Brothers want a new quote",
        "Tata Sons and Mehta & Sons pay late",
        "Seals for the whole valve family",
        "Mother coil arrived with rust",
        "Hospital equipment order is late",
        "Medical gas fittings, wrong size",
        "Child part drawing is missing",
        "Their sister unit in Pune needs bearings",
        "The pump died after two days",
    ],
)
def test_ordinary_business_is_not_private(text):
    assert not privacy.has_private_details(text)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("Hygienic fittings", "Hygienic fittings"),
        ("Fittings, call 90000 00000", "Fittings, call [phone removed]"),
        ("Call him (90000 00000) today", "Call him ([phone removed]) today"),
        ("Call him (2654 3210) today", "Call him ([phone removed]) today"),
        ("Fittings (+91 90000 00000)", "Fittings ([phone removed])"),
        ("Call (90000) 00000 today", "Call [phone removed] today"),
        ("Call him on (265) 4321 today", "Call him on [phone removed] today"),
        ("Fittings after his surgery", privacy.HIDDEN),
    ],
)
def test_a_text_from_a_record_is_shown_without_private_details(text, shown):
    assert privacy.shown(text) == shown
