"""Starts the app: sign-in first, then the pages."""

import streamlit as st

from kestrel.ui import parts, sign_in

st.set_page_config(page_title="Kestrel account health", layout="wide")
# An error must not show file contents in the browser. The details are in the server's own window.
st.set_option("client.showErrorDetails", "none")

user = parts.signed_in_user()
is_admin = parts.is_admin(user)
admin_pages = [st.Page(parts.ADMIN_PAGE, title="Admin", default=is_admin)]
client_pages = [
    st.Page(parts.CLIENTS_PAGE, title="Clients", default=not is_admin),
    st.Page(parts.CLIENT_PAGE, title="Client", visibility="hidden"),
    st.Page(parts.QBR_PAGE, title="Quarterly review", visibility="hidden"),
    st.Page(parts.ALERTS_PAGE, title="Alert email"),
]
# Before the sign-in every page is known, so that a link stays open. After it, a page of the other
# kind of user does not exist, and the own first page opens instead.
own_pages = admin_pages if is_admin else client_pages if user else client_pages + admin_pages
page = st.navigation([*own_pages, st.Page(parts.NEXT_PAGE, title="What's next")], position="hidden")
if user:
    parts.show_frame(user)
    page.run()
else:
    sign_in.show_page()  # in place of the page, so a link from an email still opens it afterwards
