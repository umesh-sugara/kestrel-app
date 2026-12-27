"""Page: the email that the signed-in user would get after the nightly scan."""

import streamlit as st

from kestrel import alerts, config
from kestrel.schema import Alert, AlertEmail
from kestrel.ui import parts


def show_alert(alert: Alert, reader: str) -> None:
    owner = f"{alert.owner}, {alert.territory}" if alert.owner != reader else ""
    parts.show(
        parts.html(
            '<div class="k-panel k-alert" style="{style}"><p><span class="k-chip">{health}</span> '
            '<span class="k-quiet">{owner}</span></p><h3>{name}</h3><p>{reasons}</p>'
            '<p class="k-next"><strong>Do next</strong><br>{step}</p></div>',
            style=parts.band_style(alert.band),
            health=config.BAND_NAMES[alert.band],
            owner=owner,
            name=alert.client,
            reasons=". ".join(alert.reasons),
            step=alert.next_step,
        )
    )
    parts.show_client_link(alert.account_id, f"Open {alert.client}")


def show_handled(email: AlertEmail) -> None:
    lines = parts.join(
        parts.html(
            '<li><strong>{}</strong>, {}<br>{} <span class="k-quiet">No alert until {}, unless it gets '
            "worse.</span></li>",
            alert.client,
            config.BAND_NAMES[alert.band],
            parts.action_line(alert.handled, with_note=False),  # an email can be passed on
            parts.long_day(alert.quiet_until),
        )
        for alert in email.handled
    )
    parts.show(
        parts.html(
            '<div class="k-panel"><h3>Somebody already acted</h3><ul class="k-lines">{}</ul></div>', lines
        )
    )


def show_page() -> None:
    email = alerts.email_for(parts.signed_in_user().user_id)
    st.title("Alert email")
    st.markdown(
        "This is what you would get in the morning after the nightly scan. "
        "Mocked: this is a preview, and nothing is sent."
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
    if not (email.alerts or email.handled):
        return
    with st.container(key="paper_email"):
        if email.alerts:
            parts.show(
                parts.html(
                    '<div class="k-panel"><p class="k-quiet">To {}</p><h2>{}</h2></div>',
                    email.to,
                    email.subject,
                )
            )
        for alert in email.alerts:
            with st.container(gap="xsmall"):
                show_alert(alert, email.to)
        if email.handled:
            show_handled(email)


show_page()
