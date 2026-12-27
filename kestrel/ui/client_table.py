"""The table of clients that more than one page shows. A row opens with a click: graphs, reasons, words."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass

import streamlit as st
from markupsafe import Markup

from kestrel import config
from kestrel.followups import follow_ups
from kestrel.schema import ClientView
from kestrel.ui import parts


@dataclass(frozen=True)
class Column:
    name: str
    shape: str  # its place in the grid of style.css
    show: Callable[[ClientView], Markup | str]


def two_lines(first: Markup | str, second: Markup | str = "") -> Markup:
    return parts.html('{}<span class="k-quiet">{}</span>', first, second) if second else Markup.escape(first)


def health(client: ClientView) -> Markup:
    band = parts.band_of(client)
    return parts.html(
        '<span class="k-chip" style="{}">{}</span>', parts.band_style(band), parts.band_name(band)
    )


def name_and_owner(client: ClientView) -> Markup:
    return two_lines(name_only(client), f"{client.owner}, {client.territory}")


def name_only(client: ClientView) -> Markup:
    return parts.html("<h3>{}</h3>", client.name)


def orders(client: ClientView) -> Markup | str:
    if not client.orders:
        return "None yet"
    change = client.score.order_change if client.score else None
    against = "No earlier orders" if change is None else f"{change:+.0%} on own average".replace("-", "−")
    last = parts.html("<strong>{}</strong>", parts.money(client.orders[-1].value_lakh))
    return parts.html("{}<div>{}</div>", parts.columns(client), two_lines(last, against))


def points(client: ClientView) -> str:
    return "None" if not client.score or client.score.points is None else str(client.score.points)


def contract_end(client: ClientView) -> Markup:
    day, days = client.renewal_on, (client.renewal_on - client.as_of).days
    away = f"in {parts.counted(days, 'day')}" if days >= 0 else f"ended {parts.counted(-days, 'day')} ago"
    return two_lines(f"{day.day} {day:%b %Y}", away)


def next_step(client: ClientView) -> Markup:
    points = follow_ups(client)
    below = [f"and {len(points) - 1} more"] if len(points) > 1 else []
    below += [parts.action_line(client.actions[0], with_note=False)] if client.actions else []
    return two_lines(points[0].what, ". ".join(below))


HEALTH = Column("Health", "health", health)
NAME = Column("Client", "client", name_and_owner)
NEXT_STEP = Column("Do next", "wide", next_step)
OVERVIEW = (
    HEALTH,
    NAME,
    Column("Orders last quarter", "orders", orders),
    Column("Score", "number", points),
    Column("Open cases", "number", lambda client: str(len(client.open_cases))),
    Column("Contract ends", "day", contract_end),
    NEXT_STEP,
)


def show_table(name: str, columns: tuple[Column, ...], clients: Iterable[ClientView]) -> None:
    """`name` is the grid in style.css. It also keeps the open rows of two tables apart."""
    with st.container(key=f"table_{name}", gap=None):
        head = parts.join(
            parts.html('<span class="k-{}">{}</span>', column.shape, column.name) for column in columns
        )
        parts.show(
            parts.html('<div class="k-panel" aria-hidden="true"><div class="k-head">{}</div></div>', head)
        )
        for client in clients:
            show_row(name, columns, client)


def show_row(name: str, columns: tuple[Column, ...], client: ClientView) -> None:
    row = f"{name}_{client.account_id}"
    is_open = row in st.session_state.get("open_rows", ())
    cells = parts.join(
        parts.html(
            '<div class="k-{}"><span class="k-label">{}</span> {}</div>',
            column.shape,
            column.name,
            column.show(client),
        )
        for column in columns
    )
    with st.container(key=f"line_{row}", gap=None):
        with st.container(key=f"click_{row}", gap=None):
            parts.show(
                parts.html(
                    '<div class="k-panel"><div class="k-row{}" style="{}">{}</div></div>',
                    " k-is-open" if is_open else "",
                    parts.band_style(parts.band_of(client)),
                    cells,
                )
            )
            # The button lies over the whole row and has no look of its own, see style.css.
            word = "Hide" if is_open else "Show"
            st.button(f"{word} {client.name}", key=f"open_{row}", on_click=turn, args=(row,))
        if is_open:
            with st.container(key=f"detail_{row}"):
                show_detail(client)


def turn(row: str) -> None:
    st.session_state["open_rows"] = st.session_state.get("open_rows", frozenset()) ^ {row}


def show_detail(client: ClientView) -> None:
    with st.grid(2, min_column_width=340, gap="medium"):
        with st.container():
            parts.show_follow_ups(client)
            show_worst_words(client)
        with st.container():
            parts.show_orders(client)
            parts.show_reasons(client)
    if client.actions:
        parts.show(parts.html('<p class="k-quiet">{}</p>', parts.action_line(client.actions[0])))
    with st.container(horizontal=True):
        parts.show_client_link(client.account_id, f"Open the page of {client.name}")
        query = {"client": client.account_id}
        st.page_link(parts.REPORTS_PAGE, label=f"Reports for {client.name}", query_params=query)


def show_worst_words(client: ClientView) -> None:
    """The quote that lowered the health. All others are on the page of the client."""
    source_id = client.score.lowered_by if client.score else None
    said = [signal for signal in client.said if signal.kind in config.SERIOUS_SIGNALS]
    chosen = [signal for signal in said if signal.source_id == source_id] or said
    if chosen:
        parts.show(parts.html('<div class="k-panel">{}</div>', parts.quote(chosen[0])))
