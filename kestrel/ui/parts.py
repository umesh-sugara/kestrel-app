"""Pieces that more than one page needs. All our own HTML goes through `html()`, which escapes values."""

from collections.abc import Callable
from datetime import date
from pathlib import Path

import altair as alt
import streamlit as st
from markupsafe import Markup

from kestrel import access, config
from kestrel.schema import AlertAction, Band, ClientView, QuarterOrders, Role, Signal, Table, User

ROLE_NAMES = {
    Role.REP: "Sales rep",
    Role.MANAGER: "Regional manager",
    Role.HEAD: "Head of sales",
    Role.ADMIN: "Admin",
}
CLIENTS_PAGE, CLIENT_PAGE = "kestrel/ui/clients.py", "kestrel/ui/client.py"
QBR_PAGE, ALERTS_PAGE = "kestrel/ui/qbr.py", "kestrel/ui/alerts.py"
ADMIN_PAGE, NEXT_PAGE = "kestrel/ui/admin.py", "kestrel/ui/whats_next.py"
HOW_PAGE, EVALUATION_PAGE = "kestrel/ui/how_it_works.py", "kestrel/ui/evaluation.py"
DATA_PAGE = "kestrel/ui/data.py"
MENU = {
    CLIENTS_PAGE: "Clients",
    ALERTS_PAGE: "Alert email",
    DATA_PAGE: "Data",
    HOW_PAGE: "How it works",
    EVALUATION_PAGE: "Evaluation",
    NEXT_PAGE: "What's next",
}
ADMIN_MENU = MENU | {ADMIN_PAGE: "Admin"}
FILTERS = ("health", "owner")

LIGHT_COLORS = (Band.ATTENTION, Band.GOOD)  # dark text is readable on these, white text is not


def signed_in_user() -> User | None:
    """The browser session remembers only the ID. Role and areas are read again each time."""
    try:
        return access.user(st.session_state.get("user_id"))
    except access.AccessDenied:
        return None


def is_admin(user: User) -> bool:
    return user.role is Role.ADMIN


def open_or_refuse[Opened](open_it: Callable[[str, str], Opened]) -> Opened | None:
    """What `open_it` returns for the client in the address of the page, or a message why it stays closed."""
    try:
        return open_it(signed_in_user().user_id, st.query_params.get("client", ""))
    except access.AccessDenied as refusal:
        st.error(f"{refusal} Go back to your list and pick a client there.")
        return None


def describe(user: User) -> str:
    areas = f", {' and '.join(user.areas)}" if user.areas else ""
    return f"{user.name}, {ROLE_NAMES[user.role]}{areas}"


def show_frame(user: User) -> None:
    """The look of the app, and the line on top of every page."""
    st.html(Path(__file__).with_name("style.css"))
    for name in FILTERS:  # Streamlit forgets a filter while another page is open, unless it is set again
        if name in st.session_state:
            st.session_state[name] = st.session_state[name]
    with st.container(key="frame", horizontal=True, vertical_alignment="center"):
        show(html('<p class="k-brand">Kestrel account health</p>'))
        with st.container(key="menu", horizontal=True, width="content"):
            for page, label in (ADMIN_MENU if is_admin(user) else MENU).items():
                st.page_link(page, label=label)
        show(html('<p class="k-quiet k-end">{}</p>', describe(user)))
        # Clearing everything also forgets the filters, which can hold names of clients or reps.
        st.button("Sign out", key="sign_out", on_click=st.session_state.clear)


def html(template: str, *values, **named) -> Markup:
    return Markup(template).format(*values, **named)


def join(pieces) -> Markup:
    return Markup("").join(pieces)


def show(piece: Markup) -> None:
    st.html(str(piece))


def cell(value: str | float | date, right: bool, tag: str = "td") -> Markup:
    if isinstance(value, date):
        value = long_day(value)
    elif not isinstance(value, str):
        value = f"{value:,}" if isinstance(value, int) else f"{value:g}"
    kind = Markup(' class="k-number"') if right else ""
    return html("<{0}{1}>{2}</{0}>", tag, kind, value)


def show_table(table: Table) -> None:
    """A column that has only numbers stands on the right, with its heading."""
    numeric = [
        all(isinstance(value, int | float) for value in column) for column in zip(*table.rows, strict=True)
    ]
    rows = [join(map(cell, row, numeric)) for row in table.rows]
    head = join(cell(heading, right, "th") for heading, right in zip(table.headings, numeric, strict=False))
    body = join(html("<tr>{}</tr>", row) for row in rows)
    show(
        html(
            '<div class="k-sheet"><table><caption>{}</caption><thead><tr>{}</tr></thead>'
            '<tbody>{}</tbody></table><p class="k-quiet">{}</p></div>',
            table.title,
            head,
            body,
            table.note,
        )
    )


def band_of(client: ClientView) -> Band | None:
    return client.score.band if client.score else None


def band_name(band: Band | None) -> str:
    return config.BAND_NAMES[band] if band else "Not scored"


def band_color(band: Band | None) -> str:
    return config.BAND_COLORS[band or Band.NOT_ENOUGH_DATA]


def calm_color() -> str:
    """For bars that carry no message of their own."""
    return "#b9c4cd"


def band_style(band: Band | None) -> Markup:
    text = "#16283a" if band in LIGHT_COLORS else "#ffffff"
    return html("--health:{};--on-health:{}", band_color(band), text)


def money(lakh: float) -> str:
    return f"₹{lakh:,.0f} lakh"


def counted(number: int, word: str) -> str:
    return f"{number} {word}{'' if number == 1 else 's'}"


def long_day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def renewal(client: ClientView) -> str:
    days = (client.renewal_on - client.as_of).days
    if days < 0:
        return f"Contract ended on {long_day(client.renewal_on)}"
    return f"Contract ends in {counted(days, 'day')}, on {long_day(client.renewal_on)}"


def quote(signal: Signal) -> Markup:
    return html(
        '<p class="k-quote"><strong>{name}</strong><br>“{words}”<br>'
        '<span class="k-quiet">{source}</span></p>',
        name=config.SIGNAL_NAMES[signal.kind],
        words=signal.quote,
        source=source(signal),
    )


def source(signal: Signal) -> str:
    return f"{config.SOURCE_NAMES[signal.source_kind]} of {long_day(signal.seen_on)}"


def record_names(client: ClientView) -> dict[str, str]:
    """What the ID of a record means to a person."""
    names = {client.account_id: "Client record"}
    names |= {
        text.activity_id: f"{config.SOURCE_NAMES[text.kind]} of {long_day(text.happened_on)}"
        for text in client.logged
    }
    names |= {row.orders_id: f"Orders {row.quarter}, {money(row.value_lakh)}" for row in client.orders}
    for row in client.deliveries:
        late = row.days_late(client.as_of)
        state = f"{counted(late, 'day')} late" if late else "on time"
        names[row.delivery_id] = f"Delivery promised for {long_day(row.promised_on)}, {state}"
    names |= {case.case_id: f"Case “{case.subject}”" for case in client.cases}
    names |= {deal.opportunity_id: f"Deal “{deal.name}”" for deal in client.open_deals}
    return names


def show_client_link(account_id: str, label: str) -> None:
    st.page_link(CLIENT_PAGE, label=label, query_params={"client": account_id})


def action_line(action: AlertAction, with_note: bool = True) -> str:
    note = f" “{action.note}”" if with_note and action.note else ""
    return f"{config.ACTION_NAMES[action.kind]}, {action.user_name}, {long_day(action.at)}.{note}"


def last_quarters(client: ClientView) -> tuple[QuarterOrders, ...]:
    return client.orders[-config.QUARTERS_SHOWN :]


def show_orders_chart(quarters: tuple[QuarterOrders, ...], color: str, average: float | None = None) -> None:
    """One bar per quarter, the last one in `color`. The dashed line is the average."""
    rows = [
        {"quarter": f"{quarter.quarter}, to {quarter.ends_on:%b %y}", "value": quarter.value_lakh}
        for quarter in quarters
    ]
    base = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("quarter:N", sort=None, title=None, axis=alt.Axis(labelAngle=0, ticks=False)),
        y=alt.Y("value:Q", title=None, axis=alt.Axis(tickCount=4)),
        tooltip=[
            alt.Tooltip("quarter:N", title="Quarter"),
            alt.Tooltip("value:Q", title="Orders, ₹ lakh"),
        ],
    )
    is_last = alt.datum.quarter == rows[-1]["quarter"]
    chart = base.mark_bar(size=44, cornerRadiusEnd=4).encode(
        color=alt.condition(is_last, alt.value(color), alt.value(calm_color()))
    )
    if average is not None:
        chart += alt.Chart().mark_rule(strokeDash=[5, 4], strokeWidth=1.5).encode(y=alt.datum(average))
        page = st.get_option("theme.backgroundColor")
        # A border in the color of the page, so that the line cannot cross out a number.
        chart += base.mark_text(dy=-9, stroke=page, strokeWidth=5).encode(text="value:Q")
    chart += base.mark_text(dy=-9).encode(text="value:Q")
    values = ", ".join(f"{row['quarter']} {row['value']:g}" for row in rows)
    st.altair_chart(
        chart.properties(height=260, background="transparent"), alt=f"Orders in lakh rupees: {values}"
    )


def own_average(client: ClientView) -> float | None:
    """The line that the last quarter is compared with."""
    if not client.score or client.score.order_gap is None:
        return None
    return client.orders[-1].value_lakh - client.score.order_gap


def plate(client: ClientView) -> Markup:
    points = client.score.points if client.score else None
    return html(
        '<div class="k-plate" style="{style}"><strong>{name}</strong><span>{score}</span></div>',
        style=band_style(band_of(client)),
        name=band_name(band_of(client)),
        score="No score" if points is None else f"Score {points} of 100",
    )


def columns(client: ClientView) -> Markup:
    """The last quarters. The dashed line is the client's own average before the last one."""
    quarters, average = last_quarters(client), own_average(client)
    top = max([quarter.value_lakh for quarter in quarters] + [average or 0]) or 1
    bars = join(
        html(
            '<span style="height:{height:.0f}%" title="{quarter}: {value}"></span>',
            height=100 * quarter.value_lakh / top,
            quarter=quarter.quarter,
            value=money(quarter.value_lakh),
        )
        for quarter in quarters
    )
    line = html('<i style="bottom:{:.0f}%"></i>', 100 * average / top) if average is not None else ""
    return html(
        '<div class="k-columns" role="img" aria-label="Orders in lakh rupees, oldest first: {values}" '
        'style="{style}">{bars}{line}</div>',
        values=", ".join(f"{quarter.value_lakh:g}" for quarter in quarters),
        style=band_style(band_of(client)),
        bars=bars,
        line=line,
    )
