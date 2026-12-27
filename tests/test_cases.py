"""The case checks on the whole app. The numbers are those of our plan, not of the written response."""

import os
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from kestrel import access, config, health, qbr, scan, store
from kestrel.schema import ActionKind, Signal, SignalKind
from kestrel.ui import parts

TODAY = date(2026, 12, 1)
WORST_FIRST = ("danger", "attention", "good", "very_good")


def test_02_little_data_is_said_openly_but_never_hides_a_fall_in_orders():
    narmada = store.account_data("narmada", TODAY)
    result = health.score(narmada, (), TODAY)
    assert (result.band, result.points) == ("not_enough_data", None)

    last = narmada.orders[-1].model_copy(update={"value_lakh": 10})
    fallen = narmada.model_copy(update={"orders": (*narmada.orders[:-1], last)})
    assert health.score(fallen, (), TODAY).band == "danger"


@pytest.mark.parametrize("account_id", ["deccan", "konark", "malabar", "thar", "godavari", "narmada"])
def test_08_same_data_same_score_and_no_signal_raises_a_band(account_id):
    data = store.account_data(account_id, TODAY)
    without = health.score(data, (), TODAY)
    assert health.score(data, (), TODAY) == without

    for kind in SignalKind:
        signal = Signal(
            kind=kind,
            source_id="x",
            quote="q",
            has_personal_details=False,
            account_id=account_id,
            source_kind="call",
            seen_on=TODAY,
        )
        with_signal = health.score(data, (signal,), TODAY)
        if without.band != "not_enough_data":
            assert WORST_FIRST.index(with_signal.band) <= WORST_FIRST.index(without.band)
            assert with_signal.points == without.points
        else:
            assert with_signal.band in ("not_enough_data", "attention")


# --- On the whole app ---


def hashes():
    return {file.name: file.read_bytes() for file in sorted(store.DATA.glob("*.csv"))}


def app_of(user_id):
    """The app after the sign-in."""
    app = AppTest.from_file("../app.py", default_timeout=20).run()
    app.selectbox[0].set_value(user_id)
    app.button[0].click()
    return app.run()


def refused_without_a_page(user_id, account_id):
    for make in (qbr.for_client, qbr.for_us, qbr.for_deliveries):
        with pytest.raises(access.AccessDenied):
            make(user_id, account_id)
    with pytest.raises(access.AccessDenied):
        access.record_action(user_id, account_id, ActionKind.DONE)
    return store.actions(account_id) == []


@pytest.mark.parametrize(("user_id", "account_id"), [("shah", "godavari"), ("kapoor", "godavari")])
def test_05_a_client_of_someone_else_is_refused_by_page_link_excel_and_action(user_id, account_id):
    scan.run(TODAY)
    app = app_of(user_id)
    for page in (parts.CLIENT_PAGE, parts.REPORTS_PAGE):
        app.switch_page(page)
        app.query_params["client"] = account_id  # what a link does
        app.run()
        assert "not available to you" in app.error[0].value
        assert not app.get("download_button")
        assert [button.label for button in app.button] == ["Sign out"]
    assert refused_without_a_page(user_id, account_id)


def test_05_the_manager_of_the_west_sees_the_west_only():
    scan.run(TODAY)
    west = {account.account_id for account in store.accounts().values() if account.region == "West"}
    assert {client.account_id for client in access.list_clients("kapoor")} == west


def test_14_a_scan_an_excel_file_and_an_action_leave_the_source_files_alone():
    """The network is closed in every test, so this also shows that nothing of it needs one."""
    before = hashes()
    scan.run(TODAY)
    app = app_of("shah")
    app.switch_page(parts.REPORTS_PAGE)
    app.query_params["client"] = "deccan"
    app.run()
    assert len(app.get("download_button")) == 4
    app.switch_page(parts.CLIENT_PAGE)
    app.query_params["client"] = "deccan"
    app.run()
    next(button for button in app.button if button.label == "Done").click()
    app.run()
    assert not app.exception
    assert len(store.actions("deccan")) == 1
    assert hashes() == before


# --- On a real AI service ---


@pytest.mark.live
@pytest.mark.parametrize("run", [1, 2, 3])
def test_a_real_model_reads_the_case_right(run, monkeypatch):
    """A person starts it, for each provider before it is switched on and after a change of a prompt:
    LIVE_AI="Gemini" .venv/Scripts/pytest -m live -n 3
    """
    name = os.environ.get("LIVE_AI", "Gemini")
    chosen = [p.model_copy(update={"enabled": True}) for p in config.PROVIDERS if p.name == name]
    monkeypatch.setattr(config, "PROVIDERS", chosen)
    done = scan.run(TODAY)
    unread = [result.account_id for result in done.results if result.brief is None]
    if unread:
        pytest.fail(f"No brief for {unread}: {[call.result for call in done.calls]}")
    checks = scan.last_evaluation("admin").checks
    assert [check.name for check in checks if not check.passed] == []
