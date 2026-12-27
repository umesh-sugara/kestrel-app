"""Who gets which alert, and its text. Nothing is sent: the app shows the email as a preview."""

from datetime import date, timedelta

from kestrel import access, config
from kestrel.schema import Alert, AlertAction, AlertEmail, ClientView


def email_for(user_id: str) -> AlertEmail:
    """One email per person, with one part per client, because many emails are soon ignored."""
    reader = access.user(user_id)
    about = config.ALERTS_FOR.get(reader.role, ())
    entries = [
        _alert(client, user_id)
        for client in access.list_clients(user_id)
        if client.score and client.score.band in about
    ]
    alerts = [entry for entry in entries if entry.handled is None]
    return AlertEmail(
        to=reader.name,
        subject=f"{len(alerts)} client{' needs' if len(alerts) == 1 else 's need'} action",
        alerts=alerts,
        handled=[entry for entry in entries if entry.handled],
    )


def _alert(client: ClientView, user_id: str) -> Alert:
    score = client.score
    reasons = [part.reason for part in score.losses[:1]]
    if score.lowered_by:
        reasons.append("A note or an email has a serious warning")
    handled, quiet_until = _quiet(client, user_id)
    return Alert(
        account_id=client.account_id,
        client=client.name,
        owner=client.owner,
        territory=client.territory,
        band=score.band,
        reasons=reasons,
        next_step=score.next_step,
        # An email can be passed on, so what somebody wrote stays on the page of the client.
        handled=handled and handled.model_copy(update={"note": ""}),
        quiet_until=quiet_until,
    )


def _quiet(client: ClientView, user_id: str) -> tuple[AlertAction, date] | tuple[None, None]:
    """The newest answer that counts for this person, and its last quiet day.

    It ends early when the health got worse since then. "Later" of one person hides nothing from the others.
    """
    answers = [
        action
        for action in client.actions
        if action.kind in config.QUIET_FOR_EVERYBODY
        or (action.kind in config.QUIET_DAYS_AFTER and action.user_id == user_id)
    ]
    if not answers:
        return None, None
    newest = answers[0]
    until = newest.at.date() + timedelta(days=config.QUIET_DAYS_AFTER[newest.kind])
    is_worse = config.URGENCY.index(client.score.band) < config.URGENCY.index(newest.band)
    return (None, None) if is_worse or client.as_of > until else (newest, until)
