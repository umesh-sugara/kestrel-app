"""The records of the clients as tables: by platform on the page Data, in tabs on the page Clients."""

from collections.abc import Iterable

import streamlit as st

from kestrel import config
from kestrel.followups import follow_ups
from kestrel.schema import ClientView, DueIn, Record, SignalKind, Table
from kestrel.ui import parts

type Clients = list[ClientView]


def origin(*records: Record) -> str:
    kinds = {record.origin for record in records}
    return config.ORIGIN_NAMES[kinds.pop()] if len(kinds) == 1 else "Partly made up"


def show_rows(title: str, headings: tuple[str, ...], rows: Iterable[tuple], nothing: str, note="") -> None:
    """The last cell of a row says where the record comes from."""
    if rows := list(rows):
        parts.show_table(Table(title=title, headings=(*headings, "Origin"), rows=rows, note=note))
    else:
        st.markdown(nothing)


def show_accounts(clients: Clients) -> None:
    quarters = quarters_of(clients)[-config.QUARTERS_SHOWN :]
    values = values_of(clients)
    parts.show_table(
        Table(
            title="Orders by quarter",
            headings=(
                "Client",
                "Territory",
                "Owner",
                *(name for _, name in quarters),
                "Against own average",
                "Open cases",
                "Contract ends",
            ),
            rows=[
                (
                    one.name,
                    one.territory,
                    one.owner,
                    *(values.get((one.account_id, ends_on), "None") for ends_on, _ in quarters),
                    change_of(one),
                    len(one.open_cases),
                    one.renewal_on,
                )
                for one in clients
            ],
            note="Orders in ₹ lakh. The own average is the one of the quarters before the last.",
        )
    )


def quarters_of(clients: Clients) -> list[tuple]:
    """The day it ends, and its name. The oldest first."""
    return sorted({(row.ends_on, row.quarter) for one in clients for row in one.orders})


def values_of(clients: Clients) -> dict[tuple, float]:
    return {(one.account_id, row.ends_on): row.value_lakh for one in clients for row in one.orders}


def change_of(client: ClientView) -> str:
    change = client.score.order_change if client.score else None
    return "Not known" if change is None else f"{change:+.0%}".replace("-", "−")


def show_deals(clients: Clients) -> None:
    show_rows(
        "Open deals",
        ("Client", "Deal", "Stage", "₹ lakh", "Close date", "Days past it"),
        (
            (
                one.name,
                deal.name,
                deal.stage,
                deal.value_lakh,
                deal.close_on,
                max(0, (one.as_of - deal.close_on).days),
                origin(deal),
            )
            for one in clients
            for deal in one.open_deals
        ),
        "No deal of your clients is open.",
    )


def show_open_cases(clients: Clients) -> None:
    show_rows(
        "Open cases",
        ("Client", "Case", "Opened", "Days open"),
        (
            (one.name, case.subject, case.opened_on, (one.as_of - case.opened_on).days, origin(case))
            for one in clients
            for case in one.open_cases
        ),
        "No case of your clients is open.",
    )


def show_texts(title: str, clients: Clients, kind: str, nothing: str, note: str = "") -> None:
    show_rows(
        title,
        ("Client", "Day", "What AI found in it"),
        (
            (one.name, text.happened_on, found_in(one, text.activity_id), origin(text))
            for one in clients
            for text in one.logged
            if text.kind == kind
        ),
        nothing,
        "The full text is not shown, because it can hold private details. "
        f"These are the words that AI copied from it.{note}",
    )


def show_calls(clients: Clients) -> None:
    show_texts("Notes of calls", clients, "call", "No call with your clients is logged.")


def show_emails(clients: Clients) -> None:
    note = " The case gives the email as logged in Salesforce, without a day. We chose the day."
    show_texts("Emails", clients, "email", "No email of your clients is logged.", note)


def found_in(client: ClientView, record_id: str) -> str:
    if not client.was_read:
        return "AI has not read it"
    signals = [signal for signal in client.result.signals if signal.source_id == record_id]
    words = [f"“{one.quote}”" for one in signals if one.kind is not SignalKind.INSTRUCTION_TO_AI]
    if len(words) < len(signals):
        words.append("One sentence tries to give orders to AI. It was ignored.")
    return " ".join(words) or "Nothing to report"


def show_follow_ups(clients: Clients) -> None:
    points = [(one, point) for one in clients for point in follow_ups(one)]
    for due in DueIn:
        rows = [(one.name, point.what, point.why, one.owner) for one, point in points if point.due is due]
        if rows:
            headings = ("Client", "What to do", "Why", "Owner")
            parts.show_table(Table(title=config.DUE_NAMES[due], headings=headings, rows=rows))
