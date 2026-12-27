"""The source files reach the database complete, and a wrong file changes nothing in it."""

import sqlite3
from collections import Counter
from datetime import date

import pytest

from kestrel import store
from kestrel.schema import Case

TODAY = date(2026, 12, 1)


def replace(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new, 1), encoding="utf-8")


def test_all_records_of_the_case_are_there():
    store.load_sources()
    clients = [store.account_data(account_id, TODAY) for account_id in store.accounts()]
    count = Counter()
    for client in clients:
        for name in ("orders", "deliveries", "cases", "activities", "opportunities"):
            count[name] += len(getattr(client, name))
    assert count == {"orders": 24, "deliveries": 27, "cases": 11, "activities": 5, "opportunities": 5}
    assert len(clients) == 6
    assert len(store.users()) == 7


def test_every_owner_covers_the_territory_of_the_client():
    users = store.users()
    for account in store.accounts().values():
        assert account.territory in users[account.owner_id].areas


def test_made_up_deliveries_agree_with_the_late_delivery_cases():
    deliveries = store.account_data("deccan", TODAY).deliveries
    late = [d.delivery_id for d in deliveries if d.delivered_on > d.promised_on >= date(2026, 9, 1)]
    assert late == ["del_7688", "del_7709", "del_7731", "del_7802"]


def test_an_earlier_day_does_not_know_what_came_later():
    client = store.account_data("deccan", date(2026, 10, 14))
    assert [o.quarter for o in client.orders] == ["Q1", "Q2", "Q3"]
    assert [c.case_id for c in client.cases] == ["case_deccan_1"]
    assert [a.activity_id for a in client.activities] == ["note_deccan_1"]
    assert client.deliveries[-1].delivery_id == "del_7731"
    assert client.deliveries[-1].delivered_on is None


def test_a_case_closed_later_was_still_open_on_the_earlier_day(copied_data):
    replace(copied_data / "cases.csv", "shipped,2026-10-21,,", "shipped,2026-10-21,2026-11-10,")
    store.load_sources()

    def closed_on(day):
        return {c.case_id: c.closed_on for c in store.account_data("deccan", day).cases}["case_deccan_2"]

    assert closed_on(date(2026, 11, 1)) is None
    assert closed_on(TODAY) == date(2026, 11, 10)


@pytest.mark.parametrize(
    ("file", "old", "new", "message"),
    [
        ("cases.csv", "case_deccan_1,deccan,", "case_deccan_1,decan,", "unknown account_id 'decan'"),
        ("accounts.csv", "East-1,das", "East-1,dass", "accounts.csv: unknown owner_id 'dass'"),
        ("cases.csv", "case_deccan_2", "case_deccan_1", "'case_deccan_1' is used twice"),
        ("opportunities.csv", "opp_thar", "case_thar_1", "'case_thar_1' is used twice"),
        (
            "quarter_orders.csv",
            "2026-05-31",
            "2026-02-28",
            "two rows for the quarter that ends on 2026-02-28",
        ),
        ("users.csv", "shah,R. Shah,rep,West-2", "shah,R. Shah", "users.csv, line 2: the row is incomplete"),
        ("users.csv", "rep,East-1", "rep,East-1,extra", "users.csv, line 3: the row has too many cells"),
        ("cases.csv", "closed_on,", "", "cases.csv: the columns must be"),
        ("quarter_orders.csv", "2026-02-28,42", "2026-02-28,", "quarter_orders.csv, line 2: value_lakh"),
        ("quarter_orders.csv", "2026-02-28,42", "28 Feb,42", "quarter_orders.csv, line 2: ends_on"),
        ("quarter_orders.csv", "2026-02-28,42", "2026-02-28,-42", "quarter_orders.csv, line 2: value_lakh"),
    ],
)
def test_bad_data_stops_with_a_clear_message(copied_data, file, old, new, message):
    before = store.account_data("deccan", TODAY), store.users()
    replace(copied_data / file, old, new)
    with pytest.raises(store.DataError) as error:
        store.load_sources()
    assert message in str(error.value)
    assert (store.account_data("deccan", TODAY), store.users()) == before


def test_a_second_user_with_the_same_id_never_gets_in(copied_data):
    with open(copied_data / "users.csv", "a", encoding="utf-8") as handle:
        handle.write("synthetic,shah,Second Shah,head,\n")
    with pytest.raises(store.DataError, match="is used twice"):
        store.users()


def test_the_pages_see_a_changed_file_only_after_a_load(copied_data):
    assert store.accounts()["deccan"].name == "Deccan Steel Fabricators"
    replace(copied_data / "accounts.csv", "Deccan Steel Fabricators", "Deccan Steel")
    assert store.accounts()["deccan"].name == "Deccan Steel Fabricators"
    store.load_sources()
    assert store.accounts()["deccan"].name == "Deccan Steel"


def test_the_database_itself_refuses_a_record_of_an_unknown_client():
    case = Case(origin="synthetic", case_id="x", account_id="nobody", subject="?", opened_on=TODAY)
    with pytest.raises(sqlite3.IntegrityError), store._database() as db:
        store._insert(db, "cases", [case.model_dump(mode="json")])


def test_a_changed_record_type_makes_the_tables_again(monkeypatch):
    """So a new field needs no steps by hand: the source tables come back from the files."""
    with store._database() as db:
        db.execute("DROP TABLE cases")
    monkeypatch.setattr(store, "SHAPE", store.SHAPE + 1)
    assert len(store.account_data("deccan", TODAY).cases) == 5


def test_a_file_without_rows_is_not_an_error(copied_data):
    file = copied_data / "quarter_orders.csv"
    file.write_text(file.read_text(encoding="utf-8").splitlines()[0] + "\n", encoding="utf-8")
    store.load_sources()
    assert store.account_data("deccan", TODAY).orders == ()


def test_spaces_around_an_area_do_not_matter(copied_data):
    replace(copied_data / "users.csv", "South-1|South-3", "South-1 | South-3")
    assert store.users()["nair"].areas == ("South-1", "South-3")


def test_an_error_never_repeats_the_text_of_a_note(copied_data):
    replace(copied_data / "activities.csv", "godavari,call", "godavari,visit")
    with pytest.raises(store.DataError) as error:
        store.load_sources()
    assert "activities.csv, line 3: kind" in str(error.value)
    assert "Reddy" not in str(error.value)
