"""Page: one client. How healthy it is, what to do next, why, and the records behind it."""

from collections.abc import Callable

import altair as alt
import streamlit as st
from markupsafe import Markup

from kestrel import access, config
from kestrel.schema import ActionKind, ClientView, Section, SignalKind, Step
from kestrel.ui import parts


def show_top(client: ClientView) -> None:
    st.title(client.name)
    step = client.score.next_step if client.score else "The last scan has no result for this client"
    parts.show(
        parts.html(
            '<div class="k-panel" style="{style}">{plate}'
            '<p class="k-next"><strong>Do next</strong><br>{step}</p>'
            '<p class="k-quiet k-facts">{owner}, {territory}. {renewal}</p></div>',
            style=parts.band_style(parts.band_of(client)),
            plate=parts.plate(client),
            step=step,
            owner=client.owner,
            territory=client.territory,
            renewal=parts.renewal(client),
        )
    )


def record_names(client: ClientView) -> dict[str, str]:
    """What the ID of a record means to a person."""
    names = {client.account_id: "Client record"}
    names |= {signal.source_id: parts.source(signal) for signal in client.result.signals}
    names |= {row.orders_id: f"Orders {row.quarter}, {parts.money(row.value_lakh)}" for row in client.orders}
    for row in client.deliveries:
        late = row.days_late(client.as_of)
        state = f"{parts.counted(late, 'day')} late" if late else "on time"
        names[row.delivery_id] = f"Delivery promised for {parts.long_day(row.promised_on)}, {state}"
    names |= {case.case_id: f"Case “{case.subject}”" for case in client.cases}
    names |= {deal.opportunity_id: f"Deal “{deal.name}”" for deal in client.open_deals}
    return names


def evidence(names: list[str]) -> Markup:
    """The records behind a point. A long list opens with a click, so that a point stays quick to read."""
    if len(names) <= config.EVIDENCE_SHOWN:
        return parts.html('<br><span class="k-quiet">{}</span>', ". ".join(names))
    return parts.html(
        '<details class="k-quiet"><summary>{} and {} more records</summary>{}</details>',
        names[0],
        len(names) - 1,
        ". ".join(names[1:]),
    )


def show_brief(client: ClientView) -> None:
    result = client.result
    if not result:
        return
    st.subheader("Summary")
    if not result.brief:
        failed = [state for state in result.steps.values() if state in config.WHY_NOT]
        reason = config.WHY_NOT[failed[0]] if failed else "no statement passed the checks"
        st.info(f"There is no AI summary in this scan, because {reason}. The score below does not need AI.")
        return
    names = record_names(client)
    points = {
        section: [point for point in result.brief.points if point.section is section] for section in Section
    }
    rows = parts.join(
        parts.html(
            "<section><h3>{}</h3><ul>{}</ul></section>",
            config.SECTION_NAMES[section],
            parts.join(
                parts.html(
                    "<li>{}{}</li>",
                    point.text,
                    evidence([names.get(record_id, "An older record") for record_id in point.evidence_ids]),
                )
                for point in group
            ),
        )
        for section, group in points.items()
        if group
    )
    parts.show(parts.html('<div class="k-panel k-brief">{}</div>', rows))
    removed = (
        f" Findings and sentences of AI that our checks refused: {result.dropped}." if result.dropped else ""
    )
    st.caption(f"Written by AI from the records named under each point.{removed}")


def show_email(client: ClientView) -> None:
    if not (client.result and client.result.brief and client.result.brief.email):
        return
    email = client.result.brief.email
    with st.expander("Email draft to the client", icon=":material/mail:"):
        parts.show(
            parts.html(
                '<div class="k-panel"><p><strong>{}</strong></p><p class="k-letter">{}</p></div>',
                email.subject,
                email.body,
            )
        )
        st.caption("Written by AI. Mocked: this is a preview, and nothing is sent from here.")
        if st.button("I checked this draft"):
            save_action(client, ActionKind.DRAFT_CHECKED)


def show_actions(client: ClientView) -> None:
    """What people did, and the answers to an alert. Without an alert there is nothing to answer."""
    needs_answer = parts.band_of(client) in config.NEEDS_ACTION
    if not (needs_answer or client.actions):
        return
    st.subheader("What was done")
    if needs_answer:
        names, days = config.ACTION_NAMES, config.QUIET_DAYS_AFTER
        with st.form("answer", enter_to_submit=False):
            note = st.text_input(
                "Note for your team, if you want to add one",
                max_chars=config.NOTE_LENGTH,
                key=f"note_{client.account_id}_{len(client.actions)}",  # a new, empty field after each answer
            )
            with st.container(horizontal=True):
                chosen = [kind for kind in days if st.form_submit_button(names[kind])]
            everybody = config.QUIET_FOR_EVERYBODY
            quiet = " and ".join(f"{days[kind]} days after “{names[kind]}”" for kind in everybody)
            own = " and ".join(
                f"“{names[kind]}” stops it for {days[kind]} days" for kind in days if kind not in everybody
            )
            st.caption(
                f"Nobody gets a new alert about this client for {quiet}. {own}, and only for you. "
                "If its health gets worse, the alert comes back at once."
            )
        if chosen:
            save_action(client, chosen[0], note)
    lines = parts.join(parts.html("<li>{}</li>", parts.action_line(action)) for action in client.actions)
    parts.show(parts.html('<div class="k-panel"><ul class="k-lines">{}</ul></div>', lines))


def save_action(client: ClientView, kind: ActionKind, note: str = "") -> None:
    """The access check runs again, because the page may have been open for hours."""
    try:
        access.record_action(parts.signed_in_user().user_id, client.account_id, kind, note)
    except (access.AccessDenied, access.NoResult) as refusal:
        st.error(str(refusal))
    else:
        st.rerun()


def show_words(client: ClientView) -> None:
    """The serious words first, then the newest. An open case has its own place on the page, so only what is
    serious in it stands here too."""
    st.subheader("What the client said")
    if not client.result:
        st.markdown("The last scan has no result for this client.")
        return
    if not client.was_read:
        reason = config.WHY_NOT.get(client.result.steps.get(Step.SIGNAL), "it did not run")
        st.info(f"AI did not read the notes, because {reason}. The score uses numbers only.")
        return
    listed = {case.case_id for case in client.open_cases}
    serious = [signal for signal in client.said if signal.kind in config.SERIOUS_SIGNALS]
    others = [signal for signal in client.said if signal not in serious and signal.source_id not in listed]
    said = serious + others
    if said:
        parts.show(
            parts.html('<div class="k-panel k-quotes">{}</div>', parts.join(parts.quote(one) for one in said))
        )
    elif client.said:
        st.markdown("Only the open cases below say something. AI found nothing else to report.")
    elif client.texts:
        st.markdown(f"AI read all {client.texts} notes, emails and cases and found nothing to report.")
    else:
        st.markdown("There is no note, email or case for this client.")
    for signal in client.result.signals:
        if signal.kind is SignalKind.INSTRUCTION_TO_AI:
            st.warning(
                f"{parts.source(signal)}: a sentence in it tries to give orders to AI. It was ignored."
            )


def show_reasons(client: ClientView) -> None:
    st.subheader("Why this score")
    if not client.score:
        st.info("There is no score yet. The records of this client are below.")
        return
    tracks = parts.join(
        parts.html(
            "<section><div><strong>{name}</strong><span>{points:.0f} of {out_of}</span></div>"
            '<p class="k-track"><span style="width:{share:.0f}%"></span></p><p>{reason}</p></section>',
            name=config.PART_NAMES[part.name],
            points=part.points,
            out_of=part.out_of,
            share=100 * part.points / part.out_of,
            reason=part.reason,
        )
        for part in client.score.parts
    )
    unknown = parts.join(
        parts.html("<section><strong>Not known</strong><p>{}</p></section>", text)
        for text in client.score.missing
    )
    parts.show(
        parts.html(
            '<div class="k-panel"><div class="k-parts" style="{}">{}{}</div></div>',
            parts.band_style(client.score.band),
            tracks,
            unknown,
        )
    )
    if "deals" not in {part.name for part in client.score.parts}:
        st.caption("No open deal, so the score is made from the other parts only.")


def show_orders(client: ClientView) -> None:
    st.subheader("Orders per quarter")
    average = parts.own_average(client)
    line = "" if average is None else f". The dashed line is the client's own average before, {average:.1f}"
    st.caption(f"In ₹ lakh{line}")
    if not client.orders:
        st.info("This client has no orders yet.")
        return
    parts.show_orders_chart(parts.last_quarters(client), parts.band_color(parts.band_of(client)), average)


def show_open_work(client: ClientView) -> None:
    st.subheader("Open cases and deals")
    items = [
        (
            f"{case.opened_on.day} {case.opened_on:%b}",
            case.subject,
            f"Open for {parts.counted((client.as_of - case.opened_on).days, 'day')}",
        )
        for case in client.open_cases
    ]
    for deal in client.open_deals:
        late = (client.as_of - deal.close_on).days
        state = (
            f"{parts.counted(late, 'day')} past its close date"
            if late > 0
            else f"closes on {parts.long_day(deal.close_on)}"
        )
        items.append(("Deal", f"{deal.name}, {parts.money(deal.value_lakh)}", f"{deal.stage}, {state}"))
    if not items:
        st.markdown("Nothing is open for this client.")
        return
    rows = parts.join(
        parts.html('<li><b>{}</b><span>{}<br><span class="k-quiet">{}</span></span></li>', *item)
        for item in items
    )
    parts.show(parts.html('<div class="k-panel"><ul class="k-reasons k-records">{}</ul></div>', rows))


def show_deliveries(client: ClientView) -> None:
    st.subheader("Days late per delivery")
    if not client.deliveries:
        st.markdown("There are no deliveries for this client.")
        return
    if any(delivery.origin == "synthetic" for delivery in client.deliveries):
        st.caption("These delivery dates are made up for the demo, because the case has none")
    rows = [
        {
            "promised": f"{delivery.promised_on.day} {delivery.promised_on:%b}",
            "late": delivery.days_late(client.as_of),
            "state": "Delivered" if delivery.delivered_on else "Not delivered yet",
        }
        for delivery in client.deliveries
    ]
    base = alt.Chart(alt.Data(values=rows)).encode(
        x=alt.X("promised:N", sort=None, title="Promised for", axis=alt.Axis(labelAngle=0, ticks=False)),
        y=alt.Y("late:Q", title=None, axis=alt.Axis(tickCount=4, tickMinStep=1)),
        tooltip=[
            alt.Tooltip("promised:N", title="Promised for"),
            alt.Tooltip("late:Q", title="Days late"),
            alt.Tooltip("state:N", title="State"),
        ],
    )
    bars = base.mark_bar(size=24, cornerRadiusEnd=4, color=st.get_option("theme.primaryColor"))
    values = ", ".join(f"{row['promised']} {row['late']}" for row in rows)
    st.altair_chart(
        (bars + base.mark_text(dy=-9).encode(text="late:Q")).properties(height=220),
        alt=f"Days late per delivery: {values}",
    )


def show_side_by_side(client: ClientView, *show_parts: Callable[[ClientView], None]) -> None:
    with st.grid(2, min_column_width=360, gap="medium"):
        for show_part in show_parts:
            with st.container():
                show_part(client)


def show_client(client: ClientView) -> None:
    show_top(client)
    st.page_link(
        parts.QBR_PAGE,
        label="Quarterly review, as page and Excel file",
        icon=":material/table_view:",
        query_params={"client": client.account_id},
    )
    show_brief(client)
    show_email(client)
    show_side_by_side(client, show_reasons, show_words)
    show_actions(client)
    show_side_by_side(client, show_orders, show_open_work, show_deliveries)
    st.caption(f"As of {parts.long_day(client.as_of)}. Mocked: data comes from local files, not Salesforce.")


def show_page() -> None:
    st.page_link(parts.CLIENTS_PAGE, label="All clients", icon=":material/arrow_back:")
    if client := parts.open_or_refuse(access.open_client):
        show_client(client)


show_page()
