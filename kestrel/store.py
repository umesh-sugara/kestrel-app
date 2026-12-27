"""The files and the database. Moving to real Salesforce data changes only the inside of this module."""

import csv
import json
import logging
import sqlite3
import zlib
from collections import Counter
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import date
from pathlib import Path

from pydantic import ValidationError

from kestrel.schema import (
    Account,
    AccountData,
    AccountResult,
    Activity,
    AICall,
    AlertAction,
    Case,
    Delivery,
    Opportunity,
    QuarterOrders,
    Record,
    ScanRun,
    Source,
    User,
)

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
SAVED = ROOT / "saved"
log = logging.getLogger(__name__)

# Record type: the name of its file and its table, and the field that holds its ID.
SOURCES: dict[type[Source], tuple[str, str]] = {
    User: ("users", "user_id"),
    Account: ("accounts", "account_id"),
    QuarterOrders: ("quarter_orders", "orders_id"),
    Delivery: ("deliveries", "delivery_id"),
    Case: ("cases", "case_id"),
    Activity: ("activities", "activity_id"),
    Opportunity: ("opportunities", "opportunity_id"),
}
POINTS_TO = {"owner_id": User, "account_id": Account}
COLUMN_TYPES = {float: "REAL", bool: "INTEGER", int: "INTEGER"}  # all others are text, dates too


def _columns(record_type: type[Record]) -> dict[str, str]:
    """A table has the fields of its record, so that the shape is written in schema.py only."""
    return {
        name: f"{name} {COLUMN_TYPES.get(field.annotation, 'TEXT')}"
        for name, field in record_type.model_fields.items()
    }


def _source_table(record_type: type[Source]) -> str:
    table, id_field = SOURCES[record_type]
    columns = _columns(record_type)
    columns[id_field] += " PRIMARY KEY"
    for name in columns.keys() & (POINTS_TO.keys() - {id_field}):
        other_table, other_id = SOURCES[POINTS_TO[name]]
        columns[name] += f" NOT NULL REFERENCES {other_table}({other_id})"
    return f"CREATE TABLE {table} ({', '.join(columns.values())})"


SOURCE_TABLES = [_source_table(record_type) for record_type in SOURCES]
RESULT_TABLES = [
    """CREATE TABLE IF NOT EXISTS scans (
        as_of TEXT PRIMARY KEY, run_id TEXT NOT NULL,
        started_at TEXT NOT NULL, finished_at TEXT NOT NULL, errors TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS results (
        as_of TEXT NOT NULL REFERENCES scans(as_of) ON DELETE CASCADE, account_id TEXT NOT NULL,
        band TEXT NOT NULL, points INTEGER, record TEXT NOT NULL, PRIMARY KEY (as_of, account_id)
    )""",
    f"""CREATE TABLE IF NOT EXISTS ai_calls (
        as_of TEXT NOT NULL REFERENCES scans(as_of) ON DELETE CASCADE, {", ".join(_columns(AICall).values())}
    )""",
    f"CREATE TABLE IF NOT EXISTS actions ({', '.join(_columns(AlertAction).values())})",
    *(
        f"""CREATE TRIGGER IF NOT EXISTS actions_no_{change} BEFORE {change} ON actions
        BEGIN SELECT RAISE(ABORT, 'Actions are only added, never changed'); END"""
        for change in ("update", "delete")
    ),
]
# Saved inside the database. When a record type changes, the number differs and the tables are made again.
SHAPE = zlib.crc32("".join(SOURCE_TABLES + RESULT_TABLES).encode()) >> 1


class DataError(Exception):
    """A file is wrong. Names the place, never repeats the content, which may be private."""


def users() -> dict[str, User]:
    with _database() as db:
        return {user.user_id: user for user in _rows(db, User)}


def accounts() -> dict[str, Account]:
    with _database() as db:
        return {account.account_id: account for account in _rows(db, Account)}


def account_data(account_id: str, as_of: date) -> AccountData:
    """One client as it was known on that day. Anything that happened later is left out."""

    def known(record_type, day_field):
        rows = [row for row in _rows(db, record_type, account_id) if getattr(row, day_field) <= as_of]
        return sorted(rows, key=lambda row: getattr(row, day_field))

    def forget_later(row, day_field):
        day = getattr(row, day_field)
        return row.model_copy(update={day_field: None}) if day and day > as_of else row

    with _database() as db:
        return AccountData(
            account=_rows(db, Account, account_id)[0],
            orders=known(QuarterOrders, "ends_on"),
            deliveries=[forget_later(row, "delivered_on") for row in known(Delivery, "promised_on")],
            cases=[forget_later(row, "closed_on") for row in known(Case, "opened_on")],
            activities=known(Activity, "happened_on"),
            # A deal has no start date in the extract, so an earlier day also sees it.
            opportunities=_rows(db, Opportunity, account_id),
        )


def read_files() -> dict[type[Source], list]:
    """All source records. A DataError if any file is wrong, or a record points to something not there."""
    records, ids = {}, {}
    for record_type, (name, id_field) in SOURCES.items():
        records[record_type], ids[record_type] = _read(record_type), set()
        links = [field for field in POINTS_TO if field in record_type.model_fields and field != id_field]
        for row in records[record_type]:
            record_id = getattr(row, id_field)
            if any(record_id in used for used in ids.values()):
                raise DataError(f"{name}.csv: the ID '{record_id}' is used twice")
            ids[record_type].add(record_id)
            for field in links:
                if getattr(row, field) not in ids[POINTS_TO[field]]:
                    raise DataError(f"{name}.csv: unknown {field} '{getattr(row, field)}'")
    quarters = Counter((row.account_id, row.ends_on) for row in records[QuarterOrders])
    for (account_id, ends_on), rows in quarters.items():
        if rows > 1:
            name = SOURCES[QuarterOrders][0]
            raise DataError(f"{name}.csv: '{account_id}' has two rows for the quarter that ends on {ends_on}")
    return records


def load_sources() -> None:
    """Puts the files into the database. A wrong file changes nothing: the last good load stays."""
    with _connection() as db:
        _load(db)


def save_scan(scan: ScanRun) -> None:
    """One result per day. The old one stays until the new one is complete."""
    as_of = scan.as_of.isoformat()
    run = scan.model_dump(mode="json", exclude={"results", "calls", "errors", "saved"})
    errors = json.dumps([error.model_dump(mode="json") for error in scan.errors])
    results = [
        {
            "as_of": as_of,
            "account_id": result.account_id,
            "band": result.score.band,
            "points": result.score.points,
            "record": result.model_dump_json(),
        }
        for result in scan.results
    ]
    with _database() as db:
        db.execute("DELETE FROM scans WHERE as_of = ?", (as_of,))  # its results go with it
        _insert(db, "scans", [run | {"errors": errors}])
        _insert(db, "results", results)
        _insert(db, "ai_calls", [{"as_of": as_of} | call.model_dump(mode="json") for call in scan.calls])


def save_action(action: AlertAction) -> None:
    with _database() as db:
        _insert(db, "actions", [action.model_dump(mode="json")])


def actions(account_id: str) -> list[AlertAction]:
    """What people did about one client, the newest first."""
    with _database() as db:
        rows = db.execute("SELECT * FROM actions WHERE account_id = ? ORDER BY rowid DESC", (account_id,))
        return [AlertAction(**row) for row in rows]


def latest_scan() -> ScanRun | None:
    """The newest scan that can be read."""
    return next(filter(None, map(saved_scan, scan_days())), None)


def saved_scan(as_of: date) -> ScanRun | None:
    """None if there is none, or if it cannot be read. An older program may have saved it."""
    day = as_of.isoformat()
    with _database() as db:
        run = db.execute("SELECT * FROM scans WHERE as_of = ?", (day,)).fetchone()
        if run is None:
            return None
        rows = db.execute("SELECT record FROM results WHERE as_of = ? ORDER BY rowid", (day,))
        try:
            results = [AccountResult.model_validate_json(row["record"]) for row in rows]
            errors, calls = json.loads(run["errors"]), _calls(db, day)
            return ScanRun(**{**run, "errors": errors, "calls": calls, "results": results})
        except ValidationError:
            log.warning("Skipped the scan of %s: it cannot be read", day)
            return None


def scan_days() -> list[date]:
    """The days with a saved scan, the newest first, also of those that cannot be read."""
    with _database() as db:
        return [
            date.fromisoformat(row["as_of"])
            for row in db.execute("SELECT as_of FROM scans ORDER BY as_of DESC")
        ]


def _calls(db: sqlite3.Connection, as_of: str) -> list[dict]:
    rows = db.execute("SELECT * FROM ai_calls WHERE as_of = ? ORDER BY rowid", (as_of,))
    return [{name: row[name] for name in AICall.model_fields} for row in rows]


@contextmanager
def _connection() -> Iterator[sqlite3.Connection]:
    """One piece of work with the database: all of it is saved, or nothing."""
    SAVED.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(SAVED / "kestrel.db")) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        with db:
            yield db


@contextmanager
def _database() -> Iterator[sqlite3.Connection]:
    """The same, with the source tables there. The first start and a changed record type load the files."""
    with _connection() as db:
        if db.execute("PRAGMA user_version").fetchone()[0] != SHAPE:
            _load(db)
        yield db


def _load(db: sqlite3.Connection) -> None:
    records = read_files()
    db.execute("BEGIN IMMEDIATE")
    for table, _ in reversed(SOURCES.values()):  # the tables that others point to go last
        db.execute(f"DROP TABLE IF EXISTS {table}")
    for statement in SOURCE_TABLES + RESULT_TABLES:
        db.execute(statement)
    for record_type, (table, _) in SOURCES.items():
        _insert(db, table, [row.model_dump(mode="json") for row in records[record_type]])
    db.execute(f"PRAGMA user_version = {SHAPE}")


def _insert(db: sqlite3.Connection, table: str, rows: list[dict]) -> None:
    """Table and column names come from this module and schema.py, never from data or a user."""
    if rows:
        values = [[json.dumps(v) if isinstance(v, list) else v for v in row.values()] for row in rows]
        places = ", ".join("?" * len(rows[0]))
        db.executemany(f"INSERT INTO {table} ({', '.join(rows[0])}) VALUES ({places})", values)


def _rows(db: sqlite3.Connection, record_type: type[Source], account_id: str | None = None) -> list:
    query, values = f"SELECT * FROM {SOURCES[record_type][0]}", ()
    if account_id is not None:
        query, values = f"{query} WHERE account_id = ?", (account_id,)
    rows = [dict(row) for row in db.execute(f"{query} ORDER BY rowid", values)]
    for row in rows:
        if "areas" in row:
            row["areas"] = json.loads(row["areas"])
    return [record_type(**row) for row in rows]


def _read(record_type: type[Source]) -> list:
    file = f"{SOURCES[record_type][0]}.csv"
    records = []
    with open(DATA / file, encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if set(reader.fieldnames or ()) != set(record_type.model_fields):
            raise DataError(f"{file}: the columns must be {', '.join(record_type.model_fields)}")
        line = reader.line_num + 1
        for row in reader:
            records.append(_record(record_type, row, f"{file}, line {line}"))
            line = reader.line_num + 1
    return records


def _record(record_type: type[Source], row: dict, place: str) -> Source:
    if None in row:
        raise DataError(f"{place}: the row has too many cells")
    if None in row.values():
        raise DataError(f"{place}: the row is incomplete")
    cells = {name: cell for name, cell in row.items() if cell != ""}
    if "areas" in cells:
        cells["areas"] = [area.strip() for area in cells["areas"].split("|")]
    try:
        return record_type(**cells)
    except ValidationError as error:
        first = error.errors()[0]
        raise DataError(f"{place}: {first['loc'][0]}: {first['msg']}") from None
