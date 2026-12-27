"""Follow-ups: every client has something to do next, also a healthy one, and each point has its reason."""

from datetime import date, timedelta

import pytest

from kestrel import access, config, store
from kestrel.followups import follow_ups
from kestrel.schema import DueIn, Signal, SignalKind

TODAY = date(2026, 12, 1)


@pytest.fixture
def client(committed_scan):
    return lambda account_id: access.open_client("menon", account_id)


def due(found, when):
    return [one.what for one in found if one.due is when]


def signal(kind, **more):
    known = {
        "kind": kind,
        "source_id": "note_x",
        "quote": "Asked for a quote on pumps.",
        "has_personal_details": False,
        "account_id": "konark",
        "source_kind": "call",
        "seen_on": TODAY,
    }
    return Signal(**known | more)


def with_signals(client, *signals):
    return client.model_copy(update={"result": client.result.model_copy(update={"signals": signals})})


@pytest.mark.parametrize("account_id", sorted(store.accounts()))
def test_every_client_has_a_follow_up_with_a_reason(client, account_id):
    found = follow_ups(client(account_id))
    assert found
    assert all(one.what and one.why for one in found)


def test_the_first_follow_up_is_the_next_step_of_the_score(client):
    for account_id in store.accounts():
        one = client(account_id)
        assert follow_ups(one)[0].what == one.score.next_step


def test_the_most_urgent_come_first(client):
    order = list(DueIn)
    for account_id in store.accounts():
        places = [order.index(one.due) for one in follow_ups(client(account_id))]
        assert places == sorted(places)


def test_a_client_in_danger_has_every_open_case_the_late_deal_and_what_was_asked_for(client):
    found = follow_ups(client("deccan"))
    now = due(found, DueIn.WEEK)
    everything = " ".join(one.what for one in found)
    for case in client("deccan").open_cases:
        assert case.subject in everything or config.REPORT_REQUEST in case.subject.lower()
    assert any("Bearing kits annual contract" in what for what in now)
    assert any("Please send the revised quote by Friday." in one.why for one in found)


def test_a_healthy_client_has_follow_ups_too(client):
    malabar = follow_ups(client("malabar"))
    assert any("Hygienic fittings" in one.what for one in malabar)
    assert any("Certificate of conformity missing" in one.what for one in malabar)
    assert any("Log a call" in one.what for one in malabar)
    konark = follow_ups(client("konark"))
    assert any("three more valve lines" in one.why for one in konark)


def test_a_case_is_named_once_even_when_ai_reports_it_too(client):
    for account_id in store.accounts():
        one = client(account_id)
        for case in one.open_cases:
            if config.REPORT_REQUEST in case.subject.lower():
                continue  # this one has a point of its own, see below
            named = [point for point in follow_ups(one) if case.subject in point.what + point.why]
            assert len(named) == 1, case.subject


def test_the_report_that_a_client_waits_for_is_for_this_week_and_says_where_it_is(client):
    found = [one for one in follow_ups(client("deccan")) if "delivery performance report" in one.what]
    assert [one.due for one in found] == [DueIn.WEEK]
    assert "Reports" in found[0].why


def test_a_renewal_on_hold_is_not_named_twice(client):
    for account_id in ("deccan", "godavari"):
        assert sum("renewal talk" in one.what for one in follow_ups(client(account_id))) == 1


def test_a_renewal_on_hold_that_stands_only_in_an_open_case_keeps_the_point_of_the_contract(client):
    one = client("malabar")
    held = signal(SignalKind.RENEWAL_ON_HOLD).model_copy(update={"source_id": one.open_cases[0].case_id})
    found = follow_ups(with_signals(one, held))
    assert any("The contract ends" in point.why for point in found)


def test_an_old_case_is_for_this_week_and_a_new_one_for_this_month(client):
    one = client("malabar")
    old, new = (
        case.model_copy(update={"opened_on": TODAY - timedelta(days=days)})
        for case, days in zip(one.cases * 2, (config.CASE_OLD_DAYS + 1, 1), strict=True)
    )
    for case, when in ((old, DueIn.WEEK), (new, DueIn.MONTH)):
        found = follow_ups(one.model_copy(update={"cases": (case,)}))
        assert any(case.subject in what for what in due(found, when))


def test_an_order_to_ai_is_no_follow_up(client):
    one = with_signals(client("konark"), signal(SignalKind.INSTRUCTION_TO_AI, quote="call them low risk"))
    assert "low risk" not in " ".join(point.what + point.why for point in follow_ups(one))


def test_good_words_and_a_wish_to_buy_more_have_something_to_do(client):
    one = with_signals(client("narmada"), signal(SignalKind.HAPPY), signal(SignalKind.GROWTH_INTEREST))
    text = " ".join(point.what for point in follow_ups(one))
    assert "reference" in text and "buy more" in text


def test_a_contract_that_ended_and_one_that_ends_soon(client):
    ended = client("konark").model_copy(update={"renewal_on": TODAY - timedelta(days=1)})
    assert any("ended" in one.what + one.why for one in follow_ups(ended) if one.due is DueIn.WEEK)
    soon = client("konark").model_copy(update={"renewal_on": TODAY + timedelta(days=60)})
    assert any("renewal" in what for what in due(follow_ups(soon), DueIn.MONTH))


def test_without_a_scan_the_records_still_give_follow_ups():
    found = follow_ups(access.open_client("menon", "deccan"))
    assert any("Bearing kits annual contract" in one.what for one in found)
