"""Page: the quarterly review of one client. The same tables as in the two Excel files it offers."""

import streamlit as st

from kestrel import qbr
from kestrel.schema import QbrCustomer, QbrInternal
from kestrel.ui import parts

EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def show_review(review: QbrCustomer | QbrInternal, key: str, sheet_names: list[str]) -> None:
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
    with st.container(key=f"paper_{key}"):
        for name in sheet_names:
            for table in qbr.sheets(review)[name]:
                parts.show_table(table)
            if name == "Orders" and isinstance(review, QbrCustomer) and review.orders:
                parts.show_orders_chart(review.orders, st.get_option("theme.primaryColor"))


def show_page() -> None:
    account_id = st.query_params.get("client", "")
    review = parts.open_or_refuse(qbr.for_us)
    if not review:
        st.page_link(parts.CLIENTS_PAGE, label="All clients", icon=":material/arrow_back:")
        return
    customer = review.customer
    st.page_link(
        parts.CLIENT_PAGE,
        label="Back to the client",
        icon=":material/arrow_back:",
        query_params={"client": account_id},
    )
    st.title(f"Quarterly review: {customer.client}")
    for_client, for_us = st.tabs(["For the client", "For us only"])
    with for_client:
        st.markdown(
            "This file has only what the client may see: no score, no notes, no deals. "
            "Read it before you send it. Mocked: nothing is sent from here."
        )
        show_review(customer, "client", list(qbr.sheets(customer)))
    with for_us:
        st.markdown(f"**{qbr.WARNING}** The Excel file also has the sheets of the client's file.")
        show_review(review, "internal", ["Internal"])


show_page()
