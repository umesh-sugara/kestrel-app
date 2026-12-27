"""Page: the way from the records to the decision of a person. One client can go through it live."""

from collections.abc import Iterable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

import streamlit as st

from kestrel import access, config, stories
from kestrel.schema import ClientView, Story, Table
from kestrel.ui import cards, graph, parts
from kestrel.ui.cards import KINDS, Card

HERE = Path(__file__).parent
WORKFLOW, PLAN, GRAPH, ONE_STEP = TABS = (
    "Workflow",
    "Plan by phase",
    "Knowledge graph",
    "Inside one AI step",
)
TRIED = "tried"  # the last run of one client, as long as the browser session lasts
WORKS_ON = {  # what the app says while the next step works
    "clean": "AI reads the texts and looks for warning signs",
    "score": "AI looks up records to find the reasons",
    "investigator": "AI writes the summary and an email draft",
    "records": "A second AI model checks every sentence",
}

SCAN_STEPS = (
    "The scan reads the records of each client. Phone numbers and email addresses are taken out "
    "before AI sees a text.",
    "The first AI step, Signal, looks for warning signs in notes, emails and cases. It has to copy the words "
    "it found. Code drops a sign if these words are not in the text.",
    "Code works out the score and the health from orders, support cases and open deals. "
    "A sign can lower the health, never raise it. AI never gives a score.",
    "The Investigator explains why, and the Writer makes the summary and an email draft. A sentence with a "
    "number, a date or a source that is not in the records is dropped.",
    "The Checker, a second model, reads every sentence that is left. What it does not agree with is dropped. "
    "Then code drops every sentence with private details, for example about an illness.",
    "The scan is saved when all clients are done. If AI did less than in an earlier scan of the same day, "
    "the earlier one stays.",
    "By day the pages read the saved scan, without AI. A sales rep sees the clients of their area, a manager "
    "those of their region, the head of sales and an admin all. A link opens nothing more.",
    "A person decides: call, write, or answer the alert. An answered alert is quiet for some days and comes "
    "back at once if the health gets worse. Nothing is sent.",
)
AI_STEPS = (
    "Before each call, code looks for contact details in the text and counts the calls for this client. "
    "If something is wrong, the text is not sent.",
    "For one client the services are asked one after another. A service without a key, or one that is "
    "switched off, is passed over.",
    "An answer must have exactly the form we asked for. If not, the same service may repair it once.",
    "If a service is too slow, fails, or is wrong again, the next one does the whole step from the start. "
    "A service that fails several steps in a row is left out for the rest of the scan.",
    "If no service answers, the client still gets a score from the numbers and from the signs that an "
    "earlier step found. The page then says why there is no summary.",
)
PROBLEMS = Table(
    title="Every problem from the first meeting, and how it gets solved",
    headings=("Problem", "Who does the work", "First version", "Starts when", "Solved when", "Building it"),
    rows=(
        (
            "Key accounts leave, reviews take half a day",
            "Code for the score, AI for the texts",
            "This demo: alert, page of the client, Excel review",
            "Now",
            "The score warns at least 60 days before an account leaves, and a review takes under 1 hour",
            "2 weeks of tests, the build, 90 days of pilot",
        ),
        (
            "Close dates are in the past",
            "A Salesforce rule and a list. No AI",
            "No open deal is saved with a past date, and managers get the old ones every Monday",
            "Together with the pilot",
            "At most 1 of 20 open deals has a past date, for two quarters",
            "1 week",
        ),
        (
            "Calls are not logged",
            "Outlook knows the meeting, AI writes the note, the rep says yes",
            "Two lines in Slack after a meeting become a clean note in Salesforce",
            "After the pilot, if 7 of 10 reps use the app",
            "8 of 10 meetings with key clients have a note within two days",
            "4 to 6 weeks",
        ),
        (
            "The forecast is wrong",
            "Machine learning for the number, AI for the explanation",
            "A range for the quarter, and the deals that changed since last week",
            "After two quarters with clean dates",
            "At most 10% away from the real result, two quarters in a row",
            "6 to 8 weeks",
        ),
        (
            "Proposals are typed by hand",
            "AI for the text, code for the prices",
            "A draft from the approved quote, which a manager approves",
            "Last, when prices can be read from the quoting tool",
            "A proposal takes half the time of today",
            "6 to 8 weeks",
        ),
    ),
    note="The times and goals of the later phases are our estimate. Kestrel and the AI Engineer have to "
    "agree to them.",
)
SAME_BASE = (
    "The nightly reading of Salesforce and the quoting tool. A new source is one more reader.",
    "The cleaning. Phone numbers, email addresses and price lists are taken out before AI sees a text.",
    "The rule who may see which client. It is checked in one place, for every page and every message.",
    "The AI steps with their checks: a sentence without proof is dropped, whoever wrote it.",
    "The messages in Outlook and Slack, and the answers of the reps.",
)
ALREADY_THERE = (
    "Outlook: the alert in the morning, the list of old dates and the forecast on Monday, and every email "
    "to a client.",
    "Slack: the same alert for those who prefer it, and the question after a meeting.",
    "Salesforce: stays the place for clients, deals and notes. Nobody types anything twice.",
    "Excel: the quarterly review is a file that a rep can change, print and send.",
    "The Microsoft account they already have. No new password.",
)


def show_chart(
    name: str, description: str, cards: list[Card], examples: Iterable[Story] = (), play: dict | None = None
) -> None:
    """The drawing with a card for each step. `play` names the example that starts by itself."""
    html, css, js = (
        HERE.joinpath(f"chart.{kind}").read_text(encoding="utf-8") for kind in ("html", "css", "js")
    )
    chart = st.components.v2.component("flow_chart", html=html, css=css, js=js)
    data = {
        "drawing": HERE.joinpath(f"{name}.svg").read_text(encoding="utf-8"),
        "description": description,
        "cards": [asdict(card) | {"kind_name": KINDS[card.kind]} for card in cards],
        "stories": [story.model_dump() for story in examples],
        "play": play,
    }
    chart(key=f"chart_{name}", data=data)


def show_steps(steps: tuple[str, ...]) -> None:
    lines = parts.join(parts.html("<li><span>{}</span></li>", step) for step in steps)
    parts.show(parts.html('<div class="k-panel"><ol class="k-lines k-steps">{}</ol></div>', lines))


def run_one_client(user_id: str, client: ClientView) -> None:
    """Shows each step at the moment it is done, and keeps the run for the flow chart."""
    titles = {card.step: card.title for card in cards.scan_and_pages()}
    started_at, stops = datetime.now(UTC), []
    run, on_the_way = stories.live(user_id, client.account_id)
    who = (
        "AI answers live"
        if run.is_live
        else "no AI service is switched on here, so the answers of AI come from the saved scan"
    )
    with st.status(f"{client.name} goes through the scan: {who}", expanded=True) as status:
        for stop in on_the_way:
            stops.append(stop)
            seconds = (datetime.now(UTC) - started_at).total_seconds()
            line = '<p class="k-stop"><span>{:.1f} s</span><strong>{}</strong> {}</p>'
            parts.show(parts.html(line, seconds, titles[stop.step], stop.said))
            if stop.step in WORKS_ON:
                status.update(label=f"{client.name}: {WORKS_ON[stop.step]}", expanded=True)
        seconds = (datetime.now(UTC) - started_at).total_seconds()
        calls = run.assistant.calls
        tokens = sum(call.tokens_in + call.tokens_out for call in calls)
        asked = f"{len(calls)} calls to AI, {tokens:,} tokens" if run.is_live else who
        done = f"{client.name}: done in {seconds:.1f} seconds, {asked}. Nothing is saved."
        status.update(label=done, state="complete", expanded=False)
    story = Story(
        key="live",
        title=f"Just now: {client.name}",
        about=done,
        criterion="Prototype",
        stops=stops,
    )
    st.session_state[TRIED] = (user_id, client.account_id, started_at.isoformat(), story)


def show_run(user_id: str, clients: list[ClientView]) -> None:
    names = {client.account_id: client for client in clients}
    with st.container(key="run_now"):
        st.markdown(
            "**Run it now.** One client goes through all steps of the night, with the same code. "
            "Then you see the way in the chart. Nothing is saved."
        )
        if not clients:
            st.markdown("You have no clients yet.")
            return
        with st.container(horizontal=True, vertical_alignment="bottom"):
            chosen = st.selectbox(
                "Client to run", names, format_func=lambda account_id: names[account_id].name, width=320
            )
            is_clicked = st.button("Run this client", type="primary")
        if is_clicked:
            run_one_client(user_id, names[chosen])
        elif last := last_run(user_id, clients):
            st.caption(last[1].about)


def last_run(user_id: str, clients: list[ClientView]) -> tuple[str, Story] | None:
    """When it started, and what happened. Only for the user who ran it, while the client is still theirs."""
    who, account_id, started_at, story = st.session_state.get(TRIED, (None,) * 4)
    is_open = who == user_id and account_id in {client.account_id for client in clients}
    return (started_at, story) if is_open else None


def show_workflow(user_id: str, clients: list[ClientView]) -> None:
    show_run(user_id, clients)
    examples, play = stories.examples(), None
    if (wanted := st.query_params.get("example")) in {story.key for story in examples}:
        play = {"key": wanted}
    if last := last_run(user_id, clients):
        started_at, story = last
        examples, play = [story, *examples], {"key": story.key, "run": started_at}
    show_chart(
        "flow",
        "Flow chart of the nightly scan and of the pages by day",
        cards.scan_and_pages(),
        examples,
        play,
    )
    st.subheader("The same in words")
    show_steps(SCAN_STEPS)
    st.caption(
        "Mocked: the records are made up, and an admin starts the scan with a button. "
        "In the real product it runs every night."
    )


def show_plan() -> None:
    st.markdown(
        "The first row works today. All later rows are planned and not built. They use the same base, "
        "so each one is a small step."
    )
    show_chart("plan", "Flow chart of the plan: one row for each problem", cards.plan_by_phase())
    with st.container(key="paper_plan"):
        parts.show_table(PROBLEMS)
    with st.grid(2, min_column_width=360, gap="medium"):
        with st.container():
            parts.show_lines("What every phase uses again", SAME_BASE)
        with st.container():
            parts.show_lines("Why reps will use it: it comes to where they already work", ALREADY_THERE)


def show_one_step() -> None:
    st.markdown("What happens when an AI service is slow, fails or answers in a wrong form.")
    show_chart("ai_step", "Flow chart of one AI step with three services", cards.one_ai_step())
    show_steps(AI_STEPS)
    switched_on = ", ".join(provider.name for provider in config.PROVIDERS if provider.enabled)
    st.caption(
        f"Switched on now: {switched_on or 'none'}. A service is switched on only after it passed the checks "
        "on the Evaluation page three times in a row."
    )


def show_page() -> None:
    st.title("How it works")
    st.markdown("Code finds the numbers. AI reads text, explains and drafts. A person decides.")
    user_id = parts.signed_in_user().user_id
    clients = access.list_clients(user_id)
    wanted = st.query_params.get("tab")
    tabs = st.tabs(TABS, default=wanted if wanted in TABS else WORKFLOW)
    with tabs[TABS.index(WORKFLOW)]:
        show_workflow(user_id, clients)
    with tabs[TABS.index(PLAN)]:
        show_plan()
    with tabs[TABS.index(GRAPH)]:
        graph.show_client_graph(clients)
    with tabs[TABS.index(ONE_STEP)]:
        show_one_step()


show_page()
