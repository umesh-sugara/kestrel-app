"""Page: all clients the user may see in one table, the ones that need action first."""

from contextlib import nullcontext
from datetime import timedelta

import altair as alt
import streamlit as st

from kestrel import access, config
from kestrel.schema import Band, ClientView
from kestrel.ui import parts, tables
from kestrel.ui.client_table import OVERVIEW, show_table

ALL = "all"


def orders_of(clients: list[ClientView]) -> float:
    return sum(quarter.value_lakh for client in clients for quarter in parts.last_quarters(client))


def show_headline(clients: list[ClientView]) -> None:
    urgent = [client for client in clients if parts.band_of(client) in config.NEEDS_ACTION]
    total = orders_of(clients)
    if not urgent:
        st.title("No client needs action now")
        st.markdown("Nobody is in danger or needs attention. The next steps below keep it that way.")
        return
    st.title(f"{len(urgent)} of {len(clients)} clients need{'s' if len(urgent) == 1 else ''} action now")
    share = f", {orders_of(urgent) / total:.0%} of all orders on this page" if total else ""
    who = "This client" if len(urgent) == 1 else "These clients"
    st.markdown(f"{who} ordered **{parts.money(orders_of(urgent))}** in the last four quarters{share}.")


def show_numbers(clients: list[ClientView]) -> Band | str | None:
    """One plate per health with its number of clients. It is the key to the colors, and a click filters."""
    chosen = st.session_state.get("health", ALL)
    groups = {
        band: [client for client in clients if parts.band_of(client) is band]
        for band in config.URGENCY
        if band or any(client.score is None for client in clients)
    }
    colors = "".join(f".st-key-plate_{plate_key(band)}{{{parts.band_style(band)}}}" for band in groups)
    st.html(f"<style>{colors}</style>")
    with st.container(key="plates", horizontal=True, gap="small"):
        for band, group in {ALL: clients, **groups}.items():
            name = "All clients" if band == ALL else parts.band_name(band)
            st.button(
                f"**{len(group)}** {name} :small[{parts.money(orders_of(group))}]",
                key=f"plate_{plate_key(band)}",
                on_click=choose,
                args=(band,),
                type="primary" if band == chosen else "secondary",
                disabled=not group and band != chosen,
            )
    return chosen


def plate_key(band: Band | str | None) -> str:
    return "not_scored" if band is None else str(band)


def choose(band: Band | str | None) -> None:
    """A second click on the same number shows all clients again."""
    st.session_state["health"] = ALL if band == st.session_state.get("health", ALL) else band


def chart_colors() -> alt.Color:
    """The same color per health in every chart. The plates on top of the page are their key."""
    names = [parts.band_name(band) for band in config.URGENCY]
    colors = [parts.band_color(band) for band in config.URGENCY]
    return alt.Color("health:N", scale=alt.Scale(domain=names, range=colors), legend=None, title="Health")


def client_axis(names: list[str]) -> alt.Y:
    return alt.Y("client:N", sort=names, title=None, axis=alt.Axis(labelLimit=190, ticks=False, domain=False))


def show_order_changes(clients: list[ClientView]) -> None:
    compared = [client for client in clients if parts.own_average(client) is not None]
    shown = sorted(compared, key=lambda client: client.score.order_gap)[: config.CHART_ROWS]
    st.subheader("Where orders fell and grew")
    st.caption("Last quarter against the client's own average before it, in ₹ lakh. Colors show health.")
    if not shown:
        st.info("No client has earlier orders to compare with.")
        return
    rows = [
        {
            "client": client.name,
            "health": parts.band_name(parts.band_of(client)),
            "gap": round(client.score.order_gap, 1),
            "last": client.orders[-1].value_lakh,
            "average": round(parts.own_average(client), 1),
        }
        for client in shown
    ]
    room = 1.35 * max(1, *(abs(row["gap"]) for row in rows))
    base = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("gap:Q", title=None, scale=alt.Scale(domain=[-room, room]), axis=alt.Axis(tickCount=5)),
        y=client_axis([row["client"] for row in rows]),
        tooltip=[
            alt.Tooltip("client:N", title="Client"),
            alt.Tooltip("last:Q", title="Last quarter, ₹ lakh"),
            alt.Tooltip("average:Q", title="Own average, ₹ lakh"),
            alt.Tooltip("gap:Q", title="Difference, ₹ lakh", format="+"),
        ],
    )
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(color=chart_colors())
    label = alt.Text("gap:Q", format="+.1f")
    falls = base.mark_text(align="right", dx=-6).transform_filter("datum.gap < 0").encode(text=label)
    growth = base.mark_text(align="left", dx=6).transform_filter("datum.gap >= 0").encode(text=label)
    zero = alt.Chart(alt.Data(values=[{}])).mark_rule().encode(x=alt.datum(0))
    fallen = [f"{row['client']} {row['gap']:+}" for row in rows]
    st.altair_chart(
        (bars + zero + falls + growth).properties(height=36 * len(rows) + 30),
        alt=f"Change in orders per client in lakh rupees: {', '.join(fallen)}",
    )


def show_renewals(clients: list[ClientView]) -> None:
    shown = sorted(clients, key=lambda client: client.renewal_on)[: config.CHART_ROWS]
    today = shown[0].as_of
    soon = today + timedelta(days=config.RENEWAL_SOON_DAYS)
    st.subheader("Which contract ends next")
    st.caption(f"The gray area is the next {config.RENEWAL_SOON_DAYS} days")
    rows = [
        {
            "client": client.name,
            "health": parts.band_name(parts.band_of(client)),
            "today": str(today),
            "ends": str(client.renewal_on),
            "label": f"{client.renewal_on.day} {client.renewal_on:%b}",
        }
        for client in shown
    ]
    first, last = min(today, shown[0].renewal_on), max(soon, shown[-1].renewal_on)
    days = alt.Scale(domain=[str(first), str(last + (last - first) / 4)])  # room for the last label
    base = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("ends:T", title=None, scale=days, axis=alt.Axis(format="%b %y", tickCount=5, grid=False)),
        y=client_axis([row["client"] for row in rows]),
        tooltip=[
            alt.Tooltip("client:N", title="Client"),
            alt.Tooltip("ends:T", title="Contract ends", format="%-d %B %Y"),
            alt.Tooltip("health:N", title="Health"),
        ],
    )
    window = (
        alt.Chart(alt.Data(values=[{"from": str(today), "to": str(soon)}]))
        .mark_rect(opacity=0.12, color="gray")
        .encode(x="from:T", x2="to:T")
    )
    lines = base.mark_rule(opacity=0.35).encode(x2="today:T")
    points = base.mark_circle(size=170, opacity=1).encode(color=chart_colors())
    labels = base.mark_text(align="left", dx=11).encode(text="label:N")
    st.altair_chart(
        (window + lines + points + labels).properties(height=36 * len(rows) + 30),
        alt=f"End of contract per client: {', '.join(f'{row["client"]} {row["ends"]}' for row in rows)}",
    )


def of_chosen_reps(clients: list[ClientView]) -> list[ClientView]:
    owners = sorted({client.owner for client in clients})
    if len(owners) < 2:
        return clients
    chosen = st.multiselect("Sales rep", owners, key="owner", placeholder="All reps", width=280)
    return [client for client in clients if not chosen or client.owner in chosen]


def show_table_and_charts(clients: list[ClientView]) -> None:
    unscored = sum(client.score is None for client in clients)
    if unscored:
        st.warning(
            f"No score for {unscored} of {len(clients)} clients, because the last scan did not run or "
            "failed for them. They may need action too."
        )
    show_table("clients", OVERVIEW, clients)
    with st.grid(2, min_column_width=360, gap="medium"):
        with st.container():
            show_order_changes(clients)
        with st.container():
            show_renewals(clients)


def show_calls_and_emails(clients: list[ClientView]) -> None:
    tables.show_calls(clients)
    tables.show_emails(clients)


TABS = {
    "Clients": show_table_and_charts,
    "Follow-ups": tables.show_follow_ups,
    "Orders by quarter": tables.show_accounts,
    "Open deals": tables.show_deals,
    "Open cases": tables.show_open_cases,
    "Calls and emails": show_calls_and_emails,
}


def show_tabs(clients: list[ClientView]) -> None:
    for (name, show_tab), tab in zip(TABS.items(), st.tabs(list(TABS)), strict=True):
        with tab, nullcontext() if name == "Clients" else st.container(key=f"paper_{show_tab.__name__}"):
            show_tab(clients)


def show_page() -> None:
    clients = access.list_clients(parts.signed_in_user().user_id)
    if not clients:
        st.title("No clients to show")
        st.info("No client is assigned to you.")
        return
    with st.container(horizontal=True, vertical_alignment="center"):
        headline = st.container()
        of_reps = of_chosen_reps(clients)
    with headline:
        show_headline(of_reps)
    health = show_numbers(of_reps)
    shown = [client for client in of_reps if health in (ALL, parts.band_of(client))]
    if len(shown) < len(clients) or health != ALL:
        chosen = [] if health == ALL else [parts.band_name(health)]
        chosen += st.session_state.get("owner", [])
        st.caption(f"Showing {len(shown)} of {len(clients)} clients: {', '.join(chosen)}")
    if shown:
        show_tabs(shown)
    else:
        st.info("No client matches this choice.")
    unread = sum(not client.was_read for client in clients)
    st.caption(
        f"As of {parts.long_day(clients[0].as_of)}. Mocked: data comes from local files, not Salesforce. "
        + (
            f"AI did not read the notes of {unread} of {len(clients)} clients, so their scores use "
            "numbers only."
            if unread
            else "Scores come from numbers. A serious word in a note can only lower them."
        )
    )


show_page()
