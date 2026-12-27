"""Page: the way from the records to the decision of a person, as two flow charts and in words."""

from dataclasses import asdict
from pathlib import Path

import streamlit as st

from kestrel import config
from kestrel.ui import cards, parts
from kestrel.ui.cards import KINDS, Card

HERE = Path(__file__).parent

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


def show_chart(name: str, description: str, cards: list[Card], steps: tuple[str, ...]) -> None:
    """The drawing with a card for each step, and the way in words below it."""
    html, css, js = (
        HERE.joinpath(f"chart.{kind}").read_text(encoding="utf-8") for kind in ("html", "css", "js")
    )
    chart = st.components.v2.component("flow_chart", html=html, css=css, js=js)
    data = {
        "drawing": HERE.joinpath(f"{name}.svg").read_text(encoding="utf-8"),
        "description": description,
        "cards": [asdict(card) | {"kind_name": KINDS[card.kind]} for card in cards],
    }
    chart(key=f"chart_{name}", data=data)
    lines = parts.join(parts.html("<li><span>{}</span></li>", step) for step in steps)
    parts.show(parts.html('<div class="k-panel"><ol class="k-lines k-steps">{}</ol></div>', lines))


def show_page() -> None:
    st.title("How it works")
    st.markdown("Code finds the numbers. AI reads text, explains and drafts. A person decides.")
    st.subheader("From the records to the decision")
    show_chart(
        "flow", "Flow chart of the nightly scan and of the pages by day", cards.scan_and_pages(), SCAN_STEPS
    )
    st.caption(
        "Mocked: the records are made up, and an admin starts the scan with a button. "
        "In the real product it runs every night."
    )
    st.subheader("Inside one AI step: what happens when a service fails")
    show_chart("ai_step", "Flow chart of one AI step with three services", cards.one_ai_step(), AI_STEPS)
    switched_on = ", ".join(provider.name for provider in config.PROVIDERS if provider.enabled)
    st.caption(
        f"Switched on now: {switched_on or 'none'}. A service is switched on only after it passed the checks "
        "on the Evaluation page three times in a row."
    )


show_page()
