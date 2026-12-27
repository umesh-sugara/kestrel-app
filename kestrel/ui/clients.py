"""Page: all clients the user may see, the ones that need action first."""

from datetime import timedelta

import altair as alt
import streamlit as st
from markupsafe import Markup

from kestrel import access, config
from kestrel.schema import ClientView, HealthScore
from kestrel.ui import parts


def orders_of(clients: list[ClientView]) -> float:
    return sum(quarter.value_lakh for client in clients for quarter in parts.last_quarters(client))


def show_headline(clients: list[ClientView], urgent: list[ClientView]) -> None:
    total = orders_of(clients)
    if not urgent:
        st.title("No client needs action now")
        st.markdown("Nobody is in danger or needs attention. The next steps below keep it that way.")
        return
    st.title(f"{len(urgent)} of {len(clients)} clients need{'s' if len(urgent) == 1 else ''} action now")
    share = f", {orders_of(urgent) / total:.0%} of all orders on this page" if total else ""
    who = "This client" if len(urgent) == 1 else "These clients"
    st.markdown(f"{who} ordered **{parts.money(orders_of(urgent))}** in the last four quarters{share}.")


def show_share(clients: list[ClientView]) -> None:
    """One bar of all orders, cut by health. The list under it is also the key to the colors."""
    groups = {
        band: [client for client in clients if parts.band_of(client) is band] for band in config.URGENCY
    }
    groups = {band: group for band, group in groups.items() if group}
    bar = parts.join(
        parts.html(
            '<span style="{style};flex:{size:.1f}" title="{name}: {orders}"></span>',
            style=parts.band_style(band),
            size=orders_of(group),
            name=parts.band_name(band),
            orders=parts.money(orders_of(group)),
        )
        for band, group in groups.items()
    )
    key = parts.join(
        parts.html(
            '<li style="{style}"><span class="k-dot"></span><strong>{name}</strong> '
            '<span class="k-quiet">{count} client{s}, {orders}</span></li>',
            style=parts.band_style(band),
            name=parts.band_name(band),
            count=len(group),
            s="" if len(group) == 1 else "s",
            orders=parts.money(orders_of(group)),
        )
        for band, group in groups.items()
    )
    parts.show(
        parts.html(
            '<div class="k-panel"><div class="k-share" role="img" aria-label="Orders by health">{}</div>'
            '<ul class="k-key">{}</ul></div>',
            bar,
            key,
        )
    )


def reasons(score: HealthScore) -> Markup:
    """What cost points, the biggest loss first, then what we do not know."""
    rows = [(f"−{part.out_of - part.points:.0f}", part.reason) for part in score.losses]
    rows += [("?", unknown) for unknown in score.missing]
    rows = rows or [("", score.parts[0].reason)]
    items = parts.join(parts.html("<li><b>{}</b><span>{}</span></li>", *row) for row in rows)
    return parts.html('<ul class="k-reasons">{}</ul>', items)


def worst_words(client: ClientView) -> Markup:
    """The quote that lowered the band. All others are on the page of the client."""
    source_id = client.score.lowered_by
    said = [signal for signal in client.said if signal.kind in config.SERIOUS_SIGNALS]
    chosen = [signal for signal in said if signal.source_id == source_id] or said
    return parts.html('<div class="k-wide">{}</div>', parts.quote(chosen[0])) if chosen else Markup("")


def last_action(client: ClientView) -> Markup:
    if not client.actions:
        return Markup("")
    return parts.html('<br><span class="k-quiet">{}</span>', parts.action_line(client.actions[0]))


def show_card(client: ClientView) -> None:
    quarters = parts.last_quarters(client)
    values = parts.join(parts.html("<span>{:g}</span>", quarter.value_lakh) for quarter in quarters)
    average = parts.own_average(client)
    with st.container(key=f"card_{client.account_id}"):
        parts.show(
            parts.html(
                '<div class="k-panel" style="{style}">{plate}<div class="k-story">'
                '<div class="k-wide"><h3>{name}</h3>'
                '<p class="k-quiet">{owner}, {territory}<br>{renewal}</p></div>'
                '<div>{columns}<div class="k-values">{values}</div>'
                '<p class="k-quiet">Orders per quarter, ₹ lakh. {average}</p></div>'
                '{reasons}{said}<p class="k-next k-wide"><strong>Do next</strong><br>{step}{done}</p>'
                "</div></div>",
                style=parts.band_style(parts.band_of(client)),
                plate=parts.plate(client),
                name=client.name,
                owner=client.owner,
                territory=client.territory,
                renewal=parts.renewal(client),
                columns=parts.columns(client),
                values=values,
                average="" if average is None else f"Dashed line: own average, {average:.0f}",
                reasons=reasons(client.score),
                said=worst_words(client),
                step=client.score.next_step,
                done=last_action(client),
            )
        )
        parts.show_client_link(client.account_id, f"Open {client.name}")


def show_row(client: ClientView) -> None:
    score = client.score
    change = score.order_change if score else None
    orders = "No earlier orders" if change is None else f"{change:+.0%} on own average".replace("-", "−")
    with st.container(key=f"row_{client.account_id}", horizontal=True, vertical_alignment="center"):
        parts.show(
            parts.html(
                '<div class="k-panel"><div class="k-row">'
                '<div><span class="k-chip" style="{style}">{health}</span></div>'
                '<div><h3>{name}</h3><span class="k-quiet">{owner}</span></div>{columns}'
                '<div>{orders}<br><span class="k-quiet">{score}</span></div>'
                '<div class="k-wide">{step}<br><span class="k-quiet">{renewal}</span></div></div></div>',
                style=parts.band_style(parts.band_of(client)),
                health=parts.band_name(parts.band_of(client)),
                name=client.name,
                owner=client.owner,
                columns=parts.columns(client),
                orders=orders,
                score="No score" if not score or score.points is None else f"Score {score.points} of 100",
                step=score.next_step if score else "The last scan has no result for this client",
                renewal=parts.renewal(client),
            )
        )
        parts.show_client_link(client.account_id, "Open")


def chart_colors() -> alt.Color:
    """The same color per health in every chart. The bar on top of the page is their key."""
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


def filtered(clients: list[ClientView]) -> list[ClientView]:
    """Behind one button beside the headline, so that nothing pushes the clients in danger down."""
    if len(clients) < config.FILTERS_FROM:
        return clients
    present = {parts.band_of(client) for client in clients}
    with st.popover("Filter clients"):
        health = st.multiselect(
            "Health", [parts.band_name(band) for band in config.URGENCY if band in present], key="health"
        )
        owner = st.multiselect("Sales rep", sorted({client.owner for client in clients}), key="owner")
    kept = [
        client
        for client in clients
        if (not health or parts.band_name(parts.band_of(client)) in health)
        and (not owner or client.owner in owner)
    ]
    return kept


def show_filter_note(shown: int, total: int) -> None:
    chosen = [name for key in parts.FILTERS for name in st.session_state.get(key, [])]
    if chosen:
        st.caption(f"Filter is on: {', '.join(chosen)}. {shown} of {total} clients shown.")


def show_clients(clients: list[ClientView], urgent: list[ClientView]) -> None:
    unscored = sum(client.score is None for client in clients)
    if unscored:
        st.warning(
            f"No score for {unscored} of {len(clients)} clients, because the last scan did not run or "
            "failed for them. They may need action too."
        )
    show_share(clients)
    cards = urgent[: config.CARDS_SHOWN]
    if cards:
        st.subheader("Act on these first")
        with st.grid(min(len(cards), 3), min_column_width=320, gap="medium"):
            for client in cards:
                show_card(client)
    with st.grid(2, min_column_width=360, gap="medium"):
        with st.container():
            show_order_changes(clients)
        with st.container():
            show_renewals(clients)
    others = clients[len(cards) :]
    if others:
        st.subheader("Other clients" if cards else "Your clients")
        with st.container(gap="xsmall"):
            for client in others:
                show_row(client)


def show_page() -> None:
    clients = access.list_clients(parts.signed_in_user().user_id)
    if not clients:
        st.title("No clients to show")
        st.info("No client is assigned to you.")
        return
    with st.container(horizontal=True, vertical_alignment="center"):
        headline = st.container()
        shown = filtered(clients)
    show_filter_note(len(shown), len(clients))
    if shown:
        urgent = [client for client in shown if parts.band_of(client) in config.NEEDS_ACTION]
        with headline:
            show_headline(shown, urgent)
        show_clients(shown, urgent)
    else:
        st.info("No client matches these filters.")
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
