"""Page: the reports. Each one is shown as it is in its Excel file."""

import streamlit as st

from kestrel import access, qbr
from kestrel.schema import ClientView, DeliveryReport, QbrCustomer, Table
from kestrel.ui import parts

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TABS = ("Quarterly review", "Delivery performance", "Internal review", "All your clients")
SOURCES = Table(
    title="Where each part comes from",
    headings=("Part of a report", "Comes from", "Made by"),
    rows=(
        ("Orders per quarter", "Quoting tool, its CSV file of every night", "Code"),
        ("Deliveries and days late", "Made up for the demo. The case has no delivery dates", "Code"),
        ("Support cases, open deals, end of the contract", "Salesforce Sales Cloud", "Code"),
        ("Health and next step, only in the internal files", "Orders, support cases and deals", "Code"),
        (
            "What was said, and the summary, only in the internal review",
            "Notes of calls and emails logged in Salesforce",
            "AI, checked against the records",
        ),
    ),
)


def show_download(review: qbr.Review, key: str) -> None:
    st.download_button(
        "Download the Excel file",
        data=qbr.workbook(review),
        file_name=qbr.file_name(review),
        mime=EXCEL,
        key=f"download_{key}",
        on_click="ignore",
        type="primary",
        icon=":material/download:",
    )


def show_report(review: qbr.Review, key: str, sheet_names: list[str] | None = None) -> None:
    show_download(review, key)
    sheets = qbr.sheets(review)
    with st.container(key=f"paper_{key}"):
        for name in sheet_names or sheets:
            for table in sheets[name]:
                parts.show_table(table)
            if name == "Orders" and isinstance(review, QbrCustomer) and review.orders:
                parts.show_orders_chart(review.orders, st.get_option("theme.primaryColor"))


def show_deliveries(report: DeliveryReport) -> None:
    if report.asked_on:
        st.info(
            f"{report.client} asked for this report on {parts.long_day(report.asked_on)}, and that case is "
            "still open."
        )
    st.markdown(
        "How punctual we were, for the client. Why a delivery was late is in none of our systems, so add it "
        "yourself before you send this. Mocked: nothing is sent from here."
    )
    show_report(report, "deliveries")


def show_reports(account_id: str) -> None:
    user_id = parts.signed_in_user().user_id
    review = qbr.for_us(user_id, account_id)
    quarterly, deliveries, internal, everybody = st.tabs(TABS)
    with quarterly:
        st.markdown(
            "This file has only what the client may see: no score, no notes, no deals. "
            "Read it before you send it. Mocked: nothing is sent from here."
        )
        show_report(review.customer, "client")
    with deliveries:
        show_deliveries(qbr.for_deliveries(user_id, account_id))
    with internal:
        st.markdown(f"**{qbr.WARNING}** The Excel file also has the sheets of the client's file.")
        show_report(review, "internal", ["Internal"])
    with everybody:
        st.markdown(f"**{qbr.WARNING}** One file with every client you may see, for example for your team.")
        show_report(qbr.for_all(user_id), "all")


def remember() -> None:
    """The chosen client is in the address, so that a link or a reload opens the same reports."""
    st.query_params["client"] = st.session_state["report_client"]


def choose_client(clients: list[ClientView]) -> str:
    names = {client.account_id: client.name for client in clients}
    asked = st.query_params.get("client") or next(iter(names))
    if asked in names:
        st.session_state["report_client"] = asked
    st.selectbox("Client", names, format_func=names.get, key="report_client", on_change=remember, width=360)
    return asked


def show_page() -> None:
    st.title("Reports")
    clients = access.list_clients(parts.signed_in_user().user_id)
    if not clients:
        st.info("No client is assigned to you.")
        return
    st.markdown(
        "Ready Excel files for a client or for your own team. They open in Google Sheets too. Code fills "
        "them from the records, so nobody copies numbers by hand."
    )
    account_id = choose_client(clients)
    if parts.open_or_refuse(lambda user_id, _: access.open_client(user_id, account_id)):
        show_reports(account_id)
        with st.container(key="paper_sources"):
            parts.show_table(SOURCES)


show_page()
