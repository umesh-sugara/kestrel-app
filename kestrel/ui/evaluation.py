"""Page: how we know that the result is right, and what nobody has measured yet."""

import streamlit as st

from kestrel import scan
from kestrel.schema import Band, Check, CheckGroup, Evaluation, Table
from kestrel.ui import parts

GROUPS = {
    CheckGroup.FINDS: "Does AI find what matters?",
    CheckGroup.RULES: "Does it keep the rules?",
    CheckGroup.COMPLETE: "Is anything missing?",
}
OPEN = "Not measured yet. It needs"


def moments(found: Evaluation) -> Table:
    return Table(
        title="When we check",
        headings=("When", "What has to pass"),
        rows=(
            (
                "At every change of the code",
                "All automatic tests, without a real model. They try false quotes, made-up numbers "
                "and services that fail",
            ),
            (
                "Before a model or its instructions change",
                f"The {len(found.checks)} checks above, with the real model, three times in a row",
            ),
            (
                "Before the pilot",
                "Ten test cases that we agree on with Kestrel, and the score on two years of history",
            ),
            ("In the pilot", "The limits on the page “The case”"),
        ),
    )


def show_checks(checks: list[Check]) -> None:
    """A plate in color and always the word, like the health of a client."""
    lines = parts.join(
        parts.html(
            '<li><span class="k-chip" style="{style}">{result}</span><span>{name}</span></li>',
            style=parts.band_style(Band.VERY_GOOD if check.passed else Band.DANGER),
            result="Pass" if check.passed else "Fail",
            name=check.name,
        )
        for check in checks
    )
    parts.show(parts.html('<div class="k-panel"><ul class="k-lines k-checks">{}</ul></div>', lines))


def matrix(found: Evaluation, passed: str) -> Table:
    return Table(
        title="What can go wrong, and how we measure it",
        headings=("What can go wrong", "How we measure it", "Goal", "Today"),
        rows=(
            (
                "AI overlooks something or makes it up",
                "The checks above, on texts whose meaning we know",
                "All pass, three times in a row",
                f"{passed} in this scan",
            ),
            (
                "AI writes something that nobody can prove",
                "Code compares every number, date and source with the records. Then a second model reads it",
                "Nothing without proof on a page",
                f"{parts.counted(found.refused, 'finding')} refused, {found.sentences} sentences shown",
            ),
            (
                "A score is wrong",
                "Automatic tests with the right result for every client",
                "The same records always give the same score",
                "Tested at every change of the code",
            ),
            (
                "Somebody sees a client that is not theirs",
                "Automatic tests: each role tries pages, links, the Excel file and answers to alerts",
                "Never",
                "Tested at every change of the code",
            ),
            (
                "It is too slow or too expensive",
                "Time and tokens of each scan",
                "Ready before the reps start work",
                f"{found.seconds:.0f} seconds and {found.tokens:,} tokens for {found.clients} clients",
            ),
            (
                "The warning comes too late, or for a healthy client",
                "The score of the last two years, against the accounts that left",
                "At least 60 days before an account leaves",
                f"{OPEN} Kestrel's history",
            ),
            (
                "AI misses signs in real notes",
                "Kestrel marks a few hundred real notes, and we compare",
                "Agreed with Kestrel before the pilot",
                f"{OPEN} real notes",
            ),
            (
                "Alerts are wrong, or nobody uses them",
                "The answers to alerts, and who opens the app",
                "The limits on “The case”",
                f"{OPEN} the pilot",
            ),
        ),
    )


def show_page() -> None:
    found = scan.last_evaluation(parts.signed_in_user().user_id)
    if not found:
        st.title("Evaluation")
        st.info("There is no scan yet, so there is nothing to check.")
        return
    passed = f"{sum(check.passed for check in found.checks)} of {len(found.checks)}"
    st.title(f"{passed} checks pass")
    st.markdown(
        "We know what stands in the demo data. So code can check whether AI read it right. "
        f"The data of the case was taken on {parts.long_day(found.as_of)}, so this demo treats that day as "
        f"today. The saved scan has {found.clients} clients and {found.texts} texts."
    )
    if not found.sentences:
        st.warning(
            "AI wrote nothing in this scan, so most checks had nothing to look at. "
            "The scores come from code and do not need AI."
        )
    for group, title in GROUPS.items():
        st.subheader(title)
        show_checks([check for check in found.checks if check.group is group])
    st.caption(
        "A few clients and texts show that AI reads this case right. They are too few for a percentage, "
        "and we wrote the data and the checks ourselves. The real test is Kestrel's own notes."
    )
    with st.container(key="paper_measures"):
        parts.show_table(matrix(found, passed))
        parts.show_table(moments(found))


show_page()
