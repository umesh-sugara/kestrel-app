"""The score is plain arithmetic: the points and limits of `config.py`, and the edges."""

from datetime import date, timedelta

import pytest

from kestrel import health, store
from kestrel.schema import Account, AccountData, Activity, Band, Case, Opportunity, QuarterOrders, Signal

TODAY = date(2026, 12, 1)
ACCOUNT = Account(
    origin="synthetic",
    account_id="a",
    name="A",
    territory="West-1",
    owner_id="u",
    renewal_on=date(2027, 6, 30),
)
ENDS = (date(2026, 2, 28), date(2026, 5, 31), date(2026, 8, 31), date(2026, 11, 30))


def test_a_next_step_never_shows_a_phone_number_from_the_name_of_a_deal():
    data = store.account_data("thar", TODAY)
    deal = data.opportunities[0].model_copy(update={"name": "Kiln parts, call 90000 00000"})
    data = data.model_copy(update={"opportunities": (deal,)})
    assert health.score(data, [], TODAY).next_step.endswith("for Kiln parts, call [phone removed]")


def client(orders=(100, 100, 100, 100), open_cases=0, deal_closes=(), last_note=None, stage="Commit"):
    """A made-up client. A quiet one by default: no note, no case, no deal."""
    return AccountData(
        account=ACCOUNT,
        orders=[
            QuarterOrders(
                origin="synthetic",
                orders_id=f"o{i}",
                account_id="a",
                quarter=f"Q{i}",
                ends_on=end,
                value_lakh=v,
            )
            for i, (end, v) in enumerate(zip(ENDS[-len(orders) :], orders, strict=True) if orders else (), 1)
        ],
        cases=[
            Case(origin="synthetic", case_id=f"c{i}", account_id="a", subject="Late", opened_on=TODAY)
            for i in range(open_cases)
        ],
        activities=[
            Activity(
                origin="synthetic",
                activity_id="n1",
                account_id="a",
                kind="call",
                happened_on=last_note,
                body="Hello",
            )
        ]
        if last_note
        else [],
        opportunities=[
            Opportunity(
                origin="synthetic",
                opportunity_id=f"d{i}",
                account_id="a",
                name="Deal",
                stage=stage,
                value_lakh=5,
                close_on=close_on,
            )
            for i, close_on in enumerate(deal_closes, 1)
        ],
    )


def signal(kind, source_id="n1"):
    return Signal(
        kind=kind,
        source_id=source_id,
        quote="q",
        has_personal_details=False,
        account_id="a",
        source_kind="call",
        seen_on=TODAY,
    )


@pytest.mark.parametrize(
    ("account_id", "change", "points", "band"),
    [
        ("deccan", -42, 10, "danger"),
        ("godavari", -56, 10, "danger"),
        ("thar", -10, 75, "good"),
        ("malabar", -1, 95, "very_good"),
        ("konark", 22, 100, "very_good"),
        ("narmada", 7, None, "not_enough_data"),
    ],
)
def test_the_six_clients_match_the_plan(account_id, change, points, band):
    result = health.score(store.account_data(account_id, TODAY), (), TODAY)
    assert (round(result.order_change * 100), result.points, result.band) == (change, points, band)


def test_a_note_about_a_second_supplier_warns_before_the_numbers_do():
    day = date(2026, 10, 14)
    data = store.account_data("deccan", day)
    without = health.score(data, (), day)
    with_note = health.score(data, (signal("second_supplier", "note_deccan_1"),), day)
    assert (without.points, without.band) == (57, "attention")
    assert (with_note.points, with_note.band, with_note.lowered_by) == (57, "danger", "note_deccan_1")


@pytest.mark.parametrize(
    ("last_quarter", "orders_points"), [(120, 60), (95, 60), (72.5, 30), (50, 0), (10, 0), (0, 0)]
)
def test_order_points_fall_from_5_to_50_percent(last_quarter, orders_points):
    result = health.score(client((100, 100, 100, last_quarter)), (), TODAY)
    assert result.parts[0].points == pytest.approx(orders_points)


@pytest.mark.parametrize(("open_cases", "points"), [(0, 25), (1, 20), (5, 0), (8, 0)])
def test_each_open_case_costs_5_points(open_cases, points):
    assert health.score(client(open_cases=open_cases), (), TODAY).parts[1].points == points


@pytest.mark.parametrize(("days_late", "points"), [(-10, 15), (0, 15), (1, 7), (30, 7), (31, 0)])
def test_a_deal_loses_points_after_its_close_date(days_late, points):
    data = client(deal_closes=[TODAY - timedelta(days=days_late)])
    assert health.score(data, (), TODAY).parts[2].points == points


def test_the_most_overdue_deal_counts():
    deals = health.score(client(deal_closes=[date(2027, 1, 31), date(2026, 9, 30)]), (), TODAY).parts[2]
    assert (deals.points, deals.evidence_ids) == (0, ("d2",))


@pytest.mark.parametrize("stage", ["Closed Won", "Closed Lost"])
def test_a_closed_deal_is_neither_late_nor_a_sign_of_contact(stage):
    result = health.score(client(deal_closes=[date(2026, 6, 1)], stage=stage), (), TODAY)
    assert [part.name for part in result.parts] == ["orders", "support"]
    assert result.band == "not_enough_data"


def test_an_open_deal_is_enough_contact():
    assert health.score(client(deal_closes=[date(2027, 1, 31)]), (), TODAY).band == "very_good"


def test_without_a_deal_that_part_is_not_counted():
    result = health.score(client(open_cases=5), (), TODAY)
    assert [part.name for part in result.parts] == ["orders", "support"]
    assert result.points == round(100 * 60 / 85)


@pytest.mark.parametrize(("days_ago", "band"), [(90, "very_good"), (91, "not_enough_data")])
def test_a_client_is_quiet_after_90_days_without_contact(days_ago, band):
    data = client(last_note=TODAY - timedelta(days=days_ago))
    assert health.score(data, (), TODAY).band == band


def test_a_new_client_without_order_history_is_not_called_healthy():
    for orders in ((), (100,), (0, 0, 0, 50)):
        result = health.score(client(orders, last_note=TODAY), (), TODAY)
        assert (result.band, result.points, result.order_change) == ("not_enough_data", None, None)


def test_the_score_says_which_data_is_missing():
    assert health.score(client(last_note=TODAY), (), TODAY).missing == ()
    assert health.score(client((100,), open_cases=1), (), TODAY).missing == (
        "No earlier orders to compare with",
        "No call or email logged in the last 90 days",
    )


def test_missing_order_history_does_not_hide_open_cases():
    assert health.score(client((100,), open_cases=4), (), TODAY).band == "danger"


def test_an_old_serious_note_is_not_hidden_by_a_quiet_period():
    data = client(last_note=TODAY - timedelta(days=120))
    result = health.score(data, (signal("second_supplier"),), TODAY)
    assert (result.band, result.lowered_by) == ("attention", "n1")


def test_only_the_reason_of_a_changed_band_is_named():
    result = health.score(client((100, 100, 100, 40), open_cases=5), (signal("second_supplier"),), TODAY)
    assert (result.band, result.lowered_by) == (Band.DANGER, None)


@pytest.mark.parametrize("last_quarter", [100, 100.4, 99.6])
def test_orders_that_did_not_change_are_not_called_above_or_below(last_quarter):
    result = health.score(client((100, 100, 100, last_quarter)), (), TODAY)
    assert result.parts[0].reason == "Orders same as own average"


def test_reasons_are_sentences_with_their_evidence():
    parts = health.score(store.account_data("deccan", TODAY), (), TODAY).parts
    assert [part.reason for part in parts] == [
        "Orders 42% below own average",
        "5 open cases",
        "Deal 62 days past its close date",
    ]
    assert parts[0].evidence_ids == ("ord_deccan_q1", "ord_deccan_q2", "ord_deccan_q3", "ord_deccan_q4")
    assert parts[1].evidence_ids == tuple(f"case_deccan_{i}" for i in range(1, 6))
    assert parts[2].evidence_ids == ("opp_deccan",)


@pytest.mark.parametrize(
    ("account_id", "gap"), [("deccan", -15.3), ("thar", -5.3), ("godavari", -5.0), ("konark", 4.3)]
)
def test_the_gap_in_lakh_shows_where_the_most_money_is_lost(account_id, gap):
    assert health.score(store.account_data(account_id, TODAY), (), TODAY).order_gap == pytest.approx(
        gap, abs=0.05
    )


def test_a_client_without_order_history_has_no_gap():
    assert health.score(client((100,), last_note=TODAY), (), TODAY).order_gap is None


@pytest.mark.parametrize(
    ("account_id", "step"),
    [
        ("deccan", "Call this week: ask why orders fell and bring answers on 5 open cases"),
        ("godavari", "Call this week: ask why orders fell and bring answers on 3 open cases"),
        ("thar", "Agree a new close date for Kiln maintenance parts"),
        ("malabar", "Start the renewal talk, the contract ends on 31 January 2027"),
        ("konark", "Nothing urgent. Keep in touch"),
        ("narmada", "Call to hear how things are, then log the call"),
    ],
)
def test_every_client_gets_a_next_step(account_id, step):
    assert health.score(store.account_data(account_id, TODAY), (), TODAY).next_step == step


def test_a_band_lowered_by_a_note_asks_about_that_note():
    result = health.score(client(last_note=TODAY), (signal("second_supplier"),), TODAY)
    assert result.next_step == "Call this week: ask about the warning in the last notes"


def test_a_wish_to_buy_more_is_the_next_step_when_nothing_else_waits():
    wish = (signal("growth_interest"),)
    step = "They want to buy more. Reply this week"
    assert health.score(client(last_note=TODAY), wish, TODAY).next_step == step
    assert health.score(client(last_note=TODAY, open_cases=1), wish, TODAY).next_step == (
        "Close the 1 open case, then reply to their wish to buy more"
    )


def test_a_wish_to_buy_more_does_not_push_a_warning_aside():
    signals = (signal("growth_interest"), signal("second_supplier"))
    assert health.score(client(last_note=TODAY), signals, TODAY).next_step.startswith("Call this week")


def test_an_open_case_is_the_next_step_of_a_healthy_client():
    assert health.score(client(last_note=TODAY, open_cases=1), (), TODAY).next_step == "Close the 1 open case"


def test_a_contract_that_already_ended_is_said_as_it_is():
    ended = ACCOUNT.model_copy(update={"renewal_on": date(2026, 11, 20)})
    data = client(last_note=TODAY).model_copy(update={"account": ended})
    step = health.score(data, (), TODAY).next_step
    assert step == "Settle the renewal, the contract ended on 20 November 2026"
