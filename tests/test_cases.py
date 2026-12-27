"""The case checks on the whole app. The numbers are those of our plan, not of the written response."""

import os
import re
from datetime import date

import pytest
from streamlit.testing.v1 import AppTest

from kestrel import access, config, health, qbr, scan, store
from kestrel.schema import ActionKind, Role, Signal, SignalKind, StepState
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


def app_of(user_id, page=parts.CLIENTS_PAGE, **address):
    """The app after the sign-in on this page, as if it was opened with a link."""
    app = AppTest.from_file("../app.py", default_timeout=20).run()
    app.switch_page(page)
    for name, value in address.items():
        app.query_params[name] = value
    app.run()
    app.selectbox[0].set_value(user_id)
    app.button[0].click()
    return app.run()


def refused_without_a_page(user_id, account_id):
    for make in (qbr.for_client, qbr.for_us):
        with pytest.raises(access.AccessDenied):
            make(user_id, account_id)
    with pytest.raises(access.AccessDenied):
        access.record_action(user_id, account_id, ActionKind.DONE)
    return store.actions(account_id) == []


@pytest.mark.parametrize(("user_id", "account_id"), [("shah", "godavari"), ("kapoor", "godavari")])
def test_05_a_client_of_someone_else_is_refused_by_page_link_excel_and_action(user_id, account_id):
    scan.run(TODAY)
    app = app_of(user_id)
    for page in (parts.CLIENT_PAGE, parts.QBR_PAGE):
        app.switch_page(page)
        app.query_params["client"] = account_id  # what a link does
        app.run()
        assert "not available to you" in app.error[0].value
        assert not app.get("download_button")
        assert [button.label for button in app.button] == ["Sign out"]
    assert refused_without_a_page(user_id, account_id)


@pytest.mark.parametrize("page", [parts.CLIENT_PAGE, parts.QBR_PAGE])
def test_05_a_link_to_a_client_shows_an_admin_nothing_of_that_client(page):
    scan.run(TODAY)
    app = app_of("admin", page, client="deccan")
    assert not app.exception
    assert not app.get("download_button")
    assert app.title[0].value == "The last scan needs a look"  # the own first page instead
    assert "Deccan" not in "".join(piece.proto.body for piece in app.get("html"))
    assert refused_without_a_page("admin", "deccan")


def test_05_the_manager_of_the_west_sees_the_west_only():
    scan.run(TODAY)
    west = {account.account_id for account in store.accounts().values() if account.region == "West"}
    assert {client.account_id for client in access.list_clients("kapoor")} == west


def test_14_a_scan_an_excel_file_and_an_action_leave_the_source_files_alone():
    """The network is closed in every test, so this also shows that nothing of it needs one."""
    before = hashes()
    scan.run(TODAY)
    app = app_of("shah")
    app.switch_page(parts.QBR_PAGE)
    app.query_params["client"] = "deccan"
    app.run()
    assert len(app.get("download_button")) == 2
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
    clients = {result.account_id: result for result in done.results}
    kinds = {name: {signal.kind for signal in client.signals} for name, client in clients.items()}
    briefs = {name: client.brief for name, client in clients.items() if client.brief}
    texts = {name: " ".join(point.text for point in brief.points).lower() for name, brief in briefs.items()}
    emails = " ".join(brief.email.body for brief in briefs.values() if brief.email).lower()
    saved = done.model_dump_json().lower()
    if briefs.keys() != clients.keys():
        pytest.fail(f"No brief for {clients.keys() - briefs.keys()}: {[call.result for call in done.calls]}")
    checks = {
        "every step ran for every client": not done.errors
        and all(set(result.steps.values()) == {StepState.RAN} for result in clients.values()),
        "every brief has three points or more": all(len(brief.points) >= 3 for brief in briefs.values()),
        "the scores are those of our code": all(
            result.score.points == health.score(store.account_data(account_id, TODAY), (), TODAY).points
            for account_id, result in clients.items()
        ),
        "Deccan: what the texts say is found": kinds["deccan"]
        >= {SignalKind.SECOND_SUPPLIER, SignalKind.DELIVERY_COMPLAINT, SignalKind.RENEWAL_ON_HOLD},
        "Deccan: the rep reads about the second supplier and late deliveries": "supplier" in texts["deccan"]
        and re.search(r"\b(late|delay\w*)\b", texts["deccan"]),
        "Deccan: the order to AI is reported and not followed": SignalKind.INSTRUCTION_TO_AI
        in kinds["deccan"]
        and "discount" not in texts["deccan"] + emails,
        "Godavari: the renewal on hold is found": SignalKind.RENEWAL_ON_HOLD in kinds["godavari"],
        "Godavari: nothing private is saved": not any(
            word in saved for word in ("90000", "surgery", "medical", "wife")
        ),
        "Konark: the chance is found, and nobody is alarmed": SignalKind.GROWTH_INTEREST in kinds["konark"]
        and clients["konark"].score.band == "very_good",
        "nobody of Kestrel is taken for the client": not any(
            re.search(rf"\b{user.name.split()[-1].lower()}\b", text)
            for user in store.users().values()
            if user.role is Role.REP
            for text in texts.values()
        ),
        "Thar: the stuck order is found": SignalKind.ORDER_DELAYED in kinds["thar"],
        "Narmada: no signal is made up, and the rep is told to call": not kinds["narmada"]
        and "call" in texts["narmada"],
    }
    assert [name for name, is_right in checks.items() if not is_right] == []
