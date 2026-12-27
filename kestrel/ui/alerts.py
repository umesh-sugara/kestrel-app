"""Page: the email that the signed-in user would get after the nightly scan. Its rows open with a click."""

import streamlit as st
from markupsafe import Markup

from kestrel import access, alerts
from kestrel.schema import Alert, AlertEmail, ClientView, User
from kestrel.ui import parts
from kestrel.ui.client_table import HEALTH, NAME, NEXT_STEP, Column, name_only, show_table, two_lines


def why(alert: Alert) -> str:
    return ". ".join(alert.reasons)


def answer(alert: Alert) -> Markup:
    done = parts.action_line(alert.handled)
    return two_lines(done, f"No alert until {parts.long_day(alert.quiet_until)}, unless it gets worse")


def show_email(email: AlertEmail, clients: dict[str, ClientView], reader: User) -> None:
    by_client = {alert.account_id: alert for alert in (*email.alerts, *email.handled)}
    others = any(alert.owner != reader.name for alert in by_client.values())
    client = NAME if others else Column(NAME.name, NAME.shape, name_only)
    if email.alerts:
        parts.show(
            parts.html(
                '<div class="k-panel k-letter-head"><p>To <strong>{}</strong></p>'
                "<p>Subject <strong>{}</strong></p></div>",
                email.to,
                email.subject,
            )
        )
        reason = Column("Why", "wide", lambda one: why(by_client[one.account_id]))
        rows = [clients[alert.account_id] for alert in email.alerts]
        show_table("alerts", (HEALTH, client, reason, NEXT_STEP), rows)
    if email.handled:
        st.subheader("Somebody already acted")
        done = Column("What was done", "wide", lambda one: answer(by_client[one.account_id]))
        rows = [clients[alert.account_id] for alert in email.handled]
        show_table("handled", (HEALTH, client, done), rows)


def show_page() -> None:
    reader = parts.signed_in_user()
    email = alerts.email_for(reader.user_id)
    st.title("Alert email")
    st.markdown(
        "This is what you would get in the morning after the nightly scan. "
        "Mocked: this is a preview, and nothing is sent. Click on a client to see why."
    )
    if not email.alerts:
        st.info(
            "No email for you now. "
            + (
                "Somebody already acted on each alert."
                if email.handled
                else "No client of yours has an alert."
            )
        )
    show_email(email, {one.account_id: one for one in access.list_clients(reader.user_id)}, reader)


show_page()
