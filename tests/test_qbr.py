"""The reports: Excel files from the same tables as the page, and none of our own view in a client's one."""

import io
import re
import zipfile
from datetime import date

import pytest
from openpyxl import load_workbook

from kestrel import access, config, qbr, scan, store
from kestrel.schema import Band, Brief, BriefPoint, Case, DeliveryReport, EmailDraft, QbrCustomer, Signal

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


@pytest.mark.parametrize("make", [qbr.for_client, qbr.for_us, qbr.for_deliveries])
def test_nobody_gets_the_file_of_a_client_they_may_not_see(make):
    for user_id, account_id in (("shah", "godavari"), ("kapoor", "godavari"), ("nair", "deccan")):
        with pytest.raises(access.AccessDenied):
            make(user_id, account_id)


@pytest.mark.parametrize("make", [qbr.for_client, qbr.for_us, qbr.for_deliveries])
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


# --- The delivery performance report ---


def test_the_delivery_report_counts_what_was_late_quarter_by_quarter():
    report = qbr.for_deliveries("shah", "deccan")
    shown = rows(report, "Performance")
    assert ["On time", "2 of 7"] in shown
    assert ["Late", 5] in shown
    assert ["Days late on average, when late", 8] in shown
    assert ["Longest delay in days", 12] in shown
    assert ["Q1", 1, 1, 0, 0] in shown
    assert ["Q4", 4, 0, 4, 12] in shown
    assert len([row for row in rows(report, "Deliveries") if row and isinstance(row[-1], int)]) == 7


def test_the_delivery_report_names_the_cases_about_late_deliveries_only():
    shown = " ".join(cells(qbr.for_deliveries("shah", "deccan")))
    assert "order 7731" in shown and "order 7802" in shown
    assert "Invoice dispute" not in shown and "Request for" not in shown


def test_the_delivery_report_knows_that_the_client_asked_for_it(monkeypatch):
    assert qbr.for_deliveries("shah", "deccan").asked_on == date(2026, 11, 26)
    assert qbr.for_deliveries("shah", "narmada").asked_on is None
    with_cases(monkeypatch, ("Request for delivery performance report", date(2026, 11, 26), TODAY))
    assert qbr.for_deliveries("shah", "deccan").asked_on is None  # answered


def test_a_delivery_before_the_first_or_after_the_last_quarter(monkeypatch):
    real = store.account_data

    def with_deliveries(*of):
        data = real(*of)
        one = data.deliveries[0]
        days = (date(2025, 6, 1), date(2025, 12, 5), date(2026, 12, 1))
        moved = [one.model_copy(update={"promised_on": day, "delivered_on": day}) for day in days]
        return data.model_copy(update={"deliveries": tuple(moved)})

    monkeypatch.setattr(store, "account_data", with_deliveries)
    quarters = qbr.for_deliveries("shah", "deccan").quarters
    assert [(one.name, len(one.deliveries)) for one in quarters] == [
        ("Q1", 1),
        ("Q2", 0),
        ("Q3", 0),
        ("Q4", 0),
        ("After Q4", 1),
    ]


def test_the_delivery_report_has_nothing_of_our_own_view(scanned):
    store.save_scan(poisoned(scanned, "deccan"))
    inside = " ".join(cells(qbr.for_deliveries("shah", "deccan"))).lower()
    for word in ("surgery", "danger", "score", "health", "second supplier", "internal", "annual contract"):
        assert word not in inside
    assert not {"score", "band", "signals", "brief", "open_deals"} & set(DeliveryReport.model_fields)


def test_a_client_without_deliveries_or_orders_still_gets_a_delivery_report(monkeypatch):
    empty = store.account_data("deccan", TODAY).model_copy(update={"orders": (), "deliveries": ()})
    monkeypatch.setattr(store, "account_data", lambda *of: empty)
    assert "No deliveries in this time" in " ".join(cells(qbr.for_deliveries("shah", "deccan")))


# --- One file with all clients of a user ---


@pytest.mark.parametrize("user_id", ["shah", "kapoor", "menon", "admin"])
def test_the_file_of_all_clients_has_the_own_clients_only_with_the_most_urgent_first(user_id):
    own = [client.name for client in access.list_clients(user_id)]
    names = [account.name for account in store.accounts().values()]
    review = qbr.for_all(user_id)
    assert [row[0] for row in rows(review, "Clients") if row and row[0] in names] == own
    inside = " ".join(cells(review))
    assert [name for name in names if name in inside and name not in own] == []
    assert qbr.WARNING in inside and qbr.file_name(review).startswith("INTERNAL ")


def test_the_file_of_all_clients_puts_deals_with_a_past_close_date_first():
    shown = rows(qbr.for_all("menon"), "Open deals")
    days = [row[5] for row in shown if len(row) == 7 and isinstance(row[5], int)]
    assert days == [62, 31, 1, 0, 0]
    note = shown[-1][0]
    assert "3 of 5 open deals" in note and "₹120 lakh of ₹143 lakh" in note


def test_the_file_of_all_clients_says_how_orders_stand_against_the_own_average():
    [deccan] = [row for row in rows(qbr.for_all("menon"), "Clients") if row and "Deccan" in str(row[0])]
    assert deccan[2:7] == ["Danger", 10, 21, "-42%", 5]


def test_the_file_of_all_clients_works_without_a_score_a_deal_or_a_client(monkeypatch, scanned):
    store.save_scan(scanned.model_copy(update={"results": ()}))
    assert "Not scored" in " ".join(cells(qbr.for_all("shah")))
    monkeypatch.setattr(access, "list_clients", lambda user_id: [])
    assert "No clients" in " ".join(cells(qbr.for_all("shah")))


def test_every_file_name_is_safe_and_different():
    made = (qbr.for_client, qbr.for_us, qbr.for_deliveries)
    names = [qbr.file_name(make("shah", "deccan")) for make in made] + [qbr.file_name(qbr.for_all("shah"))]
    assert len(set(names)) == 4
    assert all(re.fullmatch(r"[\w ()-]+\.xlsx", name) for name in names)
