"""Who may see which client. Every page, the QBR and the alerts depend on this."""

import sqlite3
from datetime import date, timedelta

import pytest

from kestrel import access, config, scan, store
from kestrel.schema import ActionKind, CallResult, Role, ScanError, StepState, User

TODAY = date(2026, 12, 1)
ALL = {"deccan", "konark", "malabar", "thar", "godavari", "narmada"}
SEES = {
    "shah": {"deccan", "narmada"},
    "das": {"konark"},
    "nair": {"malabar", "godavari"},  # South-1 and South-3
    "singh": {"thar"},
    "kapoor": {"deccan", "narmada"},  # manager of the West
    "menon": ALL,
    "admin": ALL,
}


@pytest.fixture
def loaded(monkeypatch):
    """The clients whose records were opened, in order."""
    opened, real = [], store.account_data

    def account_data(account_id, as_of):
        opened.append(account_id)
        return real(account_id, as_of)

    monkeypatch.setattr(store, "account_data", account_data)
    return opened


def test_the_table_above_covers_every_user():
    assert SEES.keys() == store.users().keys()


@pytest.mark.parametrize("user_id", SEES)
def test_the_list_has_only_own_clients_and_opens_no_other_records(user_id, loaded):
    assert {client.account_id for client in access.list_clients(user_id)} == SEES[user_id]
    assert set(loaded) == SEES[user_id]


@pytest.mark.parametrize("user_id", SEES)
def test_opening_a_client_follows_the_same_rule(user_id, loaded):
    for account_id in ALL:
        if account_id in SEES[user_id]:
            assert access.open_client(user_id, account_id).account_id == account_id
        else:
            with pytest.raises(access.AccessDenied):
                access.open_client(user_id, account_id)
    assert set(loaded) == SEES[user_id]


def test_a_refusal_does_not_tell_whether_the_client_exists():
    messages = set()
    for user_id, account_id in [("shah", "godavari"), ("shah", "no_such_client"), ("nobody", "deccan")]:
        with pytest.raises(access.AccessDenied) as error:
            access.open_client(user_id, account_id)
        messages.add(str(error.value))
    assert len(messages) == 1


def test_an_unknown_user_gets_no_list():
    for user_id in ("nobody", "", None):
        with pytest.raises(access.AccessDenied):
            access.list_clients(user_id)


@pytest.mark.parametrize(
    ("role", "areas"),
    [(Role.REP, ()), (Role.REP, ("West",)), (Role.MANAGER, ()), (Role.MANAGER, ("West-2",))],
)
def test_a_missing_or_wrong_area_shows_nothing(role, areas, monkeypatch):
    user = User(origin="synthetic", user_id="u", name="U", role=role, areas=areas)
    monkeypatch.setattr(store, "users", lambda: {"u": user})
    assert access.list_clients("u") == []


def give_deccan_to(owner_id, monkeypatch):
    accounts = store.accounts()
    accounts["deccan"] = accounts["deccan"].model_copy(update={"owner_id": owner_id})
    monkeypatch.setattr(store, "accounts", lambda: accounts)


def test_the_territory_decides_and_not_the_owner(monkeypatch):
    give_deccan_to("das", monkeypatch)  # a rep of East-1, while the client is in West-2
    assert {view.account_id: view.owner for view in access.list_clients("shah")} == {
        "deccan": "S. Das",
        "narmada": "R. Shah",
    }
    with pytest.raises(access.AccessDenied):
        access.open_client("das", "deccan")


def test_an_owner_who_left_does_not_hide_the_client(monkeypatch):
    give_deccan_to("left_the_company", monkeypatch)
    assert access.open_client("kapoor", "deccan").owner == "Unknown"
    assert len(access.list_clients("kapoor")) == 2


def test_a_view_has_the_numbers_and_the_saved_score():
    scan.run(TODAY)
    view = access.open_client("shah", "deccan")
    assert (view.name, view.territory, view.owner) == ("Deccan Steel Fabricators", "West-2", "R. Shah")
    assert (view.as_of, len(view.orders)) == (TODAY, 4)
    assert (view.score.points, view.score.band) == (10, "danger")


def test_a_view_never_carries_the_text_of_a_note():
    scan.run(TODAY)
    everything = "".join(view.model_dump_json() for view in access.list_clients("menon"))
    notes = [note.body for client in ALL for note in store.account_data(client, TODAY).activities]
    assert len(notes) == 5
    for note in notes:
        assert note[:25] not in everything


def test_a_view_names_every_call_and_email_and_where_it_comes_from():
    view = access.open_client("shah", "deccan")
    assert [(text.kind, text.happened_on, text.origin) for text in view.logged] == [
        ("call", date(2026, 10, 14), "case"),
        ("email", date(2026, 11, 27), "case"),
    ]
    assert (view.origin, access.open_client("shah", "narmada").logged) == ("case", ())


def test_a_client_without_a_score_is_still_listed():
    assert [view.score for view in access.list_clients("shah")] == [None, None]
    done = scan.run(TODAY, save=False)
    store.save_scan(done.model_copy(update={"results": done.results[:1]}))
    assert {view.account_id: view.score is None for view in access.list_clients("shah")} == {
        "deccan": False,
        "narmada": True,
    }


def test_the_most_urgent_client_comes_first():
    scan.run(TODAY)
    order = [view.account_id for view in access.list_clients("menon")]
    assert set(order[:2]) == {"deccan", "godavari"}  # danger
    assert order[2] == "narmada"  # nobody knows how it is
    assert set(order[3:]) == {"thar", "malabar", "konark"}


# --- What a user did about a client ---


def actions(user_id, account_id):
    return access.open_client(user_id, account_id).actions


@pytest.mark.parametrize("user_id", [*SEES, "nobody"])
def test_only_who_may_see_a_client_can_act_on_it(user_id):
    scan.run(TODAY)
    for account_id in [*ALL, "no_such_client"]:
        if account_id in SEES.get(user_id, ()):
            access.record_action(user_id, account_id, ActionKind.DONE)
            assert [action.user_id for action in actions(user_id, account_id)] == [user_id]
        else:
            with pytest.raises(access.AccessDenied):
                access.record_action(user_id, account_id, ActionKind.DONE)
            assert store.actions(account_id) == []


def test_an_action_keeps_the_scan_the_health_and_the_name():
    done = scan.run(TODAY)
    access.record_action("kapoor", "deccan", ActionKind.LATER, "  They are closed this week ")
    [action] = actions("shah", "deccan")
    assert (action.run_id, action.band) == (done.run_id, "danger")
    assert action.user_name == store.users()["kapoor"].name
    assert (action.kind, action.note) == ("later", "They are closed this week")
    assert action.at.utcoffset() == config.OFFICE_TIME.utcoffset(None)


def test_the_newest_action_comes_first_and_a_double_click_counts_once():
    scan.run(TODAY)
    for kind in (ActionKind.DONE, ActionKind.DONE, ActionKind.LATER, ActionKind.DONE):
        access.record_action("shah", "deccan", kind)
    access.record_action("shah", "deccan", ActionKind.DONE, "Called them")
    assert [(action.kind, action.note) for action in actions("shah", "deccan")] == [
        ("done", "Called them"),
        ("done", ""),
        ("later", ""),
        ("done", ""),
    ]


def test_the_same_answer_on_another_day_is_a_new_one(monkeypatch):
    scan.run(TODAY)
    access.record_action("shah", "deccan", ActionKind.DONE)
    [first] = actions("shah", "deccan")
    saved = []
    monkeypatch.setattr(store, "save_action", saved.append)
    yesterday = first.model_copy(update={"at": first.at - timedelta(days=1)})
    monkeypatch.setattr(store, "actions", lambda _: [yesterday])
    access.record_action("shah", "deccan", ActionKind.DONE)
    assert [action.kind for action in saved] == [ActionKind.DONE]


@pytest.mark.parametrize("note", ["Ask Mr Reddy on 90000 00001", "He is in hospital until May"])
def test_a_private_detail_in_a_note_is_not_saved(note, saved):
    scan.run(TODAY)
    access.record_action("shah", "deccan", ActionKind.DONE, note)
    [action] = actions("shah", "deccan")
    assert "removed]" in action.note
    content = (saved / "kestrel.db").read_bytes()
    assert b"90000 00001" not in content and b"hospital" not in content


def test_a_long_note_is_cut():
    scan.run(TODAY)
    access.record_action("shah", "deccan", ActionKind.DONE, "x" * 5000)
    assert len(actions("shah", "deccan")[0].note) == config.NOTE_LENGTH


def test_without_a_result_there_is_nothing_to_act_on():
    with pytest.raises(access.NoResult, match="no result for this client"):
        access.record_action("shah", "deccan", ActionKind.DONE)
    assert store.actions("deccan") == []


def test_actions_stay_when_the_scan_and_the_source_files_are_loaded_again():
    scan.run(TODAY)
    access.record_action("shah", "deccan", ActionKind.DONE)
    before = actions("shah", "deccan")
    scan.run(TODAY)
    store.load_sources()
    assert actions("shah", "deccan") == before


@pytest.mark.parametrize("change", ["UPDATE actions SET kind = 'wrong'", "DELETE FROM actions"])
def test_the_database_refuses_to_change_an_action(change):
    scan.run(TODAY)
    access.record_action("shah", "deccan", ActionKind.DONE)
    with pytest.raises(sqlite3.IntegrityError, match="only added"), store._database() as db:
        db.execute(change)
    assert [action.kind for action in store.actions("deccan")] == ["done"]


# --- The report for the admin ---


@pytest.mark.parametrize("user_id", [*sorted(SEES.keys() - {"admin"}), "nobody"])
def test_only_an_admin_gets_the_report_of_a_scan(user_id, monkeypatch):
    scan.run(TODAY)
    monkeypatch.setattr(store, "latest_scan", lambda: pytest.fail("The scan was read"))
    monkeypatch.setattr(store, "scan_days", lambda: pytest.fail("The scan was read"))
    for closed in (access.last_report, access.unreadable_scans):
        with pytest.raises(access.AccessDenied):
            closed(user_id)


def test_the_report_counts_what_happened(fake_ai):
    fake_ai.answer = lambda provider, _: 401 if provider == "Ollama Cloud" else 503
    scan.run(TODAY)
    report = access.last_report("admin")
    assert (report.clients, report.unread, report.briefs, report.dropped) == (6, 5, 0, 0)
    first = report.providers["Ollama Cloud"]
    assert (first.calls, first.failed) == (2, {CallResult.REJECTED: 2})  # after two steps it is left out
    assert report.providers["Gemini"].failed == {CallResult.SERVER_ERROR: 2}
    assert report.stopped == {StepState.FAILED: 6}


def test_the_report_adds_up_tokens_and_time(fake_ai):
    fake_ai.by_step()
    done = scan.run(TODAY)
    report = access.last_report("admin")
    use = report.providers["Ollama Cloud"]
    assert (use.calls, use.failed) == (len(done.calls), {})
    assert (use.tokens_in, use.tokens_out) == (100 * use.calls, 20 * use.calls)
    assert use.seconds == pytest.approx(sum(call.seconds for call in done.calls))
    assert report.finished_at == done.finished_at


def test_the_report_has_nothing_about_a_client_but_the_id_of_a_failed_one(monkeypatch):
    done = scan.run(TODAY)
    error = ScanError(account_id="godavari", kind="ValueError")
    text = access.report(done.model_copy(update={"errors": (error,)})).model_dump_json()
    assert "godavari" in text
    words = [account.name for account in store.accounts().values()] + ["danger", "deccan", "Orders 42%"]
    assert not [word for word in words if word in text]


def test_the_admin_is_told_about_a_newer_scan_that_cannot_be_read():
    scan.run(date(2026, 10, 14))
    scan.run(TODAY)
    assert access.unreadable_scans("admin") == []
    with store._database() as db:
        db.execute("UPDATE results SET record = 'broken' WHERE as_of = ?", (TODAY.isoformat(),))
    assert access.last_report("admin").as_of == date(2026, 10, 14)
    assert access.unreadable_scans("admin") == [TODAY]


def test_before_the_first_scan_there_is_no_report():
    assert access.last_report("admin") is None
    assert access.unreadable_scans("admin") == []
