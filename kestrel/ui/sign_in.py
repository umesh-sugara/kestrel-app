"""Page: choose who you are. Mocked, because the demo has no Microsoft sign-in."""

import streamlit as st

from kestrel import access
from kestrel.ui import parts


def show_page() -> None:
    st.title("Kestrel account health")
    st.caption(
        "Mocked sign-in: pick a demo user. Kestrel's own staff would sign in with their Microsoft account."
    )
    users = {user.user_id: parts.describe(user) for user in access.demo_users()}
    # A form sends the choice and the click together, so a fast click cannot sign in the previous choice.
    with st.form("sign_in", border=False):
        chosen = st.selectbox("Sign in as", users, format_func=users.get, width=420)
        if st.form_submit_button("Sign in", type="primary"):
            st.session_state["user_id"] = chosen
            st.rerun()
