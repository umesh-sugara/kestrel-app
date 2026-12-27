"""The words on the cards of the two flow charts. Fixed text for everybody, with no words of a client.

The cards stand in the order of the story. `step` is the name of the shape in the SVG file.
"""

from dataclasses import dataclass

from kestrel import config
from kestrel.schema import ActionKind, Band

KINDS = {
    "code": "Plain code, no AI",
    "ai": "AI works here",
    "both": "Code and AI together",
    "guard": "Protects data",
    "saved": "Kept in the database",
    "person": "A person decides",
}


@dataclass(frozen=True)
class Card:
    step: str
    kind: str
    title: str
    what: str
    happens: tuple[str, ...]
    needs: tuple[str, ...]
    module: str = ""
    demo: str = ""


def scan_and_pages() -> list[Card]:
    return [*_reading(), *_explaining(), *_saving(), *_by_day()]


def _reading() -> list[Card]:
    floors, names = config.BAND_FLOORS, config.BAND_NAMES
    levels = ", ".join(
        f"{names[band]} from {floors[band]}" for band in (Band.VERY_GOOD, Band.GOOD, Band.ATTENTION)
    )
    return [
        Card(
            "start",
            "both",
            "Every night: the scan",
            "One run over all clients. It prepares everything that the pages show the next day.",
            (
                f"Up to {config.SCAN_CLIENTS_AT_ONCE} clients are worked on at the same time.",
                "If something goes wrong with one client, the others go on.",
                "AI works only in this run. Opening a page never starts AI.",
            ),
            (
                "The records of all clients",
                "An AI service that is ready. Without one, every client still gets a score from the numbers.",
            ),
            "scan.py",
            "Mocked: an admin starts it with a button. In the real product it runs every night by itself.",
        ),
        Card(
            "read",
            "code",
            "Read the records",
            "Everything Kestrel knows about a client is put in one place.",
            (
                "It reads orders by quarter, deliveries, support cases, open deals, and notes of calls and "
                "emails.",
                "Every record keeps its own ID. So each later sentence can name the record it comes from.",
            ),
            ("Salesforce for clients, cases, deals and notes", "The file of the quoting tool for the orders"),
            "store.py",
            "Mocked: the records are made up and lie in local files. For the real systems only this part of "
            "the code changes.",
        ),
        Card(
            "clean",
            "guard",
            "Remove phone and email",
            "The first protection. It works before any AI sees a text.",
            (
                "Phone numbers, email addresses and names on services like Skype are taken out of the texts.",
                "Names of people and companies stay, because the explanation needs them.",
            ),
            ("Fixed rules in code. No AI is asked what is private.",),
            "privacy.py",
        ),
        Card(
            "signal",
            "ai",
            "AI step 1: Signal",
            "AI reads what people wrote and looks for signs of trouble, or of new business.",
            (
                "It reads the notes of calls, the emails and the support cases.",
                f"It can only pick from {len(config.SIGNAL_NAMES)} kinds of signs, for example “looks at a "
                "second supplier”.",
                "It has to copy the exact words it found.",
                "A text that tries to give orders to AI is only marked. It changes no health.",
            ),
            (
                "The texts without phone numbers and email addresses",
                "An AI service. If none answers, only the numbers give the score.",
            ),
            "agents.py",
        ),
        Card(
            "quote",
            "code",
            "Is the quote real?",
            "AI can make things up. So code checks the proof of every sign.",
            (
                "Code looks for the copied words in the text that AI named.",
                "The words are there: the sign counts. They are not there: it is dropped.",
            ),
            (
                f"The copied words, at least {config.SHORTEST_QUOTE} characters",
                "The text of the record itself",
            ),
            "agents.py",
        ),
        Card(
            "drop_sign",
            "code",
            "The sign is dropped",
            "Here a sign without a proof ends.",
            (
                "Only this one sign goes. The other signs of the client count as before.",
                "The page of the client says how many findings of AI were refused.",
            ),
            ("The check of the quote",),
        ),
        Card(
            "score",
            "code",
            "Score and health",
            "Code works out a score from 0 to 100, the health and the next step. AI gives no number here.",
            (
                f"Orders give up to {config.ORDERS_POINTS} points, support cases {config.SUPPORT_POINTS} and "
                f"open deals {config.DEALS_POINTS}.",
                f"{levels}. Below that it is {names[Band.DANGER]}.",
                "The sign of a second supplier lowers the health by one level, at least to "
                f"{names[Band.ATTENTION]}. No sign raises it.",
                f"A good health becomes “{names[Band.NOT_ENOUGH_DATA]}” without earlier orders, or after "
                f"{config.QUIET_DAYS} days with no call, email or new case and no open deal.",
            ),
            (
                "Orders, support cases and deals",
                "The signs with a real quote",
                "Points and limits that we propose",
            ),
            "health.py",
        ),
    ]


def _explaining() -> list[Card]:
    sections = ", ".join(name.lower() for name in config.SECTION_NAMES.values())
    return [
        Card(
            "investigator",
            "ai",
            "AI step 2: Investigator",
            "AI looks for the reason: why is this client doing well or badly?",
            (
                "It decides itself what to look up: orders, deliveries, cases, deals or signs.",
                f"It can only read, only this one client, and at most {config.AI_TOOL_CALLS} times.",
                "Each reason must name its records.",
            ),
            (
                "Score and health, which code has already set",
                "The records of this client, without full notes",
            ),
            "agents.py",
        ),
        Card(
            "writer",
            "ai",
            "AI step 3: Writer",
            "AI puts it into words that a sales rep can read in a minute.",
            (
                f"It writes a short summary: {sections}.",
                "It writes a draft of an email to the client.",
                "A draft with a promise, a discount or our internal words is dropped as a whole.",
            ),
            ("The reasons from the Investigator", "Score, health and the records of this client"),
            "agents.py",
        ),
        Card(
            "records",
            "code",
            "Is it in the records?",
            "Code checks every sentence that AI wrote about the client.",
            (
                "Every sentence must name records, and these records must exist.",
                "Every number and every date in it must be in the records.",
                "A sentence that speaks of another health than the real one is dropped too.",
            ),
            ("The sentences of the Investigator and the Writer", "The records and the health"),
            "agents.py",
        ),
        Card(
            "drop_sentence",
            "code",
            "The sentence is dropped",
            "Here a sentence without a proof ends.",
            (
                "Only this sentence goes. The rest of the summary stays.",
                "Two checks can send a sentence here: the check of the records, and the Checker.",
            ),
            ("The check of the records", "The answer of the Checker"),
        ),
        Card(
            "checker",
            "ai",
            "AI step 4: Checker",
            "A second AI model reads the work of the first one.",
            (
                "It sees each sentence next to its records and says yes or no.",
                "It reads the email draft too.",
                "It cannot change a sentence or add one.",
            ),
            ("Another model than the one that wrote the text", "The sentences that passed the check by code"),
            "agents.py",
        ),
        Card(
            "agrees",
            "code",
            "Does the Checker agree?",
            "The answer of the Checker decides about each sentence.",
            ("A clear yes: the sentence stays.", "A no, or no answer about it: the sentence is dropped."),
            ("One answer of the Checker for each sentence",),
            "agents.py",
        ),
        Card(
            "private",
            "guard",
            "Drop private details",
            "The last protection before anything is saved.",
            (
                "Code looks for words about health and family, for example an illness.",
                "A sentence or a draft with such words is dropped.",
                "No list knows every word. So a person still reads each draft.",
            ),
            ("A fixed list of words", "The sentences that are left"),
            "privacy.py",
        ),
    ]


def _saving() -> list[Card]:
    return [
        Card(
            "did_less",
            "code",
            "Did AI do less today?",
            "A weak scan must not replace a better one.",
            (
                "Code counts the AI steps that were finished, over all clients.",
                "It compares them with the scan that is already saved for the same day.",
            ),
            ("The saved scan of the same day, if there is one",),
            "scan.py",
        ),
        Card(
            "keep",
            "code",
            "Today's better scan stays",
            "This is what happens when the AI services fail in a second run.",
            ("Nothing is replaced.", "The pages go on showing the better scan of the day."),
            ("An earlier scan of the same day with more finished AI steps",),
            "scan.py",
        ),
        Card(
            "save",
            "saved",
            "Save the scan",
            "The result of the night goes into the database.",
            (
                "Score, health, signs, summary and email draft of all clients are saved together.",
                "There is one scan per day. The pages show the newest one that can be read.",
            ),
            ("All clients are done", "The check that AI did not do less"),
            "store.py",
            "Mocked: the database is one local file. In the real product: Postgres in Kestrel's AWS account.",
        ),
    ]


def _by_day() -> list[Card]:
    days = config.QUIET_DAYS_AFTER
    return [
        Card(
            "sign_in",
            "code",
            "By day: sign in",
            "A person opens the app. From here on no AI is needed.",
            (
                "The pages only read the saved scan. So they open fast, also when every AI service is down.",
                "The role and the area of the person are looked up again each time.",
            ),
            ("The saved scan", "The list of users with role and area"),
            "access.py",
            "Mocked: you pick a user from a list. In the real product you sign in with Microsoft Entra ID.",
        ),
        Card(
            "may_see",
            "code",
            "May this person see it?",
            "One rule decides who sees which client. It is asked before any record is opened.",
            (
                "A sales rep sees the clients of their area, a regional manager those of their region.",
                "The head of sales and an admin see all clients.",
                "The same rule holds for the list, the page of a client, the Excel files and the answers.",
            ),
            ("Role and area of the person", "The area and region of the client"),
            "access.py",
        ),
        Card(
            "refused",
            "guard",
            "Refused, also by link",
            "This is what a person sees who tries to open a client of somebody else.",
            (
                "A link copied from a colleague opens nothing more.",
                "For a client that does not exist the words are the same. So nobody can find out by trying.",
            ),
            ("The rule who may see which client",),
            "access.py",
        ),
        Card(
            "clients",
            "code",
            "List of clients",
            "The first page. It answers: whom do I call first today?",
            (
                "The worst health stands on top, then who lost the most orders, then the nearest renewal.",
                "Each card gives the reason and the next step.",
            ),
            ("The saved scan", "The clients that this person may see"),
        ),
        Card(
            "alert",
            "code",
            "Alert email",
            "One email per person about the clients that need action, not one email per client.",
            (
                "A sales rep hears about Danger and Needs attention. All others only about Danger.",
                "It has the reason and the next step, but never words from a note.",
            ),
            ("The saved scan", "Earlier answers: an answered alert is left out for some days"),
            "alerts.py",
            "Mocked: the app only shows a preview. Nothing is sent.",
        ),
        Card(
            "client",
            "code",
            "One client",
            "The page to read before a call: how it stands, why, and what to do next.",
            (
                "It shows the score in its three parts, the signs with their quotes, and the summary.",
                "Under each point of the summary stand the records it comes from.",
            ),
            ("The saved scan", "The records of this client"),
        ),
        Card(
            "review",
            "code",
            "Quarterly review in Excel",
            "Two ready files for the quarterly meeting, each made with one click.",
            (
                "The file for the client has orders, deliveries, cases and next steps.",
                "It has no score, no signs and no internal notes. Code writes its text, not AI.",
                "The file for us has the score and the reasons as well.",
            ),
            ("The saved scan", "The records of this client"),
            "qbr.py",
            "Mocked: the layout is our own sample. Kestrel's layout takes its place.",
        ),
        Card(
            "decide",
            "person",
            "What now?",
            "Here the work of the machine ends. A person decides.",
            (
                "The app proposes a next step, for example to call and ask why orders fell.",
                "The sales rep calls, writes, or answers the alert. The app does none of this by itself.",
            ),
            ("A sales rep who knows the client",),
        ),
        Card(
            "draft",
            "person",
            "Email draft",
            "A first version of an email to the client.",
            (
                "AI wrote it at night. Code has checked its numbers, dates and words, and the Checker has "
                "read it.",
                "The rep reads it and confirms with a click that it was checked.",
            ),
            ("A finished run of all four AI steps", "A person who reads it"),
            demo="Mocked: nothing is sent. In the real product the rep approves it, and Outlook sends it.",
        ),
        Card(
            "answer",
            "person",
            "Answer the alert",
            "One click tells what became of an alert: done, later, or the alert is wrong.",
            (
                "The answer is saved with the name, the day and the health of the client.",
                "It can never be changed or deleted.",
                "“The alert is wrong” also tells us how good the alerts are.",
            ),
            ("A client in Danger or Needs attention", "The rule who may see which client"),
            "access.py",
        ),
        Card(
            "quiet",
            "saved",
            "Quiet for some days",
            "An answered alert does not come back every morning.",
            (
                f"Done: {days[ActionKind.DONE]} days quiet. Wrong: {days[ActionKind.WRONG]} days. "
                f"Later: {days[ActionKind.LATER]} days, and only for the person who clicked.",
                "If the health gets worse in that time, the alert is back at once.",
                "The client stays on the list all the time.",
            ),
            ("The saved answer", "The health in each new scan"),
            "alerts.py",
        ),
    ]


def one_ai_step() -> list[Card]:
    services = [provider.name for provider in config.PROVIDERS]
    return [
        Card(
            "ai_step",
            "both",
            "One AI step",
            "Signal, Investigator, Writer and Checker all go this way.",
            (
                "One part of the code talks to the AI services. No other part can.",
                "So the checks in this chart hold for every call.",
            ),
            ("What this step may know about one client", "The form that the answer must have"),
            "ai.py",
        ),
        Card(
            "contact",
            "guard",
            "Contact details left?",
            "A second look at the text, right before it leaves the app.",
            (
                "Code looks for phone numbers and email addresses that were not taken out.",
                "If it finds one, the text is not sent to any service.",
            ),
            ("The same rules that cleaned the text before",),
            "ai.py",
        ),
        Card(
            "calls_left",
            "code",
            "Calls left?",
            "A limit, so that one client cannot use up money or time.",
            (
                f"At most {config.AI_CALLS_PER_CLIENT} calls for one client in one scan. "
                "A normal client needs far fewer.",
                "Repairs and failed calls count too.",
            ),
            ("A counter for each client",),
            "ai.py",
        ),
        Card(
            "ends",
            "guard",
            "The step ends",
            "No usable answer. The app does not guess.",
            (
                "The reason is saved: no service was ready, none gave a usable answer, the limit was "
                "reached, or a text was held back.",
                "The page of the client says this reason. The AI steps after this one are left out.",
            ),
            ("One of the checks said stop, or all services failed",),
            "ai.py",
        ),
        Card(
            "score_stays",
            "saved",
            "The score is saved anyway",
            "Without AI the app still does its most important work.",
            (
                "Every client gets a score, a health and a next step, because code works them out.",
                "Signs that an earlier step has found still count.",
                "The summary and the email draft are missing. If AI step 1 failed, the signs are too.",
            ),
            ("Orders, support cases and deals. No AI is needed.",),
            "scan.py",
        ),
        Card(
            "services",
            "both",
            "One service after another",
            f"For one client the services are asked in a fixed order: {', '.join(services)}.",
            (
                "The next one is asked only if the one before gave no usable answer.",
                "A service without a key, or one that is switched off, is passed over.",
                f"After {config.AI_FAILED_STEPS} failed steps in a row a service is left out for the rest of "
                "the scan.",
            ),
            ("The order and the models, which stand in config.py",),
            "ai.py",
            "Mocked: these are public services, and they get only made-up data. In the real product: Amazon "
            "Bedrock in Kestrel's own AWS account.",
        ),
        Card(
            "ask",
            "ai",
            "Ask the model",
            "The call itself.",
            (
                "Every service gets the same task in the same words.",
                f"The app waits at most {config.AI_TIMEOUT_SECONDS} seconds for an answer.",
                "The Checker always uses another model than the other three steps.",
            ),
            ("A key for this service", "A text without contact details"),
            "ai.py",
        ),
        Card(
            "answered",
            "code",
            "Did it answer?",
            "A service can be slow, busy or down.",
            (
                "It answered: the form of the answer is checked.",
                "It did not: the next service does the whole step again from the start. No step is ever half "
                "from one service and half from another.",
            ),
            ("The time limit", "The next service in the order"),
            "ai.py",
        ),
        Card(
            "form",
            "code",
            "Is the form right?",
            "An answer must have exactly the fields we asked for.",
            (
                "A missing field, an extra field or free text is not accepted.",
                "No answer has a field for a score or a health. So AI cannot give one.",
            ),
            ("The fixed form of each AI step, in schema.py",),
            "ai.py",
        ),
        Card(
            "repair",
            "ai",
            "Ask to repair it",
            "One second chance for the same service.",
            (
                "The app says what was wrong and asks again.",
                "If the answer is wrong again, the next service takes over.",
            ),
            ("Calls that are left for this client",),
            "ai.py",
        ),
        Card(
            "proof",
            "guard",
            "Check quote, numbers, sources",
            "The right form does not make an answer true. So code checks what it says.",
            (
                "A quote must be in the text. A number or a date must be in the records.",
                "What has no proof is dropped, whichever service wrote it.",
            ),
            ("The records of this client",),
            "agents.py",
        ),
        Card(
            "used",
            "code",
            "Used",
            "Only what has passed all checks goes on.",
            ("The next AI step works with it.", "After the last step it becomes part of the saved scan."),
            ("Every check before it",),
        ),
        Card(
            "recorded",
            "saved",
            "Every call is recorded",
            "The admin can see what AI did and what it used.",
            (
                "Saved are step, service, model, time, tokens and result.",
                "The text itself is never recorded.",
                "The Admin page shows these numbers for the last scan.",
            ),
            ("Every call, also a failed one",),
            "ai.py",
        ),
    ]
