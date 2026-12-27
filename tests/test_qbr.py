"""The quarterly review: two files from the same tables, and nothing of our own view in the client's one."""

import io
import re
import zipfile
from datetime import date

import pytest
from openpyxl import load_workbook

from kestrel import access, config, qbr, scan, store
from kestrel.schema import Band, Brief, BriefPoint, Case, EmailDraft, QbrCustomer, Signal

TODAY = date(2026, 12, 1)


@pytest.fixture(autouse=True)
def scanned():
    return scan.run(TODAY)


def cells(review):
    """Every value in every sheet of the Excel file, as text."""
    book = load_workbook(io.BytesIO(qbr.workbook(review)))
    return [str(cell.value) for sheet in book for row in sheet.iter_rows() for cell in row if cell.value]


def rows(review, sheet_name):
    book = load_workbook(io.BytesIO(qbr.workbook(review)))
    return [
        [cell for cell in row if cell is not None] for row in book[sheet_name].iter_rows(values_only=True)
    ]


def with_cases(monkeypatch, *cases):
    """Deccan with these cases only, each one given as (subject, opened, closed)."""
    given = [
        Case(
            origin="synthetic",
            case_id=f"c{number}",
            account_id="deccan",
            subject=subject,
            opened_on=opened_on,
            closed_on=closed_on,
        )
        for number, (subject, opened_on, closed_on) in enumerate(cases)
    ]
    real = store.account_data
    monkeypatch.setattr(
        store, "account_data", lambda *of: real(*of).model_copy(update={"cases": tuple(given)})
    )


# --- What the client gets ---


def test_the_client_file_shows_the_quarter_in_numbers():
    glance = rows(qbr.for_client("shah", "deccan"), "Review")
    assert ["Orders, ₹ lakh", 21] in glance
    assert ["Orders in the quarter before, ₹ lakh", 29] in glance
    assert ["Deliveries on time", "0 of 4"] in glance
    assert ["Open support cases", 5] in glance


def test_the_client_file_has_every_order_delivery_and_case_behind_the_numbers():
    review = qbr.for_client("shah", "deccan")
    assert [row[-1] for row in rows(review, "Orders")[-4:]] == [42, 38, 29, 21]
    late = [row[-1] for row in rows(review, "Deliveries") if row and isinstance(row[-1], int)]
    assert late == [7, 9, 12, 9]
    subjects = " ".join(cells(review))
    assert all(case.subject in subjects for case in store.account_data("deccan", TODAY).cases)


def test_the_next_steps_for_the_client_come_from_the_records():
    steps = " ".join(qbr.for_client("shah", "deccan").next_steps)
    assert "4 late deliveries" in steps and "5 open support cases" in steps
    assert qbr.for_client("nair", "malabar").next_steps[-1].endswith("31 January 2027")
    assert len(qbr.for_client("shah", "narmada").next_steps) == 1


def test_only_cases_of_this_quarter_and_open_ones_are_in_the_review(monkeypatch):
    with_cases(
        monkeypatch,
        ("Old and still open", date(2026, 3, 1), None),
        ("Closed last quarter", date(2026, 3, 1), date(2026, 8, 31)),
        ("Closed this quarter", date(2026, 8, 1), date(2026, 9, 1)),
    )
    review = qbr.for_client("shah", "deccan")
    assert [case.subject for case in review.cases] == ["Old and still open", "Closed this quarter"]
    assert ["Open support cases", 1] in rows(review, "Review")


def test_our_file_does_not_say_nothing_was_said_when_ai_did_not_read(fake_ai):
    before = " ".join(cells(qbr.for_us("shah", "deccan")))
    assert "AI did not read" in before and "found nothing" not in before
    fake_ai.by_step(signal={"signals": []}, writer={"points": []})
    scan.run(TODAY)
    assert "found nothing to report" in " ".join(cells(qbr.for_us("shah", "deccan")))


# --- Test 6 of the plan: nothing of our own view, and nothing private ---


def poisoned(done, account_id):
    """The scan with a brief, a signal and an email that must never reach the client."""
    signal = Signal(
        kind="second_supplier",
        source_id="note_deccan_1",
        quote="evaluating a second supplier",
        has_personal_details=False,
        account_id=account_id,
        source_kind="call",
        seen_on=TODAY,
    )
    brief = Brief(
        points=[BriefPoint(section="risk", text="In danger since his surgery", evidence_ids=["deccan"])],
        email=EmailDraft(subject="After your surgery", body="Your score is in danger"),
    )
    results = [
        result.model_copy(update={"signals": (signal,), "brief": brief})
        if result.account_id == account_id
        else result
        for result in done.results
    ]
    return done.model_copy(update={"results": tuple(results)})


def test_the_client_file_never_holds_our_view_or_private_details(scanned):
    store.save_scan(poisoned(scanned, "deccan"))
    data = qbr.workbook(qbr.for_client("shah", "deccan"))
    with zipfile.ZipFile(io.BytesIO(data)) as parts:  # also the parts of the file that Excel does not show
        inside = " ".join(parts.read(name).decode("utf-8", "ignore") for name in parts.namelist()).lower()
    words = ["surgery", "danger", "second supplier", "signal", "internal", "bearing kits annual contract"]
    words += [name.lower() for name in config.SIGNAL_NAMES.values()]
    words += [config.BAND_NAMES[band].lower() for band in Band if band is not Band.GOOD]
    assert [word for word in words if word in inside] == []
    assert not re.search(r"\b(score|health|churn|good)\b", inside)
    assert "danger" in " ".join(cells(qbr.for_us("shah", "deccan"))).lower()


def test_the_record_for_the_client_has_no_field_for_our_view():
    forbidden = {"score", "band", "signals", "brief", "open_deals", "points", "result"}
    assert not forbidden & set(QbrCustomer.model_fields)


def test_a_private_word_or_a_phone_number_in_a_case_is_hidden(monkeypatch):
    with_cases(
        monkeypatch,
        ("Buyer in hospital, call later", TODAY, None),
        ("Wrong size, call +91 90000 00000", TODAY, None),
    )
    for review in (qbr.for_client("shah", "deccan"), qbr.for_us("shah", "deccan")):
        shown = " ".join(cells(review))
        assert "hospital" not in shown and "90000" not in shown
        assert "Wrong size" in shown


# --- What we keep ---


def test_the_internal_file_says_so_and_has_the_reasons(scanned):
    store.save_scan(poisoned(scanned, "deccan"))
    review = qbr.for_us("shah", "deccan")
    shown = " ".join(cells(review))
    assert "Kestrel internal. Do not send to the client." in shown
    for words in ("Danger", "42% below own average", "evaluating a second supplier", "since his surgery"):
        assert words in shown
    assert "Bearing kits annual contract" in shown and "Late delivery, order 7802" in shown
    assert "INTERNAL" in qbr.file_name(review)
    assert "INTERNAL" not in qbr.file_name(qbr.for_client("shah", "deccan"))


def test_the_internal_file_works_for_a_client_that_was_not_scored(scanned):
    store.save_scan(scanned.model_copy(update={"results": scanned.results[1:]}))
    assert "Not scored" in " ".join(cells(qbr.for_us("shah", "deccan")))


# --- Who may have it ---


@pytest.mark.parametrize("make", [qbr.for_client, qbr.for_us])
def test_nobody_gets_the_file_of_a_client_they_may_not_see(make):
    for user_id, account_id in (("shah", "godavari"), ("kapoor", "godavari"), ("nair", "deccan")):
        with pytest.raises(access.AccessDenied):
            make(user_id, account_id)


@pytest.mark.parametrize("make", [qbr.for_client, qbr.for_us])
def test_an_admin_gets_the_same_files_as_the_rep(make):
    assert cells(make("admin", "deccan")) == cells(make("shah", "deccan"))


# --- The file itself ---


def test_text_from_the_data_cannot_become_a_formula(monkeypatch):
    with_cases(monkeypatch, ('=HYPERLINK("http://bad.example","Open")', TODAY, None))
    book = load_workbook(io.BytesIO(qbr.workbook(qbr.for_client("shah", "deccan"))))
    kinds = {cell.data_type for sheet in book for row in sheet.iter_rows() for cell in row}
    assert "f" not in kinds


def test_a_character_that_excel_refuses_does_not_stop_the_file(monkeypatch):
    with_cases(monkeypatch, ("Wrong\x0b size", TODAY, None))
    assert "Wrong size" in cells(qbr.for_client("shah", "deccan"))


def test_dates_and_numbers_are_real_ones_not_text():
    first = rows(qbr.for_client("shah", "deccan"), "Orders")[-1]
    assert first[1].date() == date(2026, 11, 30)
    assert first[2] == 21


def test_a_client_without_any_record_still_gets_a_file(monkeypatch):
    empty = store.account_data("deccan", TODAY).model_copy(
        update={"orders": (), "deliveries": (), "cases": (), "opportunities": ()}
    )
    monkeypatch.setattr(store, "account_data", lambda *of: empty)
    shown = " ".join(cells(qbr.for_client("shah", "deccan")))
    assert "No orders yet" in shown and "No deliveries in this quarter" in shown


def test_the_file_name_is_safe(monkeypatch):
    accounts = store.accounts()
    accounts["deccan"] = accounts["deccan"].model_copy(update={"name": 'Deccan / Steel: "Fab" ..\\x'})
    monkeypatch.setattr(store, "accounts", lambda: accounts)
    assert re.fullmatch(r"[\w ()-]+\.xlsx", qbr.file_name(qbr.for_client("shah", "deccan")))
