"""Page for admins: how the last scan went, which AI service answered, and the button that starts a scan."""

from datetime import date

import streamlit as st

from kestrel import access, config, scan
from kestrel.schema import ProviderUse, ScanReport, Table
from kestrel.ui import parts

EXPLAIN = {
    True: "It does the same as the nightly job: it reads the source files, scores every client and saves the "
    "result. Everybody sees the new result at once.",
    False: "AI has read the notes for the saved scan, and now no AI service is ready. So this is only a "
    "test: it checks the files, scores every client and saves nothing.",
}


def problems(report: ScanReport) -> list[str]:
    failed = [
        f"A part of the scan failed for the client with the ID “{error.account_id}” ({error.kind})."
        for error in report.errors
    ]
    stopped = [
        f"{count} AI step{'' if count == 1 else 's'} did not finish, because {config.WHY_NOT[state]}."
        for state, count in report.stopped.items()
    ]
    return failed + stopped


def show_state(report: ScanReport | None, unreadable: list[date]) -> None:
    found = [
        f"The scan of {parts.long_day(day)} cannot be read, so people see older results."
        + (" Run the scan again." if day == config.DATA_AS_OF else "")  # a scan is saved for this day only
        for day in unreadable
    ]
    if report:
        found += problems(report)
        st.title("The last scan needs a look" if found else "The last scan went well")
    else:
        st.title("No scan can be read" if unreadable else "There is no scan yet")
    for problem in found:
        st.warning(problem)


def show_report(report: ScanReport) -> None:
    finished = report.finished_at.astimezone(config.OFFICE_TIME)
    rows = (
        ("Finished", f"{parts.long_day(finished)} at {finished:%H:%M}, India time"),
        ("Records as of", report.as_of),
        ("Clients with a score", report.clients),
        ("Clients whose notes AI did not read", report.unread),
        ("Summaries written by AI", report.briefs),
        ("Findings of AI that our checks refused", report.dropped),
    )
    parts.show_table(Table(title="The last scan", headings=(), rows=rows))


def unanswered(use: ProviderUse | None) -> str:
    failed = use.failed if use else {}
    return ", ".join(f"{count} {config.CALL_FAILURES[kind]}" for kind, count in failed.items()) or "None"


def show_providers(user_id: str, report: ScanReport | None) -> None:
    states, used = scan.provider_states(user_id), report.providers if report else {}
    rows = []
    for provider in config.PROVIDERS:
        use = used.get(provider.name)
        tokens = use.tokens_in + use.tokens_out if use else 0
        rows.append(
            (
                provider.name,
                provider.model,
                config.PROVIDER_STATES[states[provider.name]],
                use.calls if use else 0,
                unanswered(use),
                tokens,
                round(use.seconds) if use else 0,
            )
        )
    parts.show_table(
        Table(
            title="AI services",
            headings=(
                "Service",
                "Model",
                "State now",
                "Calls",
                "Calls without an answer",
                "Tokens",
                "Seconds",
            ),
            rows=rows,
            note="They are asked in this order. If one gives no usable answer, the next one does the step "
            "again. The numbers are from the last scan.",
        )
    )


def run_scan(user_id: str) -> None:
    """Drawn before the report above it is read, so that the report is already the new one after a click."""
    saves = scan.will_save(user_id)
    st.subheader("Run a scan")
    st.markdown(EXPLAIN[saves])
    clicked = st.button("Run the scan now" if saves else "Start a test run", type="primary")
    st.caption("Mocked: this button stands in for the nightly job.")
    if not clicked:
        return
    try:
        with st.spinner("Every client is scored again. With AI this can take minutes.", show_time=True):
            report = scan.start(user_id)
    except scan.NotStarted as error:
        st.error(f"The scan did not start. {error}. The last good scan stays.")
        return
    clients = f"{report.clients} client{'' if report.clients == 1 else 's'}"
    if report.saved:
        st.success(f"The new scan of {clients} is saved.")
        return
    if saves:
        st.warning(
            f"The new scan of {clients} was not saved, because AI finished fewer steps than in the saved "
            "scan of the same day. People keep the better one. Run it again when the AI services work."
        )
    else:
        st.success(f"The test run scored {clients}. Nothing was saved.")
    for problem in problems(report):
        st.warning(f"In this run: {problem}")


def show_page() -> None:
    user_id = parts.signed_in_user().user_id
    top = st.container()
    with st.grid(2, min_column_width=360, gap="medium"):
        left, right = st.container(key="paper_report"), st.container()
    with right:
        run_scan(user_id)
    report = access.last_report(user_id)
    with top:
        show_state(report, access.unreadable_scans(user_id))
    with left:
        if report:
            show_report(report)
        else:
            st.markdown("The numbers of a scan stand here after the first one.")
    with st.container(key="paper_providers"):
        show_providers(user_id, report)


show_page()
