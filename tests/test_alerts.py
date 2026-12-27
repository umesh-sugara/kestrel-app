"""Who gets which alert, what it says, and how long an action keeps it quiet."""

from datetime import date, datetime, timedelta

import pytest

from kestrel import access, alerts, config, scan, store
from kestrel.schema import ActionKind, AlertAction, Band

TODAY = date(2026, 12, 1)


@pytest.fixture
def scanned():
    return scan.run(TODAY)


def act(kind, days_ago=0, band=Band.DANGER, user_id="shah"):
    """An action of the past, which no page can make."""
    noon = datetime(TODAY.year, TODAY.month, TODAY.day, 12, tzinfo=config.OFFICE_TIME)
    store.save_action(
        AlertAction(
            run_id="earlier",
            account_id="deccan",
            band=band,
            user_id=user_id,
            user_name=access.user(user_id).name,
            kind=kind,
            at=noon - timedelta(days=days_ago),
        )
    )


def clients(entries):
    return [alert.account_id for alert in entries]


# --- Who gets it ---


@pytest.mark.parametrize(
    ("user_id", "about"),
    [
        ("shah", ["deccan"]),  # Narmada has too little data, which is no alert
        ("nair", ["godavari"]),
        ("das", []),
        ("singh", []),
        ("kapoor", ["deccan"]),
        ("menon", ["deccan", "godavari"]),
        ("admin", ["deccan", "godavari"]),
    ],
)
def test_everybody_gets_only_the_own_clients_that_need_action(scanned, user_id, about):
    email = alerts.email_for(user_id)
    assert sorted(clients(email.alerts)) == about
    assert email.handled == ()
    assert email.to == access.user(user_id).name


def test_everybody_but_a_rep_hears_about_danger_only(scanned):
    softer = [
        result.model_copy(update={"score": result.score.model_copy(update={"band": Band.ATTENTION})})
        for result in scanned.results
    ]
    store.save_scan(scanned.model_copy(update={"results": softer}))
    assert sorted(clients(alerts.email_for("shah").alerts)) == ["deccan", "narmada"]
    for user_id in ("kapoor", "menon", "admin"):
        assert alerts.email_for(user_id).alerts == ()


def test_the_most_urgent_client_comes_first(scanned):
    first, second = alerts.email_for("menon").alerts
    gaps = {result.account_id: result.score.order_gap for result in scanned.results}
    assert gaps[first.account_id] < gaps[second.account_id]


def test_without_a_scan_there_is_no_alert():
    email = alerts.email_for("shah")
    assert (email.alerts, email.handled) == ((), ())


def test_an_unknown_user_gets_nothing(scanned):
    with pytest.raises(access.AccessDenied):
        alerts.email_for("nobody")


def test_an_alert_never_carries_the_note_that_somebody_wrote(scanned):
    access.record_action("shah", "deccan", ActionKind.DONE, "Their buyer is unhappy with us")
    [alert] = alerts.email_for("menon").handled
    assert alert.handled.kind is ActionKind.DONE and alert.handled.note == ""
    assert store.actions("deccan")[0].note == "Their buyer is unhappy with us"


# --- What it says ---


def test_the_email_says_how_bad_it_is_why_and_what_to_do(scanned):
    email = alerts.email_for("shah")
    [alert] = email.alerts
    assert email.subject == "1 client needs action"
    assert (alert.client, alert.band) == ("Deccan Steel Fabricators", Band.DANGER)
    assert alert.reasons == ("Orders 42% below own average",)
    assert alert.next_step.startswith("Call this week")
    assert alerts.email_for("menon").subject == "2 clients need action"


def test_a_warning_in_a_note_is_named_but_never_quoted(scanned, monkeypatch):
    deccan = next(result for result in scanned.results if result.account_id == "deccan")
    full = tuple(part.model_copy(update={"points": part.out_of}) for part in deccan.score.parts)
    score = deccan.score.model_copy(update={"parts": full, "lowered_by": "act_deccan_call"})
    others = [result for result in scanned.results if result is not deccan]
    store.save_scan(
        scanned.model_copy(update={"results": [deccan.model_copy(update={"score": score}), *others]})
    )
    [alert] = alerts.email_for("shah").alerts
    assert alert.reasons == ("A note or an email has a serious warning",)


def test_the_record_of_an_alert_has_no_field_for_words_of_a_client():
    about = {"account_id", "client", "owner", "territory", "band", "reasons", "next_step"}
    assert set(alerts.Alert.model_fields) == about | {"handled", "quiet_until"}


def test_the_email_says_who_looks_after_the_client(scanned):
    owners = {alert.client: (alert.owner, alert.territory) for alert in alerts.email_for("menon").alerts}
    assert owners["Deccan Steel Fabricators"] == ("R. Shah", "West-2")
    assert len(set(owners.values())) == 2


# --- How long an action keeps it quiet ---


@pytest.mark.parametrize("kind", config.QUIET_DAYS_AFTER)
def test_an_action_keeps_the_alert_quiet_for_some_days_and_not_longer(scanned, kind):
    days = config.QUIET_DAYS_AFTER[kind]
    act(kind, days_ago=days + 1)
    assert clients(alerts.email_for("shah").alerts) == ["deccan"]

    act(kind, days_ago=days)
    email = alerts.email_for("shah")
    assert email.alerts == ()
    [alert] = email.handled
    assert (alert.handled.kind, alert.handled.user_name) == (kind, "R. Shah")
    assert alert.quiet_until == TODAY


@pytest.mark.parametrize("kind", [ActionKind.DONE, ActionKind.WRONG])
def test_an_answer_counts_for_everybody_and_the_manager_reads_who_gave_it(scanned, kind):
    act(kind)
    email = alerts.email_for("menon")
    assert clients(email.alerts) == ["godavari"]
    [alert] = email.handled
    assert (alert.account_id, alert.handled.kind, alert.handled.user_name) == ("deccan", kind, "R. Shah")


def test_later_is_only_for_the_person_who_said_it(scanned):
    act(ActionKind.LATER, user_id="menon")
    assert clients(alerts.email_for("menon").handled) == ["deccan"]
    for colleague in ("shah", "kapoor"):
        email = alerts.email_for(colleague)
        assert (clients(email.alerts), email.handled) == (["deccan"], ())


def test_later_of_a_colleague_does_not_end_an_answer_for_everybody(scanned):
    act(ActionKind.DONE, days_ago=10)
    act(ActionKind.LATER, days_ago=8, user_id="menon")
    assert clients(alerts.email_for("shah").handled) == ["deccan"]


@pytest.mark.parametrize("before", [Band.ATTENTION, Band.GOOD, Band.NOT_ENOUGH_DATA])
def test_a_client_that_got_worse_is_reported_again_at_once(scanned, before):
    act(ActionKind.DONE, band=before)
    assert clients(alerts.email_for("shah").alerts) == ["deccan"]


def test_only_the_newest_answer_counts(scanned):
    act(ActionKind.WRONG, days_ago=20)
    assert alerts.email_for("shah").alerts == ()
    act(ActionKind.LATER, days_ago=10)
    assert clients(alerts.email_for("shah").alerts) == ["deccan"]


def test_a_checked_draft_is_no_answer_to_the_alert(scanned):
    act(ActionKind.DRAFT_CHECKED)
    assert clients(alerts.email_for("shah").alerts) == ["deccan"]
    act(ActionKind.DONE)
    act(ActionKind.DRAFT_CHECKED)
    assert alerts.email_for("shah").alerts == ()
