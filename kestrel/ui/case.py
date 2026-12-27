"""Page: the questions of the case study, each with our answer. The same for everybody, no client names."""

from pathlib import Path

import streamlit as st

from kestrel import config, worth
from kestrel.schema import Table, Worth
from kestrel.ui import case_words, parts
from kestrel.ui.case_words import Criterion, Drawn, Lines, Link, Quote, Topic


def show_criterion(one: Criterion) -> None:
    parts.show(
        parts.html(
            '<div class="k-asked"><h3>{}</h3><p class="k-quiet">{}</p><p>{}</p></div>',
            one.name,
            one.asks,
            one.answer,
        )
    )
    for link in one.links:
        show_link(link)


def show_link(link: Link) -> None:
    st.page_link(link.page, label=link.label, query_params=link.query or None)


def show_rollout() -> None:
    tracks = parts.join(
        parts.html(
            "<section><div><strong>{name}</strong><span>{reps} of {all_reps} reps</span></div>"
            '<p class="k-track"><span style="width:{share:.0f}%"></span></p><p>{text}</p></section>',
            name=name,
            reps=reps,
            all_reps=config.REPS,
            share=100 * reps / config.REPS,
            text=text,
        )
        for name, reps, text in case_words.STEPS
    )
    color = st.get_option("theme.primaryColor")
    parts.show(
        parts.html(
            '<div class="k-panel"><div class="k-parts" style="--health:{}">{}</div></div>', color, tracks
        )
    )


def show_production() -> None:
    """The written response shows the same drawing. A phone scrolls sideways, so that it stays readable."""
    with st.container(key="paper_wide"):
        st.image(Path(__file__).with_name("production.svg").read_text(encoding="utf-8"), width="stretch")


def ask_for_numbers() -> Worth:
    base = config.BASE_CASE
    with st.grid(2, min_column_width=300, gap="medium"):
        margin = st.slider("Gross margin, % of an order", 5, 40, round(100 * base["margin"]))
        kept = st.slider("Lost orders that stay with the app, %", 0, 100, round(100 * base["kept"]), 5)
        users = st.slider("Reps who use it, %", 0, 100, round(100 * base["users"]), 5)
        hours = st.slider("Hours for one quarterly review with the app", 0.5, 4.0, base["review_hours"], 0.5)
    return worth.work_out(margin / 100, kept / 100, users / 100, hours)


def compare(cases: tuple[Worth, ...]) -> Table:
    def row(name: str, field: str, how: str, form: str = "₹{:,.0f} lakh") -> tuple[str, ...]:
        return name, *(form.format(getattr(case, field)) for case in cases), how

    reviews = config.ACCOUNTS_PER_REP * config.REVIEWS_PER_YEAR
    return Table(
        title="Worth per year",
        headings=("What", "Low case", "Base case", "Your numbers", "How it is calculated"),
        rows=(
            row(
                "Orders that stay",
                "orders_kept_lakh",
                f"A part of the ₹{config.LOST_ORDERS_LAKH} lakh lost last year",
            ),
            row("Margin from these orders", "margin_kept_lakh", "Orders that stay × gross margin"),
            row(
                "Hours saved, for each rep and week",
                "hours_saved_per_week",
                f"{reviews} reviews a year × hours saved × reps who use it ÷ {config.WORKING_WEEKS} weeks",
                "{:.2g}",
            ),
            row(
                "Time saved",
                "time_saved_lakh",
                f"A part of the ₹{cases[0].time_today_lakh:.0f} lakh that this time costs today",
            ),
        ),
        note="Saved time is capacity, not cash. It counts only if reps use it to sell. So we do not add the "
        "two, and the case has to stand on the margin alone.",
    )


def verdict(yours: Worth) -> str:
    lowest, highest = worth.running_cost()
    margin = yours.margin_kept_lakh
    if margin >= highest:
        judged = "The accounts alone pay for running it"
    elif margin >= lowest:
        judged = "The accounts bring about as much as running it costs"
    else:
        judged = "The accounts alone do not pay for running it"
    if yours.share_that_pays <= 1:
        limit = f"it pays for itself from {yours.share_that_pays:.0%} of the lost orders"
    else:
        limit = "the lost orders are not enough to pay for it"
    return (
        f"**{judged}:** ₹{margin:.0f} lakh of margin against ₹{lowest:.0f} to {highest:.0f} lakh a year. "
        f"With this gross margin, {limit}."
    )


def show_worth() -> None:
    st.markdown("Move a number, and the third column follows.")
    yours = ask_for_numbers()
    st.markdown(verdict(yours))
    parts.show_table(compare((worth.work_out(**config.LOW_CASE), worth.work_out(**config.BASE_CASE), yours)))


def show_piece(piece: str | Lines | Link | Quote | Table | Drawn) -> None:
    match piece:
        case str():
            st.markdown(piece)
        case Table():
            parts.show_table(piece)
        case Lines(title, lines):
            parts.show_lines(title, lines)
        case Link():
            show_link(piece)
        case Quote(words):
            parts.show(parts.html('<p class="k-quote k-letter">{}</p>', words))
        case Drawn.WORTH:
            show_worth()
        case Drawn.ROLLOUT:
            show_rollout()
        case Drawn.PRODUCTION:
            show_production()


def show_topic(topic: Topic) -> None:
    with st.expander(f"**{topic.question}** {topic.answer}"):
        for piece in topic.body:
            show_piece(piece)


def show_page() -> None:
    st.title("The case")
    st.markdown("The questions of the case study, and our answers.")
    names = list(case_words.TABS)
    wanted = st.query_params.get("tab")
    for name, tab in zip(names, st.tabs(names, default=wanted if wanted in names else names[0]), strict=True):
        with tab:
            st.markdown(case_words.OPENINGS[name])
            if topics := case_words.TABS[name]:
                with st.container(key=f"topics_{names.index(name)}"):
                    for topic in topics:
                        show_topic(topic)
            else:
                with st.grid(2, min_column_width=360, gap="medium"):
                    for number, one in enumerate(case_words.CRITERIA):
                        with st.container(key=f"paper_asked_{number}"):
                            show_criterion(one)


show_page()
