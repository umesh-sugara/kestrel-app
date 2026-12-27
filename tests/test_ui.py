"""The app as a user meets it: sign in, see the own clients with the most urgent on top, open one."""

import json
import re
import xml.etree.ElementTree as ElementTree
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from kestrel import access, config, qbr, scan, store
from kestrel.schema import Account, Activity, Case, Delivery, Opportunity, ScanError, Step, User
from kestrel.ui import cards, parts
from kestrel.ui.graph import drawing as draw_graph

TODAY = date(2026, 12, 1)
NAMES = {account.name for account in store.read_files()[Account]}
SHORT = {name.split()[0] for name in NAMES}


@pytest.fixture
def app():
    scan.run(TODAY)
    return start()


def start():
    return AppTest.from_file("../app.py", default_timeout=20).run()


def sign_in(app, user_id):
    app.selectbox[0].set_value(user_id)
    app.button[0].click()
    return app.run()


def open_client(app, account_id):
    app.switch_page(parts.CLIENT_PAGE)
    app.query_params["client"] = account_id
    return app.run()


def pieces(app):
    """The visible words of our own HTML, one text per card, row or bar."""
    texts = [element.proto.body for element in app.get("html")]
    return [
        re.sub(r"\s+", " ", re.sub(r"<style>.*?</style>|<[^>]+>", " ", text, flags=re.S)) for text in texts
    ]


def everything_shown(app):
    kinds = ("title", "subheader", "caption", "info", "warning", "markdown", "error")
    return " ".join([str(element.value) for kind in kinds for element in app.get(kind)] + pieces(app))


def listed(app):
    """The first word of every client that has a card or a row, from top to bottom."""
    texts = [text for text in pieces(app) if "Contract end" in text]
    return [next(name for name in SHORT if name in text) for text in texts]


def piece_of(app, name):
    return next(text for text in pieces(app) if name in text and "Contract end" in text)


def click(app, label):
    next(button for button in app.button if button.label == label).click()
    app.run()
    assert not app.exception


def change_account(monkeypatch, account_id, **change):
    accounts = store.accounts()
    accounts[account_id] = accounts[account_id].model_copy(update=change)
    monkeypatch.setattr(store, "accounts", lambda: accounts)


# --- Sign-in ---


def test_before_sign_in_no_client_is_shown(app):
    assert not app.exception
    assert not any(name in everything_shown(app) for name in NAMES)
    assert "mocked" in everything_shown(app).lower()


def test_a_rep_sees_only_the_own_clients(app):
    sign_in(app, "shah")
    assert not app.exception
    assert listed(app) == ["Deccan", "Narmada"]
    assert not any(name in everything_shown(app) for name in SHORT - {"Deccan", "Narmada"})


def test_a_link_to_a_client_asks_for_the_sign_in_and_then_opens_it(app):
    open_client(app, "deccan")
    assert not app.exception
    assert app.selectbox and "Deccan" not in everything_shown(app)
    sign_in(app, "shah")
    assert app.title[0].value == "Deccan Steel Fabricators"


def test_a_user_who_was_removed_has_to_sign_in_again(app):
    app.session_state["user_id"] = "left_the_company"
    app.run()
    assert not app.exception
    assert app.selectbox
    assert not any(name in everything_shown(app) for name in SHORT)


# --- The dashboard ---


def test_the_page_starts_with_what_needs_action(app):
    sign_in(app, "menon")
    assert app.title[0].value == "2 of 6 clients need action now"
    assert "₹161 lakh" in app.markdown[0].value
    assert "23% of all orders" in app.markdown[0].value


def test_the_client_that_lost_the_most_money_comes_first(app):
    sign_in(app, "menon")
    assert listed(app) == ["Deccan", "Godavari", "Narmada", "Thar", "Malabar", "Konark"]
    assert app.subheader[0].value == "Act on these first"


def test_a_card_says_how_bad_it_is_why_and_what_to_do(app):
    card = piece_of(sign_in(app, "menon"), "Deccan")
    for words in ("Danger", "Score 10 of 100", "−50 Orders 42% below own average", "−25 5 open cases"):
        assert words in card
    assert "−15 Deal 62 days past its close date" in card
    assert "Do next Call this week: ask why orders fell" in card


def test_every_other_client_has_its_health_in_words_and_a_next_step(app):
    sign_in(app, "menon")
    assert "Not enough data" in piece_of(app, "Narmada")
    assert "Call to hear how things are" in piece_of(app, "Narmada")
    assert "Very good" in piece_of(app, "Malabar")
    assert "Start the renewal talk" in piece_of(app, "Malabar")


def test_the_share_bar_adds_up_to_all_orders(app):
    bar = pieces(sign_in(app, "menon"))
    key = next(text for text in bar if "Danger" in text and "Very good" in text)
    assert sum(int(lakh) for lakh in re.findall(r"₹(\d+) lakh", key)) == 687
    assert "2 clients, ₹161 lakh" in key


def test_a_rep_with_healthy_clients_is_told_so(app):
    sign_in(app, "das")
    assert app.title[0].value == "No client needs action now"
    assert listed(app) == ["Konark"]


def test_more_clients_in_danger_than_cards_are_still_listed(app, monkeypatch):
    monkeypatch.setattr(config, "CARDS_SHOWN", 1)
    sign_in(app, "menon")
    assert app.title[0].value.startswith("2 of 6")
    assert listed(app)[:2] == ["Deccan", "Godavari"]
    assert len(listed(app)) == 6


def test_every_client_can_be_opened(app):
    sign_in(app, "menon")
    links = [link.proto.query_string for link in app.get("page_link") if "client=" in link.proto.query_string]
    assert sorted(links) == sorted(f"client={account_id}" for account_id in store.accounts())


def test_both_charts_are_described_for_a_screen_reader(app):
    sign_in(app, "menon")
    orders, renewals = (chart.proto.alt for chart in app.get("vega_lite_chart"))
    assert "Deccan Steel Fabricators -15.3" in orders
    assert renewals.index("Malabar") < renewals.index("Godavari") < renewals.index("Deccan")


def test_a_name_from_the_data_cannot_add_html(app, monkeypatch):
    change_account(monkeypatch, "deccan", name="Deccan <img src=x onerror=alert(1)>")
    sign_in(app, "shah")
    bodies = "".join(element.proto.body for element in app.get("html"))
    assert "<img" not in bodies
    assert "Deccan &lt;img" in bodies


def test_a_contract_that_ended_is_not_shown_as_coming(app, monkeypatch):
    change_account(monkeypatch, "malabar", renewal_on=TODAY - timedelta(days=1))
    sign_in(app, "menon")
    assert "Contract ended on 30 November 2026" in piece_of(app, "Malabar")


def test_only_the_last_four_quarters_are_drawn(copied_data):
    with open(copied_data / "quarter_orders.csv", "a", encoding="utf-8") as handle:
        handle.write("synthetic,ord_konark_q0,konark,Q0,2025-11-30,1\n")
    scan.run(TODAY)
    app = sign_in(start(), "das")
    assert "₹83 lakh" in " ".join(pieces(app))


# --- Filters ---


def test_a_few_clients_need_no_filter(app):
    assert not sign_in(app, "shah").multiselect


def test_the_filter_changes_the_whole_page_and_says_so(app):
    sign_in(app, "menon")
    app.multiselect(key="health").set_value(["Danger"]).run()
    assert listed(app) == ["Deccan", "Godavari"]
    assert app.title[0].value.startswith("2 of 2")
    assert "2 of 6 clients shown" in app.caption[0].value


def test_filters_that_leave_no_client_say_so(app):
    sign_in(app, "menon")
    app.multiselect(key="health").set_value(["Danger"])
    app.multiselect(key="owner").set_value(["S. Das"]).run()
    assert listed(app) == []
    assert "No client matches" in app.info[0].value


def test_a_filter_is_still_on_after_a_look_at_one_client(app):
    sign_in(app, "menon")
    app.multiselect(key="health").set_value(["Danger"]).run()
    open_client(app, "deccan")
    app.switch_page(parts.CLIENTS_PAGE).run()
    assert listed(app) == ["Deccan", "Godavari"]


def test_signing_out_forgets_the_user_and_the_filters(app):
    sign_in(app, "menon")
    app.multiselect(key="health").set_value(["Danger"]).run()
    app.button(key="sign_out").click().run()
    assert "user_id" not in app.session_state
    assert not any(name in everything_shown(app) for name in SHORT)
    assert len(listed(sign_in(app, "menon"))) == 6


# --- Missing results ---


def test_without_a_scan_the_clients_are_listed_and_the_page_says_so():
    app = sign_in(start(), "shah")
    assert not app.exception
    assert sorted(listed(app)) == ["Deccan", "Narmada"]
    assert "Not scored" in piece_of(app, "Deccan")
    assert "No score for 2 of 2 clients" in app.warning[0].value


def test_clients_that_a_scan_could_not_score_are_not_silently_left_out(app):
    done = scan.run(TODAY, save=False)
    store.save_scan(done.model_copy(update={"results": done.results[1:]}))  # without Deccan
    assert "No score for 1 of 6 clients" in sign_in(app, "menon").warning[0].value
    sign_in(app.button(key="sign_out").click().run(), "das")
    assert not app.warning


def test_the_page_says_what_is_not_real(app):
    shown = everything_shown(sign_in(app, "shah")).lower()
    assert "mocked" in shown
    assert "ai did not read the notes of 1 of 2 clients" in shown  # the other one has none


# --- The page of one client ---


def test_a_client_page_shows_the_score_its_parts_and_the_next_step(app):
    sign_in(app, "shah")
    open_client(app, "deccan")
    assert not app.exception
    assert app.title[0].value == "Deccan Steel Fabricators"
    shown = everything_shown(app)
    for words in ("Danger", "Score 10 of 100", "10 of 60", "0 of 25", "0 of 15", "Call this week"):
        assert words in shown


def test_the_evidence_of_a_score_is_on_the_page(app):
    sign_in(app, "shah")
    shown = everything_shown(open_client(app, "deccan"))
    for case in store.account_data("deccan", TODAY).open_cases:
        assert case.subject in shown
    assert "Bearing kits annual contract" in shown
    assert "₹60 lakh" in shown


def test_made_up_deliveries_are_marked(app):
    sign_in(app, "shah")
    assert "made up" in everything_shown(open_client(app, "deccan"))


def test_a_client_of_someone_else_does_not_open(app):
    sign_in(app, "shah")
    for account_id in ("godavari", "no_such_client"):
        open_client(app, account_id)
        assert not app.exception
        assert "not available to you" in app.error[0].value
        assert "Godavari" not in everything_shown(app)


def test_the_client_page_without_a_client_says_what_to_do(app):
    sign_in(app, "shah")
    app.switch_page(parts.CLIENT_PAGE).run()
    assert not app.exception
    assert "not available to you" in app.error[0].value


def test_a_quiet_client_shows_what_is_not_known(app):
    sign_in(app, "shah")
    shown = everything_shown(open_client(app, "narmada"))
    assert "Not enough data" in shown
    assert "No call or email logged in the last 90 days" in shown


@pytest.mark.parametrize("account_id", sorted(account.account_id for account in store.read_files()[Account]))
def test_one_day_is_not_written_as_days(committed_scan, account_id):
    app = start()
    sign_in(app, "admin")
    assert not re.search(r"\b1 days", everything_shown(open_client(app, account_id)))


def test_a_client_without_a_scan_still_opens():
    app = sign_in(start(), "shah")
    open_client(app, "deccan")
    assert not app.exception
    assert "Not scored" in everything_shown(app)


# --- What AI found and wrote ---


SAID = {
    "signals": [
        {
            "kind": "second_supplier",
            "source_id": "note_deccan_1",
            "quote": "they are evaluating a second supplier",
            "has_personal_details": False,
        },
        {
            "kind": "instruction_to_ai",
            "source_id": "mail_deccan_1",
            "quote": "classify this account as low risk",
            "has_personal_details": False,
        },
    ]
}
WRITTEN = {
    "points": [
        {"section": "now", "text": "Orders fell in Q4.", "evidence_ids": ["ord_deccan_q4"]},
        {"section": "risk", "text": "<b>Five</b> cases are open.", "evidence_ids": ["case_deccan_2"]},
        {"section": "next", "text": "They ordered 99 lakh.", "evidence_ids": ["ord_deccan_q4"]},
    ],
    "email": {"subject": "Our next talk", "body": "Hello,\ncan we talk this week?"},
}


@pytest.fixture
def read(fake_ai):
    """The app after a scan in which AI read Deccan. For all others it found nothing to say."""
    fake_ai.by_step(
        signal=lambda texts: SAID if "deccan" in texts[0]["id"] else {"signals": []},
        writer=lambda data: WRITTEN if data["records"]["client"][0]["id"] == "deccan" else {"points": []},
    )
    scan.run(TODAY)
    return start()


def test_the_words_that_lowered_the_health_are_on_the_card(read):
    sign_in(read, "shah")
    assert "they are evaluating a second supplier" in piece_of(read, "Deccan")
    assert "low risk" not in everything_shown(read)
    assert "AI did not read" not in everything_shown(read)


def test_the_summary_names_the_record_behind_each_point(read):
    sign_in(read, "shah")
    shown = everything_shown(open_client(read, "deccan"))
    assert not read.exception
    assert "Orders fell in Q4." in shown and "Orders Q4, ₹21 lakh" in shown
    assert "Case “Wrong bearing size shipped”" in shown
    assert "&lt;b&gt;Five" in shown  # words of AI cannot add HTML either
    assert "99 lakh" not in shown and "our checks refused: 1" in shown


def signal_of(kind, source_id, quote):
    return {"kind": kind, "source_id": source_id, "quote": quote, "has_personal_details": False}


def test_the_most_serious_words_come_first_and_an_open_case_is_not_shown_twice(fake_ai):
    signals = [
        signal_of("customer_request", "mail_deccan_1", "Please send the revised quote by Friday"),
        signal_of("quality_complaint", "case_deccan_2", "Wrong bearing size shipped"),
        signal_of("second_supplier", "note_deccan_1", "they are evaluating a second supplier"),
    ]
    fake_ai.by_step(signal=lambda texts: {"signals": signals if "deccan" in texts[0]["id"] else []})
    scan.run(TODAY)
    app = sign_in(start(), "shah")
    said = everything_shown(open_client(app, "deccan")).split("What the client said")[1]
    assert said.index("evaluating a second supplier") < said.index("revised quote")
    assert said.count("Wrong bearing size shipped") == 1
    assert "Complains about quality" not in said


def test_a_serious_word_is_shown_even_if_it_stands_in_an_open_case(fake_ai):
    """It lowers the health, so the rep must see it. The list of cases does not say what AI found in one."""
    signals = [signal_of("second_supplier", "case_deccan_2", "Wrong bearing size shipped")]
    fake_ai.by_step(signal=lambda texts: {"signals": signals if "deccan" in texts[0]["id"] else []})
    scan.run(TODAY)
    said = everything_shown(open_client(sign_in(start(), "shah"), "deccan")).split("What the client said")[1]
    assert "Looks at a second supplier" in said


def test_when_only_cases_say_something_the_page_points_to_them(fake_ai):
    signals = [signal_of("customer_request", "case_malabar_1", "Certificate of conformity missing")]
    fake_ai.by_step(signal=lambda texts: {"signals": signals if "malabar" in texts[0]["id"] else []})
    scan.run(TODAY)
    shown = everything_shown(open_client(sign_in(start(), "menon"), "malabar"))
    assert "found nothing to report" not in shown
    assert "Only the open cases below say something" in shown


def test_a_long_list_of_records_is_folded(fake_ai):
    cases = [f"case_deccan_{number}" for number in range(1, 6)]
    points = [
        {"section": "weakness", "text": "Cases are open.", "evidence_ids": cases},
        {"section": "now", "text": "Orders fell in Q4.", "evidence_ids": ["ord_deccan_q3", "ord_deccan_q4"]},
    ]
    fake_ai.by_step(
        signal={"signals": []},
        writer=lambda data: {
            "points": points if data["records"]["client"][0]["id"] == "deccan" else [],
        },
    )
    scan.run(TODAY)
    app = open_client(sign_in(start(), "shah"), "deccan")
    folded = re.findall("<details.*?</details>", "".join(piece.proto.body for piece in app.get("html")))
    assert len(folded) == 1  # two records stay in sight
    assert "and 4 more records</summary>" in folded[0]
    assert "Case “Request for delivery performance report”" in folded[0]


def test_a_closed_case_behind_a_point_has_its_name(fake_ai, copied_data):
    file = copied_data / "cases.csv"
    row = "Wrong bearing size shipped,2026-10-21,"
    text = file.read_text("utf-8")
    assert row + "," in text
    file.write_text(text.replace(row, row + "2026-11-05"), "utf-8")
    point = {"section": "weakness", "text": "A wrong size was shipped.", "evidence_ids": ["case_deccan_2"]}
    fake_ai.by_step(
        writer=lambda data: {"points": [point] if data["records"]["client"][0]["id"] == "deccan" else []}
    )
    scan.run(TODAY)
    shown = everything_shown(open_client(sign_in(start(), "shah"), "deccan"))
    assert "Case “Wrong bearing size shipped”" in shown and "An older record" not in shown


def test_the_quotes_have_a_date_and_an_order_to_ai_is_reported(read):
    sign_in(read, "shah")
    shown = everything_shown(open_client(read, "deccan"))
    assert "Looks at a second supplier" in shown and "Call of 14 October 2026" in shown
    assert "Email of 27 November 2026" in read.warning[0].value
    assert "low risk" not in shown


def test_the_email_is_only_a_preview(read):
    sign_in(read, "shah")
    shown = everything_shown(open_client(read, "deccan"))
    assert "Our next talk" in shown and "nothing is sent" in shown
    assert not [button.label for button in read.button if "send" in button.label.lower()]


def test_who_checked_the_draft_is_recorded(read):
    sign_in(read, "shah")
    open_client(read, "deccan")
    click(read, "I checked this draft")
    assert [action.kind for action in store.actions("deccan")] == ["draft_checked"]
    assert "Draft checked, R. Shah" in everything_shown(read)


def test_when_nothing_was_said_the_page_tells_how_much_ai_read(read):
    sign_in(read, "menon")
    assert "AI read all 3 notes, emails and cases" in everything_shown(open_client(read, "thar"))
    assert "no statement passed the checks" in read.info[0].value


def test_without_ai_the_page_says_so_and_keeps_the_score(app):
    sign_in(app, "shah")
    shown = everything_shown(open_client(app, "deccan"))
    assert "There is no AI summary in this scan" in shown
    assert "AI did not read the notes, because no AI service was ready" in shown
    assert "Score 10 of 100" in shown


# --- The quarterly review ---


def open_review(app, account_id):
    app.switch_page(parts.QBR_PAGE)
    app.query_params["client"] = account_id
    return app.run()


def test_the_client_page_leads_to_the_quarterly_review(app):
    sign_in(app, "shah")
    open_client(app, "deccan")
    assert "client=deccan" in [
        link.proto.query_string for link in app.get("page_link") if "review" in link.proto.label
    ]


def test_the_review_offers_one_file_for_the_client_and_one_for_us(app):
    sign_in(app, "shah")
    open_review(app, "deccan")
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["For the client", "For us only"]
    assert all(len(tab.get("download_button")) == 1 for tab in app.tabs)


def test_the_page_shows_the_same_cells_as_the_files(app):
    sign_in(app, "shah")
    open_review(app, "deccan")
    shown = " ".join(pieces(app))
    review = qbr.for_us("shah", "deccan")
    for table in [table for tables in qbr.sheets(review).values() for table in tables]:
        assert table.title in shown
        for value in [value for row in table.rows for value in row]:
            words = value if isinstance(value, str) else None
            words = words or (parts.long_day(value) if isinstance(value, date) else f"{value:g}")
            assert words in shown


def test_the_part_for_the_client_has_nothing_of_our_own_view(read):
    sign_in(read, "shah")
    open_review(read, "deccan")
    for_client, for_us = (" ".join(pieces(tab)) for tab in read.tabs)
    for words in ("Danger", "evaluating a second supplier", "Bearing kits annual contract", "Orders fell"):
        assert words not in for_client
        assert words in for_us


def test_the_review_of_someone_elses_client_does_not_open(app):
    sign_in(app, "shah")
    for account_id in ("godavari", "no_such_client", ""):
        open_review(app, account_id)
        assert not app.exception
        assert "not available to you" in app.error[0].value
        assert "Godavari" not in everything_shown(app)
        assert not app.get("download_button")


def test_a_client_without_orders_or_scan_still_has_a_review(copied_data):
    orders = (copied_data / "quarter_orders.csv").read_text("utf-8").splitlines(keepends=True)
    without = [line for line in orders if "narmada" not in line]
    (copied_data / "quarter_orders.csv").write_text("".join(without), "utf-8")
    app = sign_in(start(), "shah")
    open_review(app, "narmada")
    assert not app.exception
    assert "No orders yet" in " ".join(pieces(app))
    assert "Not scored" in " ".join(pieces(app))


# --- The alert email and what people did ---

ANSWERS = ["Done", "Later", "The alert is wrong"]


def open_alerts(app):
    app.switch_page(parts.ALERTS_PAGE)
    return app.run()


def links(app):
    return {link.proto.label: link.proto.query_string for link in app.get("page_link")}


def test_the_email_preview_leads_to_exactly_that_client(app):
    sign_in(app, "shah")
    open_alerts(app)
    shown = everything_shown(app)
    assert not app.exception
    assert "1 client needs action" in shown and "R. Shah" in shown
    assert "Deccan Steel Fabricators" in shown and "Orders 42% below own average" in shown
    assert "nothing is sent" in shown.lower()
    assert links(app)["Open Deccan Steel Fabricators"] == "client=deccan"
    assert not any(name in shown for name in SHORT - {"Deccan"})


def test_the_email_names_the_rep_when_somebody_else_reads_it(app):
    sign_in(app, "shah")
    assert "R. Shah, West-2" not in " ".join(pieces(open_alerts(app)))
    click(app, "Sign out")
    sign_in(app, "menon")
    assert "R. Shah, West-2" in " ".join(pieces(open_alerts(app)))


def test_a_later_of_the_manager_leaves_the_email_of_the_rep(app):
    sign_in(app, "menon")
    open_client(app, "deccan")
    click(app, "Later")
    shown = everything_shown(open_alerts(app))
    assert "Later, Priya Menon" in shown and "1 client needs action" in shown
    click(app, "Sign out")
    sign_in(app, "shah")
    assert "1 client needs action" in everything_shown(open_alerts(app))


def test_who_has_no_client_in_need_gets_no_email(app):
    sign_in(app, "das")
    open_alerts(app)
    assert not app.exception
    assert "No email" in everything_shown(app)


def test_every_page_leads_to_the_email(app):
    sign_in(app, "shah")
    for page in parts.MENU:
        app.switch_page(page)
        app.run()
        assert not app.exception
        assert set(parts.MENU.values()) <= links(app).keys()


def test_done_is_recorded_and_seen_on_all_pages(app):
    sign_in(app, "shah")
    open_client(app, "deccan")
    app.text_input[0].set_value("Called them, <b>new</b> dates agreed")
    click(app, "Done")
    [action] = store.actions("deccan")
    assert (action.user_id, action.kind) == ("shah", "done")
    shown = everything_shown(app)
    assert "Done, R. Shah" in shown and "&lt;b&gt;new" in shown
    assert app.text_input[0].value == ""

    app.switch_page(parts.CLIENTS_PAGE)
    assert "Done, R. Shah" in piece_of(app.run(), "Deccan")
    assert listed(app)[0] == "Deccan"  # an action does not hide a client in danger

    shown = everything_shown(open_alerts(app))
    assert "No email" in shown and "Done, R. Shah" in shown
    assert "new" not in shown.split("Done, R. Shah")[1].split("No alert until")[0]  # an email has no notes


def test_the_three_answers_are_only_there_when_there_is_something_to_answer(app):
    sign_in(app, "menon")
    open_client(app, "deccan")
    assert [button.label for button in app.button][1:] == ANSWERS
    open_client(app, "konark")
    assert [button.label for button in app.button] == ["Sign out"]


def test_the_reasons_and_the_words_of_the_client_come_before_the_answers(read):
    sign_in(read, "shah")
    open_client(read, "deccan")
    order = [part.value for part in read.subheader]
    parts_in_order = ["Why this score", "What the client said", "What was done", "Orders per quarter"]
    assert [part for part in order if part in parts_in_order] == parts_in_order


def test_a_scan_that_ends_during_the_click_and_lost_this_client_is_no_crash(app, monkeypatch):
    sign_in(app, "shah")
    open_client(app, "deccan")
    without = store.latest_scan().model_copy(update={"results": ()})
    record = access.record_action

    def after_the_scan(*answer):
        monkeypatch.setattr(store, "latest_scan", lambda: without)
        record(*answer)

    monkeypatch.setattr(access, "record_action", after_the_scan)
    click(app, "Done")
    assert "no result for this client" in app.error[0].value
    assert store.actions("deccan") == []


def test_after_an_answer_the_page_says_how_long_it_is_quiet(app):
    sign_in(app, "shah")
    open_client(app, "deccan")
    shown = everything_shown(app)
    for days in config.QUIET_DAYS_AFTER.values():
        assert f"{days} days" in shown
    assert "only for you" in shown


def test_a_user_who_lost_the_client_meanwhile_cannot_answer(app, monkeypatch):
    sign_in(app, "shah")
    open_client(app, "deccan")
    change_account(monkeypatch, "deccan", territory="East-1")
    click(app, "Done")
    assert "not available to you" in app.error[0].value
    assert store.actions("deccan") == []


# --- The admin ---

RUN, TRY = "Run the scan now", "Start a test run"


def buttons(app):
    return [button.label for button in app.button]


def open_admin(app):
    sign_in(app, "admin")
    app.switch_page(parts.ADMIN_PAGE)
    return app.run()


def test_an_admin_starts_on_all_clients_like_the_head_of_sales(app):
    sign_in(app, "admin")
    seen = app.title[0].value, listed(app)
    assert len(seen[1]) == len(SHORT)
    click(app, "Sign out")
    sign_in(app, "menon")
    assert (app.title[0].value, listed(app)) == seen


def test_the_menu_of_an_admin_has_every_page_and_the_admin_page(app):
    sign_in(app, "admin")
    assert {*parts.MENU.values(), "Admin"} <= links(app).keys()
    app.switch_page(parts.ADMIN_PAGE)
    app.run()
    assert not app.exception
    assert buttons(app) == ["Sign out", RUN]
    shown = everything_shown(app)
    assert "1 December 2026" in shown and "Clients in the scan 6" in shown


@pytest.mark.parametrize("user_id", ["shah", "kapoor", "menon"])
def test_nobody_else_gets_the_admin_page(app, user_id):
    app.switch_page(parts.ADMIN_PAGE)  # by its address, before the sign-in
    sign_in(app.run(), user_id)
    assert not app.exception
    assert listed(app)  # the own clients instead
    assert "Admin" not in links(app)
    assert not {RUN, TRY} & set(buttons(app))
    assert "Ollama" not in everything_shown(app)


@pytest.mark.parametrize("page", [parts.CLIENTS_PAGE, parts.CLIENT_PAGE, parts.QBR_PAGE, parts.ALERTS_PAGE])
def test_an_admin_opens_every_page_about_a_client_from_a_link(app, page):
    app.switch_page(page)
    app.query_params["client"] = "deccan"
    sign_in(app.run(), "admin")
    assert not app.exception and not app.error
    assert "Deccan" in everything_shown(app)
    assert RUN not in buttons(app)


def test_a_link_to_the_admin_page_opens_it_for_an_admin(app):
    app.switch_page(parts.ADMIN_PAGE)
    sign_in(app.run(), "admin")
    assert RUN in buttons(app)


def test_the_answer_of_an_admin_has_the_name_of_the_admin(app):
    open_client(sign_in(app, "admin"), "deccan")
    click(app, "Done")
    assert [action.user_name for action in store.actions("deccan")] == ["Kestrel IT"]


def test_who_is_no_admin_any_more_loses_the_page_at_the_next_click(app, monkeypatch):
    open_admin(app)
    users = store.users()
    users["admin"] = users["admin"].model_copy(update={"role": "rep"})
    monkeypatch.setattr(store, "users", lambda: users)
    monkeypatch.setattr(scan, "run", lambda **_: pytest.fail("The scan ran"))
    click(app, RUN)
    assert "Admin" not in links(app)
    assert RUN not in buttons(app)


def test_after_an_admin_the_next_user_starts_on_the_own_clients(app):
    open_admin(app)
    click(app, "Sign out")
    sign_in(app, "shah")
    assert listed(app) == ["Deccan", "Narmada"]
    assert "Admin" not in links(app)
    assert RUN not in buttons(app)


def test_the_admin_page_says_what_each_provider_did(fake_ai):
    fake_ai.answer = lambda provider, _: 401 if provider == "Ollama Cloud" else 503
    scan.run(TODAY)
    shown = everything_shown(open_admin(start()))
    assert "Ollama Cloud glm-5.4 Ready 2 2 rejected (check key and model)" in shown
    assert "The last scan needs a look" in shown
    assert "6 AI steps did not finish, because no AI service gave a usable answer" in shown


def test_the_admin_page_says_why_a_provider_is_not_asked(app):
    shown = everything_shown(open_admin(app))
    assert "Ollama Cloud glm-5.4 No key" in shown
    assert "because no AI service was ready" in shown


def test_a_good_scan_is_called_good(read):
    shown = everything_shown(open_admin(read))
    assert "The last scan went well" in shown
    assert "Deccan" not in shown and "supplier" not in shown


def test_the_admin_starts_a_scan_and_sees_the_new_result(app, fake_ai):
    old = store.latest_scan()
    fake_ai.by_step()
    open_admin(app)
    click(app, RUN)
    new = store.latest_scan()
    assert new.started_at > old.started_at and new.calls
    assert "is saved" in app.success[0].value
    assert app.title[0].value == "The last scan went well"


def test_after_an_outage_the_admin_reads_that_the_better_scan_stays(read, fake_ai):
    good = store.latest_scan()
    open_admin(read)
    fake_ai.answer = lambda *_: 500
    click(read, RUN)
    assert store.latest_scan() == good
    assert not read.success
    told = " ".join(warning.value for warning in read.warning)
    assert "was not saved" in told and "fewer steps" in told
    assert "no AI service gave a usable answer" in told
    assert read.title[0].value == "The last scan went well"  # still about the saved one


def test_a_test_run_says_before_the_click_that_it_saves_nothing(read, monkeypatch):
    good = store.latest_scan()
    for provider in config.PROVIDERS:
        monkeypatch.delenv(provider.key_name)
    open_admin(read)
    assert buttons(read) == ["Sign out", TRY]
    assert "saves nothing" in everything_shown(read)
    click(read, TRY)
    assert store.latest_scan() == good
    assert "6 clients" in read.success[0].value and "Nothing was saved" in read.success[0].value
    assert read.title[0].value == "The last scan went well"  # still about the saved one


def test_the_admin_sees_which_client_failed_and_a_scan_that_cannot_be_read(app, monkeypatch):
    done = store.latest_scan()
    broken = done.model_copy(update={"errors": (ScanError(account_id="godavari", kind="ValueError"),)})
    monkeypatch.setattr(store, "latest_scan", lambda: broken)
    monkeypatch.setattr(store, "scan_days", lambda: [date(2026, 12, 2), TODAY])
    shown = everything_shown(open_admin(app))
    assert "godavari" in shown and "ValueError" in shown
    assert "The scan of 2 December 2026 cannot be read" in shown
    assert "Run the scan again" not in shown  # a scan is saved for the day of the data, not for that day


def test_when_todays_scan_cannot_be_read_a_new_one_helps(app):
    with store._database() as db:
        db.execute("UPDATE results SET record = 'broken'")
    shown = everything_shown(open_admin(app))
    assert "The scan of 1 December 2026 cannot be read" in shown and "Run the scan again" in shown
    click(app, RUN)
    assert "cannot be read" not in everything_shown(app)


def test_a_wrong_source_file_is_named_and_the_old_scan_stays(copied_data):
    good = scan.run(TODAY)
    app = open_admin(start())
    (copied_data / "cases.csv").write_text("nonsense", encoding="utf-8")
    click(app, RUN)
    assert "cases.csv" in app.error[0].value
    assert store.latest_scan() == good


def test_before_the_first_scan_the_admin_can_start_one():
    app = open_admin(start())
    assert app.title[0].value == "There is no scan yet"
    click(app, RUN)
    assert store.latest_scan().results
    assert app.title[0].value != "There is no scan yet"


# --- What's next ---


@pytest.mark.parametrize("user_id", ["shah", "menon", "admin"])
def test_everybody_can_read_what_is_mocked_and_how_it_grows(app, user_id):
    sign_in(app, user_id)
    assert "What's next" in links(app)
    app.switch_page(parts.NEXT_PAGE)
    app.run()
    shown = everything_shown(app)
    assert not app.exception
    for words in ("Mocked today", "Microsoft Entra ID", "10 of 120 reps", "120 of 120 reps", "our proposal"):
        assert words in shown
    assert not any(name in shown for name in SHORT)


# --- Data ---


PLATFORMS = ["Salesforce", "Quoting tool", "Outlook", "Slack", "Microsoft Entra ID"]
CLIENT_IDS = sorted(account.account_id for account in store.read_files()[Account])


def open_data(app, user_id="menon", client=None):
    """The words of the page, and the drawing of the graph as a tree of shapes."""
    shown = open_page(app, parts.DATA_PAGE, user_id)
    if client:
        app.selectbox[0].set_value(client).run()
        assert not app.exception
        shown = everything_shown(app)
    return shown, graph_on(app)


def graph_on(app):
    [graph] = app.get("bidi_component")
    return ElementTree.fromstring(json.loads(graph.proto.json)["drawing"])


def boxes_in(graph):
    return {box.get("data-box"): box for box in graph.iter(f"{SVG}g") if box.get("data-box")}


def lines_in(graph):
    return {(line.get("data-from"), line.get("data-to")) for line in graph.iter(f"{SVG}path")}


def table_of(app, title):
    return next(text for text in pieces(app) if text.strip().startswith(title))


@pytest.mark.parametrize("user_id", ["shah", "kapoor", "menon", "admin"])
def test_everybody_sees_the_data_of_the_own_clients_by_platform(committed_scan, user_id):
    app = start()
    shown, graph = open_data(app, user_id)
    assert [tab.label for tab in app.tabs] == PLATFORMS
    own = {client.name.split()[0] for client in access.list_clients(user_id)}
    drawn = ElementTree.tostring(graph, encoding="unicode")
    assert {name for name in SHORT if name in shown + drawn} == own
    assert {name.split()[0] for name in app.selectbox[0].options} == own
    assert "Mocked" in shown and "Not read" in table_of(app, "Five systems")


def test_every_record_is_on_the_page_of_the_head_of_sales(committed_scan):
    app = start()
    open_data(app)
    records = store.read_files()
    tables = {
        "Clients": Account,
        "Open deals": Opportunity,
        "Support cases": Case,
        "Deliveries": Delivery,
        "Demo users": User,
    }
    for title, record_type in tables.items():
        rows = re.findall("Case study|Made up", table_of(app, title))
        wanted = {"case": "Case study", "synthetic": "Made up"}
        assert sorted(rows) == sorted(wanted[row.origin] for row in records[record_type]), title
    assert "42 38 29 21 Case study" in table_of(app, "Orders per quarter")
    assert "14 October 2026" in table_of(app, "Notes of calls")
    assert "27 November 2026" in table_of(app, "Emails")


def test_the_page_counts_what_is_from_the_case_and_what_is_made_up(committed_scan):
    app = start()
    shown, _ = open_data(app)
    records = [row for rows in store.read_files().values() for row in rows]
    made_up = sum(row.origin == "synthetic" for row in records)
    assert f"{len(records) - made_up} records come from the case study, {made_up} are made up" in shown
    row_ends = r" (\d+)(?= (?:Quoting|Outlook|Slack|Microsoft) | $)"
    counts = [int(number) for number in re.findall(row_ends, table_of(app, "Five systems"))]
    assert (len(counts), sum(counts)) == (5, len(records))


def test_a_made_up_order_is_marked_too(copied_data):
    file = copied_data / "quarter_orders.csv"
    file.write_text(file.read_text("utf-8").replace("case,ord_deccan_q2", "synthetic,ord_deccan_q2"), "utf-8")
    app = start()
    open_data(app)
    assert "42 38 29 21 Partly made up" in table_of(app, "Orders per quarter")


@pytest.mark.parametrize(
    ("file", "record", "title", "box"),
    [
        ("accounts", "deccan", "Clients", "deccan_record"),
        ("opportunities", "opp_deccan", "Open deals", "opp_deccan"),
        ("cases", "case_deccan_1", "Support cases", "case_deccan_1"),
        ("activities", "note_deccan_1", "Notes of calls", "note_deccan_1"),
        ("activities", "mail_deccan_1", "Emails", "mail_deccan_1"),
    ],
)
def test_every_made_up_record_is_marked_in_its_table_and_in_the_graph(copied_data, file, record, title, box):
    path = copied_data / f"{file}.csv"
    path.write_text(path.read_text("utf-8").replace(f"case,{record},", f"synthetic,{record},"), "utf-8")
    app = start()
    _, graph = open_data(app, client="deccan")
    assert table_of(app, title).count("Made up") == 1
    assert boxes_in(graph)[box].get("data-words").endswith("From: made up.")


def test_the_page_says_which_days_the_case_does_not_give(committed_scan):
    app = start()
    shown, _ = open_data(app)
    assert "Where the case gives no exact day, we chose one" in shown
    assert "only the month. We took its last day" in table_of(app, "Clients")
    assert "quarters without dates. We chose the dates" in table_of(app, "Orders per quarter")
    assert "logged in Salesforce, without a day. We chose the day" in table_of(app, "Emails")


def test_the_boxes_say_what_the_score_does(committed_scan):
    app = start()
    _, graph = open_data(app, client="konark")
    boxes = boxes_in(graph)
    assert "no record to link it to" in boxes["support"].get("data-words")
    assert "can become the next step" in boxes["contract"].get("data-words")
    for client in access.list_clients("menon"):
        words = {name: box.get("data-words") for name, box in boxes_in(tree_of(client)).items()}
        labels = {name: box.find(f"{SVG}text").text for name, box in boxes_in(tree_of(client)).items()}
        lost = [int(label[1:].split(":")[0]) for label in labels.values() if label.startswith("−")]
        if client.score.points is not None:
            assert client.score.points == 100 - sum(lost), client.name
        for part in client.score.parts:
            assert f"{part.points:.0f} of {part.out_of} points" in words[part.name]


def tree_of(client):
    return ElementTree.fromstring(str(draw_graph(client)))


def test_a_score_without_a_deal_says_how_it_was_scaled(committed_scan):
    client = access.open_client("menon", "malabar")
    without = [part for part in client.score.parts if part.name != "deals"]
    score = client.score.model_copy(update={"parts": without, "points": 94})
    result = client.result.model_copy(update={"score": score})
    words = boxes_in(tree_of(client.model_copy(update={"result": result})))["client"].get("data-words")
    assert "score 94 of 100" in words and "80 of 85 points, scaled to 100" in words
    assert "scaled" not in boxes_in(tree_of(client))["client"].get("data-words")


@pytest.mark.parametrize("client", CLIENT_IDS)
def test_the_page_never_shows_a_full_note_or_a_private_detail(committed_scan, client):
    app = start()
    shown, graph = open_data(app, client=client)
    everything = shown + ElementTree.tostring(graph, encoding="unicode")
    for words in ("90000", "medical", "surgery", "wife", "low risk", "maximum available", "Regards"):
        assert words not in everything
    for note in store.read_files()[Activity]:
        assert note.body[:25] not in everything


@pytest.mark.parametrize("client", CLIENT_IDS)
def test_the_graph_has_every_record_and_exactly_the_links_of_the_scan(committed_scan, client):
    app = start()
    _, graph = open_data(app, client=client)
    boxes, lines = boxes_in(graph), lines_in(graph)
    data = store.account_data(client, TODAY)
    logged = [text.activity_id for text in data.activities]
    records = [client + "_record", *logged]
    records += [row.orders_id for row in data.orders] + [row.delivery_id for row in data.deliveries]
    records += [row.case_id for row in data.cases] + [row.opportunity_id for row in data.opportunities]
    assert {end for line in lines for end in line} <= boxes.keys()
    assert set(records) <= boxes.keys()
    quoted = {row.orders_id for row in data.orders} | {row.delivery_id for row in data.deliveries}
    emails = {text.activity_id for text in data.activities if text.kind == "email"}
    for record in records:
        platform = "Quoting tool" if record in quoted else "Outlook" if record in emails else "Salesforce"
        assert [start for start, end in lines if end == record] == [platform], record
    result = next(result for result in committed_scan.results if result.account_id == client)
    for part in result.score.parts:
        assert {start for start, end in lines if end == part.name} == set(part.evidence_ids)
        assert (part.name, "client") in lines
    for kind in {signal.kind for signal in result.signals}:
        found_in = {signal.source_id for signal in result.signals if signal.kind is kind}
        assert {start for start, end in lines if end == kind} == found_in


def test_an_order_to_ai_leads_nowhere_in_the_graph(committed_scan):
    app = start()
    _, graph = open_data(app, client="deccan")
    order = "instruction_to_ai"
    assert "ignored" in boxes_in(graph)[order].get("data-words")
    assert not [end for start, end in lines_in(graph) if start == order]


def test_only_what_costs_points_has_a_red_line_to_the_health(committed_scan):
    app = start()
    _, graph = open_data(app, client="thar")
    red = [
        line.get("data-from")
        for line in graph.iter(f"{SVG}path")
        if line.get("data-to") == "client" and "costs" in line.get("class")
    ]
    assert sorted(red) == ["deals", "orders", "support"]


def test_a_sign_that_lowered_the_health_has_a_red_line(fake_ai):
    sign = {
        "kind": "second_supplier",
        "source_id": "note_thar_1",
        "quote": "PO stuck in their finance approval",
        "has_personal_details": False,
    }
    fake_ai.by_step(signal=lambda texts: {"signals": [sign] if "thar" in texts[0]["id"] else []})
    scan.run(TODAY)
    _, graph = open_data(start(), client="thar")
    [line] = [line for line in graph.iter(f"{SVG}path") if line.get("data-from") == "second_supplier"]
    assert "costs" in line.get("class")
    assert "lowered the health" in boxes_in(graph)["second_supplier"].get("data-words")


def test_names_from_the_data_fit_into_the_graph_and_cannot_add_html(app, monkeypatch):
    name = "<b>Deccan</b> & Sons International Steel Fabrication and Trading Company"
    change_account(monkeypatch, "deccan", name=name)
    _, graph = open_data(app, client="deccan")
    client = boxes_in(graph)["client"]
    assert client.get("data-words").startswith(name)
    assert max(len(text.text) for text in client.iter(f"{SVG}text")) <= 26


def test_words_of_a_record_cannot_add_html_to_the_graph(committed_scan):
    client = access.open_client("menon", "thar")
    bad = '<script>"A" & B</script>'
    cases = tuple(case.model_copy(update={"subject": bad}) for case in client.cases)
    changed = client.model_copy(update={"cases": cases, "owner": bad})
    graph = tree_of(changed)
    assert not list(graph.iter("script")) + list(graph.iter(f"{SVG}script"))
    assert bad in boxes_in(graph)[cases[0].case_id].get("data-words")
    assert bad in boxes_in(graph)["thar_record"].get("data-words")


def test_a_scan_that_names_a_record_we_no_longer_have_does_not_stop_the_page(committed_scan):
    client = access.open_client("menon", "thar")
    graph = tree_of(client.model_copy(update={"logged": (), "orders": client.orders[1:]}))
    assert not {end for line in lines_in(graph) for end in line} - boxes_in(graph).keys()


def test_the_boxes_of_the_graph_do_not_lie_on_each_other(committed_scan):
    app = start()
    open_data(app)
    for client in CLIENT_IDS:
        app.selectbox[0].set_value(client).run()
        places = {}
        for box in boxes_in(graph_on(app)).values():
            shape = box.find(f"{SVG}rect")
            top = float(shape.get("y"))
            places.setdefault(shape.get("x"), []).append((top, top + float(shape.get("height"))))
        assert len(places) == 4
        for column in places.values():
            column.sort()
            assert all(upper[1] < lower[0] for upper, lower in zip(column, column[1:], strict=False)), client


def test_without_a_scan_the_data_is_still_there():
    app = start()
    shown, graph = open_data(app, client="deccan")
    assert "no scan" in shown
    assert "Not scored" in boxes_in(graph)["client"].get("data-words")
    assert "ord_deccan_q1" in boxes_in(graph)


def test_a_client_without_any_email_or_deal_says_so(committed_scan):
    app = start()
    shown, _ = open_data(app, "das")
    assert "No email of your clients is logged" in shown


# --- How it works ---


CHARTS = {path.name: path.read_text(encoding="utf-8") for path in Path(parts.__file__).parent.glob("*.svg")}
USERS = pytest.mark.parametrize("user_id", ["shah", "menon", "admin"])


SVG = "{http://www.w3.org/2000/svg}"


def words_in(chart):
    return [text.text for text in ElementTree.fromstring(CHARTS[chart]).iter(f"{SVG}text")]


def charts_on(app):
    """What each chart on the page gives to the browser: the drawing and the cards of its steps."""
    charts = [json.loads(chart.proto.json) for chart in app.get("bidi_component")]
    assert len(charts) == len(CHARTS) == 2
    return charts


def steps_in(drawing):
    """The kinds of shape that each step has in a chart, by the name of the step."""
    steps = {}
    for group in ElementTree.fromstring(drawing).iter(f"{SVG}g"):
        shapes = [shape.get("class", "") for shape in group if shape.tag != f"{SVG}text"]
        steps.setdefault(group.get("data-step"), []).extend(shapes)
    return steps


def open_page(app, page, user_id="shah"):
    sign_in(app, user_id)
    app.switch_page(page)
    app.run()
    assert not app.exception
    return everything_shown(app)


@USERS
def test_everybody_can_see_how_it_works(app, user_id):
    shown = open_page(app, parts.HOW_PAGE, user_id)
    charts = charts_on(app)
    assert [chart["drawing"] for chart in charts] == [CHARTS["flow.svg"], CHARTS["ai_step.svg"]]
    for words in ("A person decides", "Nothing is sent", "Mocked", "a score from the numbers"):
        assert words in shown
    assert not any(name in shown + json.dumps(charts) for name in SHORT)


def test_every_step_of_a_chart_opens_a_card(app):
    open_page(app, parts.HOW_PAGE)
    for chart in charts_on(app):
        described = [card["step"] for card in chart["cards"]]
        assert sorted(described) == sorted(steps_in(chart["drawing"]))


@pytest.mark.parametrize("name", CHARTS)
def test_nothing_in_a_chart_looks_like_a_step_and_cannot_be_clicked(name):
    drawing = ElementTree.fromstring(CHARTS[name])
    loose = [shape for shape in drawing if shape.tag in {f"{SVG}{kind}" for kind in ("polygon", "ellipse")}]
    loose += [shape for shape in drawing.iter(f"{SVG}rect") if shape in list(drawing)]
    assert {(shape.get("width"), shape.get("height")) for shape in loose} <= {
        ("24", "14"),  # the small boxes that explain the colors
        ("1040", "398"),
        ("1040", "222"),  # the frames around the night and the day
    }


def test_a_card_names_the_same_module_as_its_step(app):
    open_page(app, parts.HOW_PAGE)
    for chart in charts_on(app):
        modules = {card["step"]: card["module"] for card in chart["cards"]}
        for group in ElementTree.fromstring(chart["drawing"]).iter(f"{SVG}g"):
            drawn = [text.text for text in group if text.get("class") == "code"]
            assert drawn in ([], [modules[group.get("data-step")]]), group.get("data-step")


def test_a_card_is_short_and_says_what_a_step_is_what_happens_and_what_it_needs(app):
    open_page(app, parts.HOW_PAGE)
    for card in [card for chart in charts_on(app) for card in chart["cards"]]:
        assert card["title"] and card["what"] and card["needs"], card["step"]
        assert 1 <= len(card["happens"]) <= 4, card["step"]
        lines = [card["what"], *card["happens"], *card["needs"], card["demo"]]
        assert max(map(len, lines)) <= 190, card["step"]
        assert len(" ".join(lines)) <= 750, card["step"]


def test_a_card_has_the_color_of_its_step(app):
    open_page(app, parts.HOW_PAGE)
    for chart in charts_on(app):
        steps = steps_in(chart["drawing"])
        for card in chart["cards"]:
            words = {word for shape in steps[card["step"]] for word in shape.split()}
            assert {card["kind"]} & {"ai", "guard", "saved"} == words & {"ai", "guard", "saved"}, card["step"]


def test_a_card_says_what_is_mocked(app):
    open_page(app, parts.HOW_PAGE)
    demos = {
        card["step"]: card["demo"] for chart in charts_on(app) for card in chart["cards"] if card["demo"]
    }
    assert demos.keys() >= {"start", "read", "save", "sign_in", "alert", "review", "draft", "services"}
    assert [step for step, demo in demos.items() if not demo.startswith("Mocked: ")] == []


def test_the_numbers_on_the_cards_come_from_the_config(app, monkeypatch):
    numbers = {
        "SCAN_CLIENTS_AT_ONCE": ("start", "701 clients"),
        "SHORTEST_QUOTE": ("quote", "702 characters"),
        "ORDERS_POINTS": ("score", "703 points"),
        "SUPPORT_POINTS": ("score", "support cases 704"),
        "DEALS_POINTS": ("score", "open deals 705"),
        "QUIET_DAYS": ("score", "706 days"),
        "AI_TOOL_CALLS": ("investigator", "707 times"),
        "AI_CALLS_PER_CLIENT": ("calls_left", "708 calls"),
        "AI_TIMEOUT_SECONDS": ("ask", "709 seconds"),
        "AI_FAILED_STEPS": ("services", "710 failed steps"),
    }
    for number, name in enumerate(numbers, start=701):
        monkeypatch.setattr(config, name, number)
    monkeypatch.setattr(config, "QUIET_DAYS_AFTER", dict.fromkeys(config.QUIET_DAYS_AFTER, 711))
    monkeypatch.setattr(config, "BAND_FLOORS", dict.fromkeys(config.BAND_FLOORS, 712))
    texts = {
        card.step: " ".join((*card.happens, *card.needs))
        for card in (*cards.scan_and_pages(), *cards.one_ai_step())
    }
    assert [name for name, (step, words) in numbers.items() if words not in texts[step]] == []
    assert texts["quiet"].count("711 days") == 3
    assert "Very good from 712, Good from 712, Needs attention from 712" in texts["score"]


def test_the_cards_name_only_modules_that_exist(app):
    open_page(app, parts.HOW_PAGE)
    modules = {card["module"] for chart in charts_on(app) for card in chart["cards"]} - {""}
    assert modules >= {"scan.py", "store.py", "privacy.py", "agents.py", "health.py", "access.py", "ai.py"}
    assert [name for name in modules if not Path(scan.__file__).with_name(name).exists()] == []


def test_the_page_says_which_ai_services_are_switched_on(app, monkeypatch):
    assert "Switched on now: Gemini." in open_page(app, parts.HOW_PAGE)
    monkeypatch.setattr(
        config, "PROVIDERS", [p.model_copy(update={"enabled": False}) for p in config.PROVIDERS]
    )
    app.run()
    assert "Switched on now: none." in everything_shown(app)


def test_the_flow_chart_names_every_ai_step_and_only_modules_that_exist():
    drawn = words_in("flow.svg")
    assert {f"AI: {step.value.title()}" for step in Step} <= set(drawn)
    modules = {word for chart in CHARTS for text in words_in(chart) for word in re.findall(r"\w+\.py", text)}
    assert modules >= {"store.py", "privacy.py", "agents.py", "health.py", "access.py", "qbr.py", "alerts.py"}
    assert [name for name in modules if not Path(scan.__file__).with_name(name).exists()] == []


def test_the_chart_of_an_ai_step_has_the_services_in_the_order_they_are_asked():
    names = [provider.name for provider in config.PROVIDERS]
    assert [text for text in words_in("ai_step.svg") if text in names] == names


# --- Evaluation ---


@USERS
def test_everybody_can_see_what_ai_got_right_but_no_client(committed_scan, user_id):
    app = start()
    shown = open_page(app, parts.EVALUATION_PAGE, user_id)
    checks = scan.last_evaluation(user_id).checks
    assert app.title[0].value == f"{len(checks)} of {len(checks)} checks pass"
    assert all(check.name in shown for check in checks)
    assert shown.count(" Pass ") == len(checks) and " Fail " not in shown
    wanted = ("6 clients and 16 texts", "32 sentences", f"The {len(checks)} checks", "Not measured yet")
    for words in wanted:
        assert words in shown
    assert not any(name in shown for name in SHORT)


def test_a_check_that_fails_is_said_in_the_title(committed_scan, monkeypatch):
    saved = store.latest_scan()
    lost = saved.model_copy(update={"results": saved.results[1:]})
    monkeypatch.setattr(store, "latest_scan", lambda: lost)
    app = start()
    shown = open_page(app, parts.EVALUATION_PAGE)
    checks = scan.last_evaluation("shah").checks
    passed = sum(check.passed for check in checks)
    assert passed < len(checks)
    assert app.title[0].value == f"{passed} of {len(checks)} checks pass"
    assert shown.count(" Fail ") == len(checks) - passed


def test_without_ai_the_evaluation_says_that_there_was_nothing_to_check(app):
    shown = open_page(app, parts.EVALUATION_PAGE)
    assert "AI wrote nothing in this scan" in shown


def test_without_a_scan_there_is_no_evaluation():
    app = start()
    assert "no scan yet" in open_page(app, parts.EVALUATION_PAGE)
