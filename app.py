"""Starts the app: sign-in first, then the pages."""

import streamlit as st

from kestrel.ui import parts, sign_in

st.set_page_config(page_title="Kestrel account health", layout="wide")
# An error must not show file contents in the browser. The details are in the server's own window.
st.set_option("client.showErrorDetails", "none")

user = parts.signed_in_user()
pages = [
    st.Page(parts.CLIENTS_PAGE, title="Clients", default=True),
    st.Page(parts.CLIENT_PAGE, title="Client", visibility="hidden"),
    st.Page(parts.QBR_PAGE, title="Quarterly review", visibility="hidden"),
    st.Page(parts.ALERTS_PAGE, title="Alert email"),
    st.Page(parts.DATA_PAGE, title="Data"),
    st.Page(parts.HOW_PAGE, title="How it works"),
    st.Page(parts.EVALUATION_PAGE, title="Evaluation"),
    st.Page(parts.NEXT_PAGE, title="What's next"),
]
# Before the sign-in the Admin page is known too, so that a link to it stays open. After it, that page
# does not exist for anybody but an admin, and the list of clients opens instead.
if not user or parts.is_admin(user):
    pages.append(st.Page(parts.ADMIN_PAGE, title="Admin"))
page = st.navigation(pages, position="hidden")
if user:
    parts.show_frame(user)
    page.run()
else:
    sign_in.show_page()  # in place of the page, so a link from an email still opens it afterwards
