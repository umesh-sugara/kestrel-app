"""The worth of the solution: the numbers of the written response, and what changes them."""

import pytest

from kestrel import config, worth

BASE = worth.work_out(**config.BASE_CASE)


def test_the_base_case_is_the_one_we_wrote_down():
    assert BASE.orders_kept_lakh == pytest.approx(160)
    assert BASE.margin_kept_lakh == pytest.approx(32)
    assert BASE.time_today_lakh == pytest.approx(162)
    assert BASE.hours_saved_per_week == pytest.approx(1.5)
    assert BASE.time_saved_lakh == pytest.approx(81)


def test_the_low_case_is_the_one_we_wrote_down():
    low = worth.work_out(**config.LOW_CASE)
    assert low.margin_kept_lakh == pytest.approx(16)
    assert low.time_saved_lakh == pytest.approx(40.5)


def test_running_it_costs_what_its_three_parts_cost():
    assert worth.running_cost() == (13, 20)


def test_it_pays_for_itself_when_enough_of_the_lost_orders_stay():
    enough = worth.work_out(**config.BASE_CASE | {"kept": BASE.share_that_pays})
    assert enough.margin_kept_lakh == pytest.approx(worth.running_cost()[1])
    assert BASE.share_that_pays == pytest.approx(0.3125)


def test_without_any_margin_it_never_pays():
    assert worth.work_out(**config.BASE_CASE | {"margin": 0}).share_that_pays is None


@pytest.mark.parametrize(
    "changed", [{"users": 0}, {"review_hours": config.REVIEW_HOURS_TODAY}, {"review_hours": 9}]
)
def test_no_time_is_saved_if_nobody_uses_it_or_a_review_takes_as_long_as_today(changed):
    assert worth.work_out(**config.BASE_CASE | changed).time_saved_lakh == 0


def test_saved_time_is_never_more_than_the_time_it_takes_today():
    best = worth.work_out(margin=1, kept=1, users=1, review_hours=0)
    assert best.time_saved_lakh <= best.time_today_lakh
