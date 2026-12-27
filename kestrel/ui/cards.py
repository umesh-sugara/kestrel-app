"""The words on the cards of the three flow charts. Fixed text for everybody, with no words of a client.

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
    "system": "A system that Kestrel already has",
    "built": "What works today",
    "problem": "A problem of Kestrel",
    "ml": "Machine learning and AI",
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
    return [*_systems(), *_reading(), *_explaining(), *_saving(), *_by_day()]


def _systems() -> list[Card]:
    return [
        Card(
            "outlook",
            "system",
            "Microsoft Outlook",
            "Emails and meetings with clients. The reps work here all day.",
            (
                "A rep logs an email in Salesforce, as today. The app reads only those emails.",
                "No mailbox is opened. That keeps private mail out, and IT has less to approve.",
                "In a later phase Salesforce can log emails and meetings by itself.",
            ),
            ("Reps who log their emails. Many do not, so missing contact is shown as a gap.",),
            demo="Mocked: the emails lie in a local file, as if they were logged in Salesforce.",
        ),
        Card(
            "salesforce",
            "system",
            "Salesforce Sales Cloud",
            "The main source: clients, contacts, open deals, activities and support cases.",
            (
                "Each night the app asks the normal Salesforce API for what is new.",
                "Its user can only read, so the app cannot change anything there.",
                "Areas and owners come along. They decide who may see which client.",
            ),
            ("An integration user from IT, with read access to these objects only",),
            demo="Mocked: local files with the clients, deals, cases and notes of the case study.",
        ),
        Card(
            "quoting",
            "system",
            "In-house quoting tool",
            "It has the quotes and the order history. The fall of the orders is found here.",
            (
                "The tool already writes a CSV file every night. The app reads that file.",
                "The tool itself is not changed, so nobody has to build an API first.",
                "A file with a wrong or missing column stops the scan, and the last good scan stays.",
            ),
            ("The nightly file in a storage folder in Kestrel's AWS account",),
            demo="Mocked: a local CSV file with the orders of four quarters.",
        ),
        Card(
            "slack",
            "system",
            "Slack",
            "Internal chat. There are no talks with clients in it, so the app reads nothing.",
            (
                "What nobody needs is not read. Private chat stays private.",
                "Slack is a way out: the morning alert can arrive here instead of in Outlook.",
            ),
            ("A choice of the sales team: alert in Outlook or in Slack",),
            demo="Mocked: Slack is not connected.",
        ),
        Card(
            "mvp",
            "built",
            "The dotted frame: built now",
            "Everything inside the frame works in this demo. You can run it with one click above the chart.",
            (
                "The scan, all checks, the pages, the alert preview and the Excel files are real code.",
                "Outside the frame are the systems of Kestrel. Local files stand in for them.",
                "Kestrel's other problems use the same base. They stand on the tab “Plan by phase”.",
            ),
            ("For real data: a review by IT, and Kestrel's own AWS account",),
            demo="Mocked: records, sign-in and sending. The Data page says where each record comes from.",
        ),
    ]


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
            "Mocked: an admin starts it with a button, or you run one client above. In the real product it "
            "runs every night by itself.",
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
            "Remove contacts and prices",
            "The first protection. It works before any AI sees a text.",
            (
                "Phone numbers, email addresses and names on services like Skype are taken out of the texts.",
                f"So is a price list: from {config.PRICE_LIST_FROM} item prices in one text, all prices go.",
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
                "A draft with words such as discount, promise or guarantee, or with our internal words, is "
                "dropped "
                "as a whole.",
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
            "entra",
            "system",
            "Microsoft Entra ID",
            "The normal sign-in of all staff. There is no new password.",
            (
                "Entra ID says who the person is. The app looks up the role and the area.",
                "Who leaves Kestrel loses the access at once, together with everything else.",
            ),
            ("The app registered in Entra ID by IT",),
            demo="Mocked: you pick a user from a list.",
        ),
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
                "Each row has the reason and the next step, also for a client that is doing well.",
                "A click on a row opens the follow-ups, the orders and the reasons.",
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
            "alert_out",
            "system",
            "Outlook or Slack",
            "The alert comes to the place where the rep already works.",
            (
                "One message in the morning, and none on a day without news.",
                "A link opens the client in the app, after the normal sign-in.",
            ),
            ("One choice for the whole team: email or Slack", "An address to send from, given by IT"),
            demo="Mocked: neither of them is connected. The page “Alert email” shows the message.",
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
            "Reports in Excel",
            "Ready files for the quarterly meeting, each made with one click.",
            (
                "For the client: the quarterly review and a report about the deliveries.",
                "They have no score, no signs and no internal notes. Code writes the text, not AI.",
                "For us: the same review with the score and the reasons, and a list of all clients.",
            ),
            ("The saved scan", "The records of this client"),
            "qbr.py",
            "Mocked: the layout is our own sample. Kestrel's layout takes its place.",
        ),
        Card(
            "sheets",
            "system",
            "Excel or Google Sheets",
            "The rep opens the file, reads it and sends it to the client.",
            (
                "The files are normal Excel files. Google Sheets opens them too.",
                "Nothing goes to a client before a rep has read it.",
            ),
            ("A rep who reads the file first",),
            demo="Mocked: you download the file here. Nothing is sent.",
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
            "outlook_out",
            "system",
            "Microsoft Outlook",
            "The email goes out from the rep's own mailbox, after the rep has read it.",
            (
                "The draft opens in Outlook. The rep changes it and presses Send.",
                "The app has no right to send anything to a client.",
            ),
            ("The click of the rep that the draft was checked",),
            demo="Mocked: Outlook is not connected. You can copy the draft.",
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


def plan_by_phase() -> list[Card]:
    return [*_now(), *_make_it_real(), *_gate(), *_calls(), *_forecast(), *_offers()]


def _now() -> list[Card]:
    return [
        Card(
            "now_problem",
            "problem",
            "Key accounts leave without warning",
            "Two accounts worth ₹3.2 crore a year were lost. The signs were there for months, in different "
            "systems.",
            (
                "A quarterly review needs the same joined view of a client, and takes half a day.",
                "So one build helps with two problems.",
            ),
            ("This comes first because the data is already there, and the loss is large.",),
        ),
        Card(
            "now_data",
            "system",
            "Salesforce and the quoting tool",
            "Notes, logged emails, support cases and open deals come from Salesforce. Orders come from the "
            "quoting tool.",
            (
                "Each night the app puts them together for each client.",
                "The tab “Workflow” shows every step of it.",
            ),
            ("In this demo local files stand in for both systems.",),
        ),
        Card(
            "now_work",
            "ai",
            "Code gives the score, AI explains it",
            "Code counts orders, cases and late deals. AI reads the texts, finds the reasons and drafts an "
            "email.",
            (
                "Every sentence of AI is checked against the records, or it is dropped.",
                "The same run fills the quarterly review as an Excel file.",
            ),
            ("Works today. Run one client on the tab “Workflow” to see it.",),
        ),
        Card(
            "now_person",
            "person",
            "The rep calls the client",
            "One client, one reason, one next step. The rep decides what to do and answers the alert.",
            (
                "The alert comes to Outlook or Slack, where the rep already is.",
                "“The alert is wrong” is an answer too. After the pilot these answers help to set the "
                "points.",
            ),
            ("In this demo the alert is a preview. Nothing is sent.",),
        ),
    ]


def _make_it_real() -> list[Card]:
    return [
        Card(
            "real_problem",
            "problem",
            "The demo runs on local files",
            "It shows that the idea works. It cannot help a rep before it reads the real systems.",
            (
                "For two weeks, before any rep uses it, the score is tested on two years of past data.",
                "It has to warn at least 60 days before the two lost accounts left.",
            ),
            ("Two years of orders and cases, and the names and dates of the lost accounts",),
        ),
        Card(
            "real_data",
            "system",
            "Salesforce API, and the CSV in S3",
            "The two local files are replaced by the two real sources. Only one module of the code changes.",
            (
                "Salesforce: a user that can only read, asked once a night.",
                "Quoting tool: its nightly CSV file is copied to a storage folder in S3. The job starts "
                "when it has arrived.",
            ),
            ("IT creates the Salesforce user and the storage folder.",),
        ),
        Card(
            "real_work",
            "ai",
            "The same app, in Kestrel's own AWS account",
            "The rules stay the same. What was mocked is replaced.",
            (
                "AI runs on Amazon Bedrock inside the account, so no text goes to a public AI service.",
                "Postgres keeps the scans and the answers to alerts.",
                "Everybody signs in with the Microsoft account they already have, through Entra ID.",
                "The build takes about 4 to 6 weeks. This is our guess.",
            ),
            ("A security test by IT: nobody may see a client that is not theirs.",),
        ),
        Card(
            "real_person",
            "person",
            "10 reps try it for 90 days",
            "One region, about 80 key clients. Every answer to an alert tells us if it was right.",
            (
                "Two of the ten should be reps who dislike new tools.",
                "The manager uses the same list in the weekly meeting.",
            ),
            ("One short training, on their own clients",),
        ),
        Card(
            "dates_problem",
            "problem",
            "4 of 10 open deals have a past close date",
            "Reps rarely change stage and date. Any forecast on this data would be wrong, with AI or "
            "without.",
            ("So the data is cleaned first, and the forecast comes later.",),
            ("Nothing new to buy. It can start in the same weeks as the pilot.",),
        ),
        Card(
            "dates_data",
            "system",
            "Open deals in Salesforce",
            "Close date, stage, amount and owner. All of it is there already.",
            ("A saved Salesforce report finds the open deals with a past date.",),
            ("One hour of a Salesforce admin, our estimate",),
        ),
        Card(
            "dates_work",
            "code",
            "A rule and a list, no AI",
            "A validation rule in Salesforce: an open deal cannot be saved with a close date in the past.",
            (
                "The rule only works when somebody saves the deal. Old deals stay as they are.",
                "So each manager also gets a weekly list of the deals with a past date.",
            ),
            ("A Salesforce admin sets up both. No new software.",),
        ),
        Card(
            "dates_person",
            "person",
            "The rep corrects the date",
            "Only the rep knows when the client will really decide.",
            (
                "The list comes to Outlook every Monday, before the forecast call.",
                "Solved when at most 1 of 20 open deals has a past date, for two quarters.",
            ),
            ("Managers who ask for it every week",),
        ),
    ]


def _gate() -> list[Card]:
    return [
        Card(
            "gate",
            "person",
            "Do the reps use it?",
            "The last sales tool was dead after two months. So nothing more is built before this answer.",
            (
                "Yes: in the third month 7 of 10 reps open it every week, and at most 1 of 5 alerts is "
                "wrong.",
                "No: fewer than half open it in the second month, or somebody sees a client that is not "
                "theirs.",
            ),
            ("Limits that Priya agrees to before the pilot starts",),
        ),
        Card(
            "stop",
            "person",
            "Change it, or stop",
            "A stop after 90 days with 10 reps is cheap. A tool for 120 reps that nobody opens is not.",
            (
                "We ask the ten reps why, and change one thing.",
                "If that does not help, Kestrel keeps the rule for close dates and the Excel review, and "
                "stops the rest.",
            ),
            ("An honest look at the numbers, together with Priya",),
        ),
    ]


def _calls() -> list[Card]:
    return [
        Card(
            "calls_problem",
            "problem",
            "Calls are not logged",
            "Reps do not like typing after a meeting, so half of the history is only in people's heads.",
            (
                "The health score is weaker without notes: “not enough data”.",
                "When somebody leaves, their history leaves too.",
            ),
            ("Reps who already get something back from the app. That is why this comes second.",),
        ),
        Card(
            "calls_data",
            "system",
            "Outlook calendar and emails",
            "Outlook already knows when a rep met a client. Nobody has to type that again.",
            (
                "Salesforce can log emails and meetings by itself. The feature is called Einstein Activity "
                "Capture.",
                "Its standard version is for up to 100 users, and Kestrel has 120 reps. We have to ask what "
                "is licensed.",
            ),
            ("A yes from IT to connect the mailboxes of the reps",),
        ),
        Card(
            "calls_work",
            "ai",
            "AI makes a clean note from two lines",
            "After a meeting a message in Slack asks: what did you agree, and what is next? Two lines, or a "
            "voice message.",
            (
                "Code takes out phone numbers and price lists first. Then AI writes the note in the form of "
                "Salesforce.",
                "AI adds nothing that the rep did not say. The same checks as today.",
            ),
            ("A small Slack app, and the AI steps of today",),
        ),
        Card(
            "calls_person",
            "person",
            "The rep says yes",
            "The rep reads the note in Slack and clicks once. Only then it is saved in Salesforce.",
            (
                "This is the first time the app writes to Salesforce, so it gets its own right for notes "
                "only.",
                "Solved when 8 of 10 meetings with key clients have a note within two days.",
            ),
            ("A second review by IT, because of the right to write",),
        ),
    ]


def _forecast() -> list[Card]:
    return [
        Card(
            "forecast_problem",
            "problem",
            "The numbers in Salesforce are fiction",
            "Priya says it, and wants the real number. It is a real problem, but it cannot be the first one.",
            ("A model that learns from wrong dates gives wrong numbers, and says them with confidence.",),
            ("Two quarters with clean close dates, from phase 1",),
        ),
        Card(
            "forecast_data",
            "system",
            "History of deals and orders",
            "Salesforce keeps every change of stage, amount and close date. The quoting tool has the orders.",
            (
                "For each closed deal we know: size, age, how often the date was moved, and if it was won.",
                "The health of the client is one more sign, and it is there already.",
            ),
            ("A few hundred closed deals, won and lost. With fewer, a simple average is the better answer.",),
        ),
        Card(
            "forecast_work",
            "ml",
            "A model gives a range, AI explains it",
            "Machine learning works out how likely each open deal is, and when it will close. Not a "
            "language model.",
            (
                "The sum is a range, for example ₹4 to 5 crore, not one number that looks exact.",
                "AI only writes down what changed since last week, and why.",
                "It goes live only if it beats the forecast of the managers on past quarters.",
            ),
            ("SageMaker or plain Python in the same AWS account, as the AI Engineer decides",),
        ),
        Card(
            "forecast_person",
            "person",
            "The manager sets the number",
            "The model proposes, the manager decides, and both numbers are kept.",
            (
                "It comes to Outlook on Monday morning, before the forecast call.",
                "Solved when it is at most 10% away from the real result, two quarters in a row.",
            ),
            ("A forecast call that starts with the list of deals that changed",),
        ),
    ]


def _offers() -> list[Card]:
    return [
        Card(
            "offers_problem",
            "problem",
            "Reps type proposals by hand",
            "AI that writes proposals would save time. It also touches prices, so it comes last.",
            (
                "A price list has already ended up in a public chatbot.",
                "A wrong price in a proposal costs more than an hour of typing.",
            ),
            ("Trust in the app, from the phases before",),
        ),
        Card(
            "offers_data",
            "system",
            "Quoting tool and Salesforce",
            "The approved quote has the prices. Salesforce knows what the client needs.",
            ("The quoting tool stays the only place where a price is made.",),
            ("A way to read one quote from the quoting tool. Today it only writes a file at night.",),
        ),
        Card(
            "offers_work",
            "ai",
            "AI writes text, code adds the prices",
            "AI gets the need of the client and leaves a gap where a price belongs. Code fills it from the "
            "quote.",
            (
                "So AI never sees a price list, and it cannot offer a discount.",
                "Text blocks come from proposals that Kestrel has approved.",
            ),
            ("A template, and about 20 good proposals of the past",),
        ),
        Card(
            "offers_person",
            "person",
            "A manager approves, the rep sends",
            "Nobody sends what nobody has read.",
            (
                "The rep corrects the draft, and a manager approves it.",
                "It goes out from the Outlook of the rep, and a copy is logged in Salesforce.",
                "Solved when a proposal takes half the time of today, measured before and after.",
            ),
            ("The rules of Kestrel: who may approve which amount",),
        ),
    ]
