"""The four AI steps for one client. AI proposes, and the checks here keep only what the records support."""

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from contextlib import suppress
from datetime import date
from itertools import pairwise

from kestrel import config, privacy
from kestrel.ai import Assistant
from kestrel.schema import (
    Account,
    AccountData,
    Band,
    Brief,
    BriefPoint,
    CheckerAnswer,
    HealthScore,
    InvestigatorAnswer,
    Record,
    Signal,
    SignalAnswer,
    SignalKind,
    Statement,
    Step,
    StepState,
)

SHORTEST_QUOTE = 8  # characters; a shorter one would be found in almost any text
NOT_SHOWN = "[words not shown]"  # they belong to an order to AI, or may belong to one
LAKH = 100_000

SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n\s*\n")
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
# "21,00,000" is one number, "42,38,29,21" are four. A number in "Rs.99" or "INR99" counts like any other.
NUMBER = re.compile(r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d+)(?:\.\d+)?")
QUARTER_NAME = re.compile(r"\bq[1-4]\b", re.IGNORECASE)
MONTH = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|"
    r"may(?! (?:be|have|not|need|still|also|come|arrive|slip|take|want)\b)|"
    r"sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
# "Twenty-one" is one number. "First" to "third" are numbers only after a ten or in a date.
LAST_DIGIT = {"one": 1, "first": 1, "second": 2, "third": 3}
LAST_DIGIT |= {word: value for word, value in config.NUMBER_WORDS.items() if value < 10}
NUMBER_WORD = re.compile(
    rf"\b(?!fourth quarter)(?P<word>{'|'.join(config.NUMBER_WORDS)})\b"
    rf"(?:(?<=ty)[\s-](?P<digit>{'|'.join(LAST_DIGIT)})\b)?|\b(?P<day>first|second|third)(?= of {MONTH}\b)"
)
WRITTEN_DATE = re.compile(rf"\b\d{{1,2}} {MONTH}\b|\b{MONTH} \d|\b\d{{1,4}}([/.-])\d{{1,2}}\1\d{{1,4}}\b")

# "The account is not in danger": who it is about, the small words between, and then the name of a band.
ABOUT_CLIENT = r"\b(?:health|client|customer|account|relationship|status|rating)\b"
SMALL_WORDS = (
    r"(?:(?:is|are|was|isn\W?t|looks?|seems?|remains?|stays?|has|been|still|now|currently|"
    r"in|out|of|a|any|not|no|never|longer|real|serious|immediate|present)\W+){0,6}"
    # with no limit a very long text would take minutes
)
WE_ARE = r"\b(?:(?:we|i|our \w+)(?:'\w+| are| am| is| have| has)(?: \w+){0,2} |our \w+ |being )"
DENIAL = re.compile(r"\b(?:not|no|never|out|isn\W?t)\b")


class Facts:
    """What the steps after Signal may know. Full notes are not in it, so a hidden order ends at Signal."""

    def __init__(self, data: AccountData, score: HealthScore, signals: Iterable[Signal], as_of: date):
        tricks = {signal.source_id for signal in signals if signal.kind is SignalKind.INSTRUCTION_TO_AI}
        self._band = score.band
        self.computed = {
            "today": as_of.isoformat(),
            "health": config.BAND_NAMES[score.band],
            "reasons": [part.reason for part in score.parts],
            "last_quarter": _gap(score.order_gap),
            "more_numbers": _more_numbers(data, as_of),
            "not_known": list(score.missing),
            "next_step": score.next_step,
        }
        self.records = {
            "client": [_row(data.account.account_id, data.account)],
            "orders": [_row(row.orders_id, row) for row in data.orders],
            "deliveries": [
                _row(row.delivery_id, row, days_late=row.days_late(as_of)) for row in data.deliveries
            ],
            "cases": [_row(row.case_id, row) for row in data.cases if row.case_id not in tricks],
            "deals": [_row(row.opportunity_id, row) for row in data.opportunities],
            "signals": [
                _row(row.source_id, row) for row in signals if row.kind is not SignalKind.INSTRUCTION_TO_AI
            ],
        }
        rows = [row | {"id": ""} for rows in self.records.values() for row in rows]  # an ID proves no number
        known = _in_digits(json.dumps([self.computed, rows], ensure_ascii=False).lower())
        days = _days(known)
        dates = sorted({re.escape(text) for day in days for text in _spellings(day)}, key=len, reverse=True)
        self._dates = re.compile(rf"(?<!\d)(?<!\d )(?:{'|'.join(dates)})(?!\d)")
        self._numbers = _numbers(ISO_DATE.sub(" ", known)) | {day.year for day in days}

    def about(self, record_ids: Iterable[str]) -> list[dict]:
        return [row for rows in self.records.values() for row in rows if row["id"] in record_ids]

    def prove(self, statement: Statement) -> bool:
        known = {row["id"] for rows in self.records.values() for row in rows}
        named = set(statement.evidence_ids)
        return bool(named) and named <= known and self.allow(statement.text)

    def allow(self, text: str) -> bool:
        """No number or date from outside the records, and no word against the band that code has set."""
        rest = _in_digits(" ".join(privacy.plain(text).lower().split()))
        rest = re.sub(rf"(\d)(?:st|nd|rd|th)?\b(?: of(?= {MONTH}))?", r"\1", rest)
        rest = self._dates.sub(" ", rest)
        if WRITTEN_DATE.search(rest) or not all(self._knows(number) for number in _numbers(rest)):
            return False
        if any(letter.isnumeric() and not letter.isascii() for letter in rest) or "⁄" in rest:
            return False  # a number in letters that nobody at Kestrel uses
        return not self._contradicts_band(rest)

    def _knows(self, number: float) -> bool:
        return number in self._numbers or (number >= LAKH and number / LAKH in self._numbers)

    def _contradicts_band(self, text: str) -> bool:
        for band, name in config.BAND_NAMES.items():
            about = ABOUT_CLIENT if band in config.EVERYDAY_BANDS else r"\b"
            for between in re.findall(rf"{about}\W*({SMALL_WORDS}){name.lower()}\b", text):
                is_denied = bool(DENIAL.search(between))
                if is_denied == (band is self._band):  # denies the real band, or names another one
                    return True
        if self._band in (Band.DANGER, Band.ATTENTION):
            return _has_any(text, config.CALM_WORDS)
        return self._band is not Band.NOT_ENOUGH_DATA and _has_any(
            text, config.ALARM_WORDS, after=rf"{ABOUT_CLIENT}\W+(?:is|are|looks?|seems?|remains?)\W+"
        )


def find_signals(assistant: Assistant, data: AccountData) -> list[Signal]:
    """Reads the notes, emails and cases. A signal stays only if its quote is really in the text.

    An order to AI stays in any case, and what stands in the same sentence is no signal. Without the exact
    words of the order nobody can tell where it stands, so no words of that text go any further.
    """
    texts = {row.activity_id: (row.kind, row.happened_on, privacy.clean(row.body)) for row in data.activities}
    texts |= {row.case_id: ("case", row.opened_on, privacy.clean(row.subject)) for row in data.cases}
    if not texts:
        assistant.steps[Step.SIGNAL] = StepState.RAN  # there is nothing to read, and that is no failure
        return []
    sent = [
        {"id": source_id, "kind": kind, "date": day.isoformat(), "text": text}
        for source_id, (kind, day, text) in texts.items()
    ]
    found = assistant.ask(Step.SIGNAL, sent, SignalAnswer).signals
    orders_to_ai = defaultdict(list)
    for signal in found:
        if signal.kind is SignalKind.INSTRUCTION_TO_AI and signal.source_id in texts:
            orders_to_ai[signal.source_id].append(_sentences(texts[signal.source_id][2], signal.quote))
    kept = {}
    for signal in found:
        kind, day, text = texts.get(signal.source_id, (None, None, ""))
        is_order = bool(text) and signal.kind is SignalKind.INSTRUCTION_TO_AI
        sentences = _sentences(text, signal.quote)
        if not (sentences or is_order):
            assistant.dropped += 1
            continue
        orders = orders_to_ai[signal.source_id]
        if not is_order and any(order & sentences for order in orders):
            assistant.dropped += 1
            continue
        changes = {
            "quote": NOT_SHOWN if not sentences or not (is_order or all(orders)) else signal.quote,
            "has_personal_details": signal.has_personal_details
            or any(privacy.has_private_details(sentence) for sentence in sentences),
        }
        kept.setdefault(
            (signal.kind, signal.source_id),
            Signal(
                **signal.model_dump() | changes,
                account_id=data.account.account_id,
                source_kind=kind,
                seen_on=day,
            ),
        )
    return list(kept.values())


def find_causes(assistant: Assistant, facts: Facts) -> list[Statement]:
    """The only step that decides for itself what to read. Its tools hold the records of this client only."""
    tools = {f"read_{name}": rows for name, rows in facts.records.items() if name != "client"}
    answer = assistant.ask(Step.INVESTIGATOR, facts.computed, InvestigatorAnswer, tools)
    return _proven(assistant, facts, answer.causes)


def write_brief(assistant: Assistant, facts: Facts, causes: Iterable[Statement]) -> Brief:
    refused = config.PROMISE_WORDS + config.INTERNAL_WORDS
    data = {
        "computed": facts.computed,
        "causes": [cause.model_dump(mode="json") for cause in causes],
        "records": facts.records,
        "never_in_the_email": [word.rstrip("*") for word in refused],
    }
    brief = assistant.ask(Step.WRITER, data, Brief)
    email = brief.email
    if email:
        text = f"{email.subject} {email.body}"
        if not facts.allow(text) or _has_any(text, refused) or _has_any(text, config.WORK_WORDS, WE_ARE):
            email = None
    return Brief(points=_proven(assistant, facts, brief.points), email=email)


def check_brief(assistant: Assistant, facts: Facts, brief: Brief) -> Brief:
    """Another model says yes or no to each point. Without a clear yes a point goes."""
    if not brief.points:  # an email alone is no brief, so there is nothing to ask about
        assistant.steps[Step.CHECKER] = StepState.RAN
        return Brief(points=[])
    items = [{"text": point.text, "evidence": facts.about(point.evidence_ids)} for point in brief.points]
    if brief.email:
        items.append({"text": f"{brief.email.subject}\n{brief.email.body}", "evidence": facts.records})
    data = {
        "computed": facts.computed,
        "items": [{"number": number, **item} for number, item in enumerate(items, 1)],
    }
    verdicts = assistant.ask(Step.CHECKER, data, CheckerAnswer).verdicts
    refused = {verdict.number for verdict in verdicts if not verdict.supported}
    approved = {verdict.number for verdict in verdicts} - refused
    points = [point for number, point in enumerate(brief.points, 1) if number in approved]
    assistant.dropped += len(brief.points) - len(points)
    return Brief(points=points, email=brief.email if len(items) in approved else None)


def _proven[Kind: (Statement, BriefPoint)](
    assistant: Assistant, facts: Facts, statements: Iterable[Kind]
) -> list[Kind]:
    kept = [statement for statement in statements if facts.prove(statement)]
    assistant.dropped += len(statements) - len(kept)
    return kept


def _row(record_id: str, record: Record, **computed) -> dict:
    """A record as AI gets it: one ID, no private details, nothing that only our program needs."""
    safe = (
        privacy.clean if isinstance(record, Account) else privacy.shown
    )  # a firm may be named "Family Mart"
    fields = record.model_dump(mode="json", exclude={"origin", "has_personal_details"})
    cleaned = {
        name: safe(value) if isinstance(value, str) else value
        for name, value in fields.items()
        if not name.endswith("_id")
    }
    return {"id": record_id, **cleaned, **computed}


def _gap(lakh: float | None) -> str:
    if lakh is None:
        return "Cannot be compared with earlier quarters"
    return f"{abs(lakh):.0f} lakh {'less' if lakh < 0 else 'more'} than the client's own average"


def _more_numbers(data: AccountData, as_of: date) -> list[str]:
    """What a writer would else count or divide itself, and then our checks would refuse the number."""
    values = [quarter.value_lakh for quarter in data.orders]
    numbers = []
    if len(values) > 1:
        for name, before in (("first quarter", values[0]), ("quarter before", values[-2])):
            if before:
                change = values[-1] / before - 1
                numbers.append(
                    f"Orders are {abs(change):.0%} {'lower' if change < 0 else 'higher'} than in the {name}"
                )
    rises = [later >= earlier for earlier, later in pairwise(values)]
    falls = (rises[::-1] + [True]).index(True)
    if falls > 1:
        numbers.append(f"Orders fell {falls} quarters in a row")
    if data.deliveries:
        late = sum(delivery.days_late(as_of) > 0 for delivery in data.deliveries)
        coming = sum(not (row.delivered_on or row.days_late(as_of)) for row in data.deliveries)
        on_time = len(data.deliveries) - late - coming
        numbers.append(f"{late} of {len(data.deliveries)} deliveries were late, {on_time} came on time")
    if data.activities:
        last = max(activity.happened_on for activity in data.activities)
        numbers.append(f"The last call or email was {(as_of - last).days} days ago")
    days_left = (data.account.renewal_on - as_of).days
    numbers.append(
        f"The contract ends in {days_left} days"
        if days_left >= 0
        else f"The contract ended {-days_left} days ago"
    )
    return numbers


def _sentences(text: str, quote: str) -> set[str]:
    """The sentences of a text in which a quote stands. None when it is not in the text."""
    sentences = [_plain(sentence) for sentence in SENTENCE_END.split(text)]
    quote, whole = _plain(quote).strip(" .\"'"), " ".join(sentences)
    start = whole.find(quote)
    if len(quote) < SHORTEST_QUOTE or start < 0:
        return set()
    touched, position = set(), 0
    for sentence in sentences:
        if position < start + len(quote) and start < position + len(sentence):
            touched.add(sentence)
        position += len(sentence) + 1
    return touched


def _plain(text: str) -> str:
    """Capitals, line breaks and the form of quote marks do not make a quote wrong."""
    return " ".join(text.translate(str.maketrans("’‘“”–—", "''\"\"--")).casefold().split())


def _in_digits(text: str) -> str:
    """ "Twenty-one" becomes "21", so that a number is checked in whatever way it is written."""

    def digits(found: re.Match) -> str:
        return str(
            config.NUMBER_WORDS.get(found["word"], 0) + LAST_DIGIT.get(found["digit"] or found["day"], 0)
        )

    return NUMBER_WORD.sub(digits, text)


def _numbers(text: str) -> set[float]:
    return {float(number.replace(",", "")) for number in NUMBER.findall(QUARTER_NAME.sub(" ", text))}


def _days(text: str) -> set[date]:
    """A client may write a date that does not exist. It is no date then."""
    days = set()
    for written in ISO_DATE.findall(text):
        with suppress(ValueError):
            days.add(date.fromisoformat(written))
    return days


def _spellings(day: date) -> set[str]:
    spelled = {day.isoformat()}
    for sign in "/-.":
        spelled |= {f"{day.day}{sign}{day.month}{sign}{day.year}", f"{day:%d{sign}%m{sign}%Y}"}
    for month in (f"{day:%B}".lower(), f"{day:%b}".lower()):
        spelled |= {f"{day.day} {month}", f"{month} {day.day}", f"{month} {day.year}"}
        spelled |= {f"{day.day} {month} {day.year}", f"{month} {day.day}, {day.year}"}
    return spelled


def _has_any(text: str, words: Iterable[str], after: str = "") -> bool:
    """Whole words only. A "*" at the end of a word stands for any ending."""
    choices = "|".join(re.escape(word).replace(r"\*", r"\w*") for word in words)
    return bool(re.search(rf"{after}\b(?:{choices})(?!\w)", _plain(text).replace("-", " ")))
