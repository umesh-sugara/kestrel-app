"""Score and band of one client. Plain arithmetic, no AI: the same records always give the same score."""

from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from kestrel import config, privacy
from kestrel.schema import AccountData, Band, HealthScore, Opportunity, ScorePart, Signal, SignalKind

BEST_FIRST = list(config.BAND_FLOORS)


def score(data: AccountData, signals: Sequence[Signal], as_of: date) -> HealthScore:
    average = _own_average(data)
    change = data.orders[-1].value_lakh / average - 1 if average else None
    parts = [part for part in (_orders(data, change), _support(data), _deals(data, as_of)) if part]
    points = round(100 * sum(part.points for part in parts) / sum(part.out_of for part in parts))
    band = next(band for band, floor in config.BAND_FLOORS.items() if points >= floor)
    band, lowered_by = _lower(band, signals)
    since = as_of - timedelta(days=config.QUIET_DAYS)
    talked = any(activity.happened_on >= since for activity in data.activities)
    is_quiet = not (talked or data.open_deals or any(case.opened_on >= since for case in data.cases))
    # Too little data replaces a good band only. A warning always stays visible.
    if (change is None or is_quiet) and band in (Band.VERY_GOOD, Band.GOOD):
        points, band = None, Band.NOT_ENOUGH_DATA
    return HealthScore(
        points=points,
        band=band,
        parts=parts,
        order_change=change,
        order_gap=data.orders[-1].value_lakh - average if average else None,
        next_step=_next_step(data, signals, band, parts, as_of),
        missing=_missing(change, talked),
        lowered_by=lowered_by,
    )


def _own_average(data: AccountData) -> float:
    """The average of all quarters before the last one. Zero when there is nothing to compare with."""
    earlier = [quarter.value_lakh for quarter in data.orders[:-1]]
    return sum(earlier) / len(earlier) if earlier else 0


def _orders(data: AccountData, change: float | None) -> ScorePart | None:
    if change is None:
        return None
    share = (config.ORDER_FALL_ZERO_POINTS + change) / (
        config.ORDER_FALL_ZERO_POINTS - config.ORDER_FALL_IGNORED
    )
    size, direction = f"{abs(change):.0%}", "below" if change < 0 else "above"
    return ScorePart(
        name="orders",
        points=config.ORDERS_POINTS * min(1, max(0, share)),
        out_of=config.ORDERS_POINTS,
        reason="Orders same as own average" if size == "0%" else f"Orders {size} {direction} own average",
        evidence_ids=[quarter.orders_id for quarter in data.orders],
    )


def _count_cases(data: AccountData) -> str:
    count = len(data.open_cases)
    return f"{count} open case{'' if count == 1 else 's'}"


def _support(data: AccountData) -> ScorePart:
    return ScorePart(
        name="support",
        points=max(0, config.SUPPORT_POINTS - config.POINTS_PER_OPEN_CASE * len(data.open_cases)),
        out_of=config.SUPPORT_POINTS,
        reason=_count_cases(data) if data.open_cases else "No open cases",
        evidence_ids=[case.case_id for case in data.open_cases],
    )


def _first_deal(data: AccountData) -> Opportunity | None:
    """The open deal that closes first, or is the most overdue."""
    return min(data.open_deals, key=lambda deal: deal.close_on, default=None)


def _deals(data: AccountData, as_of: date) -> ScorePart | None:
    deal = _first_deal(data)
    if deal is None:
        return None
    days_late = (as_of - deal.close_on).days
    if days_late <= 0:
        points, reason = config.DEALS_POINTS, "No deal is past its close date"
    else:
        points = config.LATE_DEAL_POINTS if days_late <= config.LATE_DEAL_DAYS else 0
        reason = f"Deal {days_late} day{'' if days_late == 1 else 's'} past its close date"
    return ScorePart(
        name="deals",
        points=points,
        out_of=config.DEALS_POINTS,
        reason=reason,
        evidence_ids=[deal.opportunity_id],
    )


def _lower(band: Band, signals: Sequence[Signal]) -> tuple[Band, str | None]:
    """One serious signal lowers the band by one, and at least to "attention". More of them do not add up."""
    serious = next((signal for signal in signals if signal.kind in config.SERIOUS_SIGNALS), None)
    if serious is None or band is Band.DANGER:
        return band, None
    one_lower = BEST_FIRST[BEST_FIRST.index(band) + 1]
    return max(one_lower, Band.ATTENTION, key=BEST_FIRST.index), serious.source_id


def _next_step(
    data: AccountData, signals: Sequence[Signal], band: Band, parts: Iterable[ScorePart], as_of: date
) -> str:
    """What the sales rep should do first. Code writes it, so every client has one, also without AI."""
    if band in (Band.DANGER, Band.ATTENTION):
        return f"Call this week: {_what_to_ask(data, parts)}"
    if band is Band.NOT_ENOUGH_DATA:
        return "Call to hear how things are, then log the call"
    ends_on = data.account.renewal_on
    if ends_on < as_of:
        return f"Settle the renewal, the contract ended on {_day(ends_on)}"
    first_deal = _first_deal(data)
    if first_deal and first_deal.close_on < as_of:
        return f"Agree a new close date for {privacy.shown(first_deal.name)}"
    if (ends_on - as_of).days <= config.RENEWAL_SOON_DAYS:
        return f"Start the renewal talk, the contract ends on {_day(ends_on)}"
    wants_more = any(signal.kind is SignalKind.GROWTH_INTEREST for signal in signals)
    if data.open_cases:
        return f"Close the {_count_cases(data)}" + (
            ", then reply to their wish to buy more" if wants_more else ""
        )
    return "They want to buy more. Reply this week" if wants_more else "Nothing urgent. Keep in touch"


def _what_to_ask(data: AccountData, parts: Iterable[ScorePart]) -> str:
    """About the two parts that lost the most points."""
    lost = [part for part in parts if part.points < part.out_of]
    lost.sort(key=lambda part: part.points - part.out_of)
    questions = {
        "orders": "ask why orders fell",
        "support": f"bring answers on {_count_cases(data)}",
        "deals": "agree a new close date for the late deal",
    }
    return (
        " and ".join(questions[part.name] for part in lost[:2]) or "ask about the warning in the last notes"
    )


def _day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _missing(change: float | None, talked: bool) -> list[str]:
    missing = []
    if change is None:
        missing.append("No earlier orders to compare with")
    if not talked:
        missing.append(f"No call or email logged in the last {config.QUIET_DAYS} days")
    return missing
