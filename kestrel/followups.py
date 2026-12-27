"""What to do next for one client, the most urgent first. Code reads the records, no AI is asked.

Every client has at least one point, also a healthy one: the dashboard is for the whole team, not only for
those who have a client in danger.
"""

from datetime import date

from kestrel import config
from kestrel.schema import Case, ClientView, DueIn, FollowUp, HealthScore, Opportunity, Signal, SignalKind

SOON_FIRST = list(DueIn)

# The next step of the score says the same as one of the points when both have these words.
SAME = (
    ("Settle the renewal", "Settle the renewal"),
    ("Start the renewal talk", "Start the renewal talk"),
    ("buy more", "buy more"),
    ("log the call", "Log a call"),
)


def follow_ups(client: ClientView) -> tuple[FollowUp, ...]:
    points = [
        *(_words(signal) for signal in _new_words(client)),
        *(_deal(client, deal) for deal in client.open_deals),
        *(_case(client, case) for case in client.open_cases),
        *([] if _is_on_hold(client) else _contract(client)),
        *_contact(client),
    ]
    points.sort(key=lambda point: SOON_FIRST.index(point.due))  # keeps the order within each group
    return tuple(_next_step_first(client, points) if client.score else points)


def _next_step_first(client: ClientView, points: list[FollowUp]) -> list[FollowUp]:
    """It takes the place of the point that says the same, with the reason of that point."""
    step = client.score.next_step
    same = next((point for point in points if _says_the_same(step, point.what)), None)
    others = [point for point in points if point is not same]
    urgent = client.score.band in config.NEEDS_ACTION
    due = DueIn.WEEK if urgent else min((point.due for point in points), key=SOON_FIRST.index)
    return [FollowUp(due=due, what=step, why=same.why if same else _reason(client.score)), *others]


def _says_the_same(step: str, what: str) -> bool:
    if what.startswith("Agree"):  # there can be several late deals, and the next step names one
        return step == what
    return any(in_step in step and in_point in what for in_step, in_point in SAME)


def _reason(score: HealthScore) -> str:
    known = [part.reason for part in score.losses] + list(score.missing)
    return ". ".join(known[:2]) or "Orders, support and deals are in order"


def _deal(client: ClientView, deal: Opportunity) -> FollowUp:
    late = (client.as_of - deal.close_on).days
    worth = f"₹{deal.value_lakh:,.0f} lakh, {deal.stage}"
    if late > 0:
        return FollowUp(
            due=DueIn.WEEK,
            what=f"Agree a new close date for {deal.name}",
            why=f"{worth}. {_days(late)} past its close date",
        )
    return FollowUp(
        due=DueIn.MONTH if -late <= config.DEAL_SOON_DAYS else DueIn.KEEP,
        what=f"Ask where the deal {deal.name} stands",
        why=f"{worth}. Closes in {_days(-late)}" if late else f"{worth}. Closes today",
    )


def _case(client: ClientView, case: Case) -> FollowUp:
    age = (client.as_of - case.opened_on).days
    if config.REPORT_REQUEST in case.subject.lower():
        why = f"They asked for it {_days(age)} ago. It is ready on the page “Reports”"
        return FollowUp(due=DueIn.WEEK, what="Send the delivery performance report", why=why)
    return FollowUp(
        due=DueIn.WEEK if age > config.CASE_OLD_DAYS else DueIn.MONTH,
        what=f"Give an answer on “{case.subject}”",
        why=f"Support case, open for {_days(age)}",
    )


def _new_words(client: ClientView) -> list[Signal]:
    """The serious ones first. An open case has its own point, so what AI found in it is left out here."""
    listed = {case.case_id for case in client.open_cases}
    found = [signal for signal in client.said if signal.source_id not in listed]
    return sorted(found, key=lambda signal: signal.kind not in config.SERIOUS_SIGNALS)


def _words(signal: Signal) -> FollowUp:
    due, what = config.SIGNAL_FOLLOW_UPS[signal.kind]
    source = config.SOURCE_NAMES[signal.source_kind]
    return FollowUp(due=due, what=what, why=f"“{signal.quote}” {source} of {_day(signal.seen_on)}")


def _is_on_hold(client: ClientView) -> bool:
    """Then their own words are the better point. A contract that ended is never on hold."""
    waits = any(signal.kind is SignalKind.RENEWAL_ON_HOLD for signal in _new_words(client))
    return waits and client.renewal_on >= client.as_of


def _contract(client: ClientView) -> list[FollowUp]:
    left = (client.renewal_on - client.as_of).days
    if left < 0:
        return [_point(DueIn.WEEK, "Settle the renewal", f"The contract ended {_days(-left)} ago")]
    if left <= config.RENEWAL_SOON_DAYS:
        return [_point(DueIn.MONTH, "Start the renewal talk", f"The contract ends in {_days(left)}")]
    return [_point(DueIn.KEEP, "Plan the renewal talk", f"The contract ends on {_day(client.renewal_on)}")]


def _contact(client: ClientView) -> list[FollowUp]:
    last = max((text.happened_on for text in client.logged), default=None)
    if last and (client.as_of - last).days <= config.CONTACT_DAYS:
        return []
    why = f"The last one is from {_day(last)}" if last else "There is no call or email in Salesforce"
    return [_point(DueIn.MONTH, "Log a call with this client", why)]


def _point(due: DueIn, what: str, why: str) -> FollowUp:
    return FollowUp(due=due, what=what, why=why)


def _days(number: int) -> str:
    return f"{number} day{'' if number == 1 else 's'}"


def _day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"
