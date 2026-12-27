"""Page: which records there are on each platform, and how they come together for one client."""

from collections.abc import Callable

import streamlit as st

from kestrel import access
from kestrel.schema import ClientView, Record, Role, Table, User
from kestrel.ui import graph, parts, tables
from kestrel.ui.tables import origin, show_rows

SALESFORCE, QUOTING, OUTLOOK = graph.PLATFORMS
SLACK, ENTRA = "Slack", "Microsoft Entra ID"
MAY_SEE = {
    Role.REP: "The clients of their own territories",
    Role.MANAGER: "The clients of the region",
    Role.HEAD: "All clients",
    Role.ADMIN: "All clients, and how the scan runs",
}
type Rows = list[tuple[str, ...]]


def records_of(clients: list[ClientView]) -> dict[str, list[Record]]:
    """The records that this user may see, by platform."""
    logged = [text for client in clients for text in client.logged]
    return {
        SALESFORCE: [
            *clients,
            *(deal for client in clients for deal in client.open_deals),
            *(case for client in clients for case in client.cases),
            *(text for text in logged if text.kind == "call"),
        ],
        QUOTING: [row for client in clients for row in (*client.orders, *client.deliveries)],
        OUTLOOK: [text for text in logged if text.kind == "email"],
        SLACK: [],
        ENTRA: access.demo_users(),
    }


def overview(records: dict[str, list[Record]]) -> Table:
    about = {
        SALESFORCE: (
            "Clients, deals, support cases and notes of calls",
            "Mocked: a local file",
            "Its normal API, with a user that can only read",
        ),
        QUOTING: (
            "Quotes and the order history",
            "Mocked: a local file",
            "The CSV file that it already writes every night",
        ),
        OUTLOOK: (
            "Emails with clients",
            "Mocked: a local file with the emails logged in Salesforce",
            "The emails that a rep logs in Salesforce, no mailbox",
        ),
        SLACK: (
            "Internal chat, no talks with clients",
            "Not read",
            "Not read either. It can bring an alert to a rep",
        ),
        ENTRA: ("The sign-in of all staff", "Mocked: a list of demo users", "The normal sign-in of Kestrel"),
    }
    return Table(
        title="Five systems",
        headings=("Platform", "What Kestrel has there", "In this demo", "With real data", "Records"),
        rows=[(name, *about[name], len(found)) for name, found in records.items()],
    )


def show_salesforce(clients: list[ClientView]) -> None:
    show_rows(
        "Clients",
        ("Client", "Territory", "Owner", "Contract ends"),
        ((one.name, one.territory, one.owner, one.renewal_on, origin(one)) for one in clients),
        "You have no clients yet.",
        "For the end of the contract the case gives only the month. We took its last day.",
    )
    tables.show_deals(clients)
    show_rows(
        "Support cases",
        ("Client", "Case", "Opened", "State"),
        (
            (
                one.name,
                case.subject,
                case.opened_on,
                f"Closed on {parts.long_day(case.closed_on)}" if case.closed_on else "Open",
                origin(case),
            )
            for one in clients
            for case in one.cases
        ),
        "There are no support cases of your clients.",
    )
    tables.show_calls(clients)


def show_quoting_tool(clients: list[ClientView]) -> None:
    quarters, values = tables.quarters_of(clients), tables.values_of(clients)
    show_rows(
        "Orders per quarter",
        ("Client", *(f"{quarter}, to {ends_on:%b %Y}" for ends_on, quarter in quarters)),
        (
            (
                one.name,
                *(values.get((one.account_id, ends_on), "None") for ends_on, _ in quarters),
                origin(*one.orders),
            )
            for one in clients
            if one.orders
        ),
        "Your clients have no orders yet.",
        "In ₹ lakh. The case names the quarters without dates. We chose the dates. "
        "Quotes are not in the extract, so the app does not use them.",
    )
    show_rows(
        "Deliveries",
        ("Client", "Promised for", "Delivered on", "Days late"),
        (
            (one.name, row.promised_on, row.delivered_on or "Not yet", row.days_late(one.as_of), origin(row))
            for one in clients
            for row in one.deliveries
        ),
        "There are no deliveries to your clients.",
        "The case has no delivery dates. We made them up to show what late deliveries look like. "
        "They change no score.",
    )


def show_slack(_: list[ClientView]) -> None:
    st.markdown(
        "Kestrel uses Slack for internal chat, not for talks with clients. So the app reads nothing from it, "
        "and we made up no messages."
    )


def show_entra(_: list[ClientView]) -> None:
    show_rows(
        "Demo users",
        ("Name", "Role", "Area", "Sees"),
        (
            (user.name, parts.ROLE_NAMES[user.role], area_of(user), MAY_SEE[user.role], origin(user))
            for user in access.demo_users()
        ),
        "There are no users.",
        "This list is the same for everybody, as on the sign-in page. Who sees which client is the same rule "
        "as in Salesforce today, and it holds for every page.",
    )


def area_of(user: User) -> str:
    return " and ".join(user.areas) or "All"


SHOW: dict[str, Callable[[list[ClientView]], None]] = {
    SALESFORCE: show_salesforce,
    QUOTING: show_quoting_tool,
    OUTLOOK: tables.show_emails,
    SLACK: show_slack,
    ENTRA: show_entra,
}


def show_platforms(clients: list[ClientView]) -> None:
    records = records_of(clients)
    every = [record for found in records.values() for record in found]
    made_up = sum(record.origin == "synthetic" for record in every)
    st.subheader("Platform by platform")
    st.caption(
        f"Mocked: all of this comes from local files. {len(every) - made_up} records come from the case "
        f"study, {made_up} are made up by us and marked. Where the case gives no exact day, we chose one and "
        "say so. You see the clients that you may open."
    )
    with st.container(key="paper_platforms"):
        parts.show_table(overview(records))
    for name, tab in zip(SHOW, st.tabs(list(SHOW)), strict=True):
        with tab, st.container(key=f"paper_{name.split()[0].lower()}"):
            SHOW[name](clients)


def show_page() -> None:
    st.title("The data behind the health")
    st.markdown(
        "Today a rep collects all this by hand before a review. The app reads it for all clients and "
        "connects the dots."
    )
    clients = access.list_clients(parts.signed_in_user().user_id)
    show_platforms(clients)
    st.subheader("Knowledge graph: how it comes together")
    graph.show_client_graph(clients)


show_page()
