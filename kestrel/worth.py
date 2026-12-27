"""What the solution is worth per year. Plain arithmetic on the numbers of Kestrel and our assumptions."""

from kestrel import config
from kestrel.schema import Worth


def work_out(margin: float, kept: float, users: float, review_hours: float) -> Worth:
    """`margin`, `kept` and `users` are shares from 0 to 1. `kept` is the part of the lost orders that stays,
    `review_hours` the time that one quarterly review takes with the app."""
    payroll = config.REPS * config.REP_COST_LAKH
    reviews = config.ACCOUNTS_PER_REP * config.REVIEWS_PER_YEAR
    hours_per_review = max(config.REVIEW_HOURS_TODAY - review_hours, 0)
    hours_saved = min(
        reviews * hours_per_review * users / config.WORKING_WEEKS, config.PREPARING_HOURS_PER_WEEK
    )
    return Worth(
        orders_kept_lakh=config.LOST_ORDERS_LAKH * kept,
        margin_kept_lakh=config.LOST_ORDERS_LAKH * kept * margin,
        time_today_lakh=payroll * config.PREPARING_HOURS_PER_WEEK / config.HOURS_PER_WEEK,
        hours_saved_per_week=hours_saved,
        time_saved_lakh=payroll * hours_saved / config.HOURS_PER_WEEK,
        share_that_pays=running_cost()[1] / (config.LOST_ORDERS_LAKH * margin) if margin else None,
    )


def running_cost() -> tuple[float, float]:
    """The lowest and the highest guess for one year, in lakh rupees."""
    lowest, highest = zip(*config.RUNNING_COSTS_LAKH.values(), strict=True)
    return sum(lowest), sum(highest)
