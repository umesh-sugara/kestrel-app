"""Page: what is mocked today, and how the demo grows to all reps. Fixed text, the same for everybody."""

import streamlit as st

from kestrel.schema import Table
from kestrel.ui import parts

ALL_REPS = 120

MOCKED = Table(
    title="From demo to product",
    headings=("What", "Mocked today", "In the real product"),
    rows=(
        (
            "Data",
            "Made-up records in local files",
            "Salesforce and the file of the quoting tool, read every night. "
            "A live question goes to Salesforce with the rep's own rights",
        ),
        (
            "Sign-in",
            "Pick a demo user",
            "Microsoft Entra ID. The rule who may see which client stays the same",
        ),
        (
            "Nightly scan",
            "An admin starts it with a button",
            "Runs every night, after the file of the quoting tool has arrived",
        ),
        (
            "Alerts",
            "A preview, nothing is sent",
            "Every morning in Outlook or Slack. In WhatsApp only if Kestrel's IT allows it",
        ),
        (
            "Email to a client",
            "A draft, nothing is sent",
            "The rep reads and approves it, then it goes out through Outlook",
        ),
        (
            "AI",
            "Up to three public services, asked in turn, and only about made-up data",
            "Amazon Bedrock inside Kestrel's own AWS account, with the same fallback",
        ),
        ("Storage", "One SQLite file", "Postgres in the same AWS account"),
        ("Quarterly review", "Our sample layout", "Kestrel's own layout"),
    ),
)

STEPS = (
    (
        "1. Check against the past",
        0,
        "Two weeks. We score the last two years of orders and cases. The score must warn at least 60 days "
        "before the two big accounts left. We also count how many healthy clients it would have marked.",
    ),
    (
        "2. Pilot in one region",
        10,
        "90 days, about 80 key clients. The reps get the alerts every morning, and each answer to an alert "
        "tells us if it was right.",
    ),
    (
        "3. The whole region",
        30,
        "The points and limits are set again from what the pilot showed. "
        "The first ten reps train the others.",
    ),
    (
        "4. All four regions",
        ALL_REPS,
        "About 960 key clients. Each night AI reads only the clients that have something new.",
    ),
)

GO_ON = (
    "In the third month 7 of 10 reps open it every week",
    "8 of 10 alerts about a client in danger have an answer within 7 days",
    "At most 1 of 5 alerts is marked as wrong",
    "A quarterly review takes less than 1 hour to prepare. Today it takes half a day",
)
STOP = (
    "In the second month fewer than half of the reps open it every week. "
    "That is when people stopped using the last sales tool",
    "More than 2 of 5 alerts are marked as wrong",
    "Anybody sees a client that is not theirs",
)


def show_steps() -> None:
    tracks = parts.join(
        parts.html(
            "<section><div><strong>{name}</strong><span>{reps} of {all_reps} reps</span></div>"
            '<p class="k-track"><span style="width:{share:.0f}%"></span></p><p>{text}</p></section>',
            name=name,
            reps=reps,
            all_reps=ALL_REPS,
            share=100 * reps / ALL_REPS,
            text=text,
        )
        for name, reps, text in STEPS
    )
    color = st.get_option("theme.primaryColor")
    parts.show(
        parts.html(
            '<div class="k-panel"><div class="k-parts" style="--health:{}">{}</div></div>', color, tracks
        )
    )


def show_limits(title: str, limits: tuple[str, ...]) -> None:
    st.subheader(title)
    lines = parts.join(parts.html("<li>{}</li>", limit) for limit in limits)
    parts.show(parts.html('<div class="k-panel"><ul class="k-lines">{}</ul></div>', lines))


def show_page() -> None:
    st.title("What's next")
    st.markdown("From this demo to every rep at Kestrel, in four steps. After each step Kestrel can stop.")
    show_steps()
    st.subheader("What decides after the pilot")
    st.markdown("These limits are our proposal. Kestrel and we agree on them before the pilot starts.")
    with st.grid(2, min_column_width=360, gap="medium"):
        with st.container():
            show_limits("We go on if", GO_ON)
        with st.container():
            show_limits("We stop if", STOP)
    st.caption(
        "The answers to alerts are recorded in this demo already. "
        "How often a rep opens the app is not counted yet."
    )
    with st.container(key="paper_mocked"):
        parts.show_table(MOCKED)


show_page()
