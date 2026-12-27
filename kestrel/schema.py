"""The shape of every record. Nothing else in the project defines a record."""

from datetime import date, datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Record(BaseModel):
    """Cannot be changed after it is made, and refuses a field it does not know."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# --- Source records: Kestrel's own data, only read ---


Origin = Literal["case", "synthetic"]  # from the case study, or made up by us


class Source(Record):
    origin: Origin


class Role(StrEnum):
    REP = "rep"
    MANAGER = "manager"
    HEAD = "head"
    ADMIN = "admin"


class User(Source):
    user_id: str
    name: str
    role: Role
    areas: tuple[str, ...] = ()  # territories of a rep, regions of a manager


class Account(Source):
    account_id: str
    name: str
    territory: str
    owner_id: str
    renewal_on: date

    @property
    def region(self) -> str:
        return self.territory.split("-")[0]


class QuarterOrders(Source):
    orders_id: str
    account_id: str
    quarter: str
    ends_on: date
    value_lakh: float = Field(ge=0, allow_inf_nan=False)


class Delivery(Source):
    delivery_id: str
    account_id: str
    promised_on: date
    delivered_on: date | None = None

    def days_late(self, as_of: date) -> int:
        """Up to today when it has not arrived yet."""
        return max(0, ((self.delivered_on or as_of) - self.promised_on).days)


class Case(Source):
    case_id: str
    account_id: str
    subject: str
    opened_on: date
    closed_on: date | None = None
    escalated: bool = False


class Activity(Source):
    activity_id: str
    account_id: str
    kind: Literal["call", "email"]
    happened_on: date
    body: str


class Opportunity(Source):
    opportunity_id: str
    account_id: str
    name: str
    stage: str
    value_lakh: float = Field(ge=0, allow_inf_nan=False)
    close_on: date

    @property
    def is_open(self) -> bool:
        """Salesforce names its finished stages "Closed Won" and "Closed Lost"."""
        return not self.stage.startswith("Closed")


class AccountData(Record):
    """Everything known about one client on one day, oldest first."""

    account: Account
    orders: tuple[QuarterOrders, ...] = ()
    deliveries: tuple[Delivery, ...] = ()
    cases: tuple[Case, ...] = ()
    activities: tuple[Activity, ...] = ()
    opportunities: tuple[Opportunity, ...] = ()

    @property
    def texts(self) -> int:
        """Notes, emails and cases, which AI has to read."""
        return len(self.activities) + len(self.cases)

    @property
    def open_cases(self) -> tuple[Case, ...]:
        return tuple(case for case in self.cases if case.closed_on is None)

    @property
    def open_deals(self) -> tuple[Opportunity, ...]:
        return tuple(deal for deal in self.opportunities if deal.is_open)


# --- AI: who is asked, and what happened ---


class Step(StrEnum):
    """The four AI steps, in the order they run."""

    SIGNAL = "signal"
    INVESTIGATOR = "investigator"
    WRITER = "writer"
    CHECKER = "checker"


class StepState(StrEnum):
    RAN = "ran"
    NOT_READY = "not_ready"  # there was no provider to ask
    FAILED = "failed"  # no provider gave a usable answer
    LIMIT = "limit"  # the calls for this client ran out
    BLOCKED = "blocked"  # the text still had contact details, so it was not sent
    SKIPPED = "skipped"  # an earlier step did not finish


class CallResult(StrEnum):
    OK = "ok"
    TIMEOUT = "timeout"
    NO_CONNECTION = "no_connection"
    RATE_LIMIT = "rate_limit"
    SERVER_ERROR = "server_error"
    REJECTED = "rejected"  # the key or a setting is wrong, somebody has to repair it
    BAD_ANSWER = "bad_answer"  # does not fit the shape we asked for


class ProviderState(StrEnum):
    READY = "ready"
    NO_KEY = "no_key"
    NOT_PRIVATE = "not_private"  # its required privacy options are missing
    SWITCHED_OFF = "switched_off"


class Provider(Record):
    name: str
    base_url: str
    key_name: str  # the name of the key in .env, never the key
    model: str
    checker_model: str  # of another family, so that no model judges its own text
    enabled: bool
    options: dict = {}


class AICall(Record):
    """One request to a provider. It has no field for the text that was sent or received."""

    account_id: str
    step: Step
    provider: str
    model: str
    prompt_version: str
    started_at: datetime
    seconds: float
    tokens_in: int
    tokens_out: int
    result: CallResult


# --- Results of one scan ---


class SignalKind(StrEnum):
    """What AI may report from a note, an email or a case. It picks from this list only."""

    SECOND_SUPPLIER = "second_supplier"
    DELIVERY_COMPLAINT = "delivery_complaint"
    QUALITY_COMPLAINT = "quality_complaint"
    ORDER_DELAYED = "order_delayed"
    RENEWAL_ON_HOLD = "renewal_on_hold"
    CUSTOMER_REQUEST = "customer_request"
    GROWTH_INTEREST = "growth_interest"
    HAPPY = "happy"
    INSTRUCTION_TO_AI = "instruction_to_ai"


class FoundSignal(Record):
    """What AI reports about one place in a text."""

    kind: SignalKind
    source_id: str
    quote: str
    has_personal_details: bool


class Signal(FoundSignal):
    """With what code knows about the text. AI is not asked for these."""

    account_id: str
    source_kind: Literal["call", "email", "case"]
    seen_on: date


class Statement(Record):
    """One sentence from AI with the IDs of the records that prove it."""

    text: str
    evidence_ids: tuple[str, ...]


class Section(StrEnum):
    NOW = "now"
    STRENGTH = "strength"
    WEAKNESS = "weakness"
    RISK = "risk"
    NEXT = "next"


class BriefPoint(Statement):
    section: Section


class EmailDraft(Record):
    subject: str
    body: str


class Brief(Record):
    points: tuple[BriefPoint, ...]
    email: EmailDraft | None = None  # None when the draft did not pass the checks


class Verdict(Record):
    number: int
    reason: str  # before the yes or no, so that a model gives its reason first
    supported: bool


class SignalAnswer(Record):
    signals: tuple[FoundSignal, ...]


class InvestigatorAnswer(Record):
    causes: tuple[Statement, ...]


class CheckerAnswer(Record):
    verdicts: tuple[Verdict, ...]


class Band(StrEnum):
    VERY_GOOD = "very_good"
    GOOD = "good"
    ATTENTION = "attention"
    DANGER = "danger"
    NOT_ENOUGH_DATA = "not_enough_data"


class ScorePart(Record):
    name: Literal["orders", "support", "deals"]
    points: float
    out_of: int
    reason: str
    evidence_ids: tuple[str, ...]


class HealthScore(Record):
    points: int | None  # None when there is not enough data
    band: Band
    parts: tuple[ScorePart, ...]
    order_change: float | None  # last quarter against the client's own average, -0.42 is 42% less
    order_gap: float | None  # the same difference in lakh rupees, below zero when money is lost
    next_step: str  # what the sales rep should do first
    missing: tuple[str, ...] = ()  # what we do not know about this client
    lowered_by: str | None = None  # ID of the note or email that lowered the band

    @property
    def losses(self) -> tuple[ScorePart, ...]:
        """The parts that cost points, the biggest loss first."""
        lost = [part for part in self.parts if part.points < part.out_of]
        return tuple(sorted(lost, key=lambda part: part.points - part.out_of))


class AccountResult(Record):
    account_id: str
    score: HealthScore
    signals: tuple[Signal, ...] = ()
    brief: Brief | None = None
    steps: dict[Step, StepState] = {}
    dropped: int = 0  # statements of AI that the records did not support


class ScanError(Record):
    """Which client failed and how. Never the text of the error, which may be private."""

    account_id: str
    kind: str


class ScanRun(Record):
    run_id: str
    as_of: date
    started_at: datetime
    finished_at: datetime
    results: tuple[AccountResult, ...]
    calls: tuple[AICall, ...] = ()
    errors: tuple[ScanError, ...] = ()
    saved: bool = True  # False after a test run, or when a better scan of the same day stays

    @property
    def steps_finished(self) -> int:
        """How much AI has read and written. After an outage it is less than on a good day."""
        return sum(state is StepState.RAN for result in self.results for state in result.steps.values())


class ProviderUse(Record):
    """What one provider did in one scan."""

    calls: int
    failed: dict[CallResult, int]  # how many calls had no usable answer, and why
    tokens_in: int
    tokens_out: int
    seconds: float


class ScanReport(Record):
    """How a scan went, for the admin. Numbers only: no field for the health or the words of a client."""

    saved: bool
    as_of: date
    finished_at: datetime
    clients: int  # in the scan, also those with too little data for a score
    errors: tuple[ScanError, ...]
    unread: int  # clients with notes that AI did not read
    briefs: int
    dropped: int  # what the checks refused
    stopped: dict[StepState, int]  # AI steps that did not finish
    providers: dict[str, ProviderUse]


class CheckGroup(StrEnum):
    FINDS = "finds"
    RULES = "rules"
    COMPLETE = "complete"


class Check(Record):
    """One thing that we know about the demo data, and whether the scan got it right."""

    group: CheckGroup
    name: str  # names no client, because every user may read it
    passed: bool


class Evaluation(Record):
    """How right AI was in one scan. Like the report it has no field for a client."""

    as_of: date
    finished_at: datetime
    seconds: float
    clients: int
    texts: int
    sentences: int  # in the summaries
    refused: int  # findings and sentences that did not pass our checks
    tokens: int
    checks: tuple[Check, ...]


# --- What people did: only added, never changed ---


class ActionKind(StrEnum):
    DONE = "done"
    LATER = "later"
    WRONG = "wrong"
    DRAFT_CHECKED = "draft_checked"


class AlertAction(Record):
    """With the health at that moment, so that the pilot can count how many alerts were right."""

    run_id: str
    account_id: str
    band: Band
    user_id: str
    user_name: str  # as it was then, so that the record can be read after the user left
    kind: ActionKind
    at: datetime
    note: str = ""


# --- Views: built when a page asks, never saved ---


class LoggedText(Record):
    """That there was a call or an email, and when. It has no field for the text."""

    origin: Origin
    activity_id: str
    kind: Literal["call", "email"]
    happened_on: date


class ClientView(Record):
    """What a page may show about one client. Of a note it has only the short quotes of the signals."""

    origin: Origin
    account_id: str
    name: str
    territory: str
    owner: str
    renewal_on: date
    as_of: date
    orders: tuple[QuarterOrders, ...]
    deliveries: tuple[Delivery, ...]
    cases: tuple[Case, ...]
    open_deals: tuple[Opportunity, ...]
    logged: tuple[LoggedText, ...]
    texts: int  # notes, emails and cases that AI had to read
    result: AccountResult | None  # None when no scan has scored this client
    actions: tuple[AlertAction, ...]  # the newest first

    @property
    def score(self) -> HealthScore | None:
        return self.result.score if self.result else None

    @property
    def open_cases(self) -> tuple[Case, ...]:
        return tuple(case for case in self.cases if case.closed_on is None)

    @property
    def was_read(self) -> bool:
        """Whether AI read the notes, emails and cases of this client in the last scan."""
        return bool(self.result) and self.result.steps.get(Step.SIGNAL) is StepState.RAN

    @property
    def said(self) -> tuple[Signal, ...]:
        """The newest first. Orders to AI are no words about the business."""
        signals = self.result.signals if self.result else ()
        words = [signal for signal in signals if signal.kind is not SignalKind.INSTRUCTION_TO_AI]
        return tuple(sorted(words, key=lambda signal: signal.seen_on, reverse=True))


class DueIn(StrEnum):
    """How soon, the most urgent first."""

    WEEK = "week"
    MONTH = "month"
    KEEP = "keep"


class FollowUp(Record):
    """One thing to do for a client, and the record or the words that it comes from."""

    due: DueIn
    what: str
    why: str


class Stop(Record):
    """What happened to one client in one step of the flow chart."""

    step: str  # the name of the step in the chart
    said: str
    shown: tuple[tuple[str, str], ...] = ()  # a label, and the words or numbers as they are at this step
    carries: str = ""  # what goes on from here, in a few words


class Story(Record):
    """One example on its way through the flow chart."""

    key: str
    title: str
    about: str
    criterion: str  # what the case study looks for, and this example shows
    stops: tuple[Stop, ...]


class Alert(Record):
    """One client in the alert email. It has no field for words from a note, because emails get passed on."""

    account_id: str
    client: str
    owner: str  # a manager reads about the clients of several reps
    territory: str
    band: Band
    reasons: tuple[str, ...]
    next_step: str
    handled: AlertAction | None = None  # the action that keeps this alert quiet
    quiet_until: date | None = None


class AlertEmail(Record):
    """What one user gets after the nightly scan. Without `alerts` there is no email."""

    to: str
    subject: str
    alerts: tuple[Alert, ...]
    handled: tuple[Alert, ...]


class QbrCustomer(Record):
    """The quarterly review for the client. It has no field for our score, signals, deals or text by AI."""

    client: str
    owner: str
    quarter: str
    as_of: date
    renewal_on: date
    orders: tuple[QuarterOrders, ...]
    deliveries: tuple[Delivery, ...]  # promised for this quarter
    cases: tuple[Case, ...]  # still open, or closed in this quarter
    next_steps: tuple[str, ...]


class QbrInternal(Record):
    """The same review with everything that stays at Kestrel."""

    customer: QbrCustomer
    score: HealthScore | None
    was_read: bool  # False: AI did not read the texts, so an empty `said` means nothing
    said: tuple[Signal, ...]
    points: tuple[BriefPoint, ...]
    open_deals: tuple[Opportunity, ...]


class DeliveryQuarter(Record):
    name: str
    deliveries: tuple[Delivery, ...]  # promised for this quarter


class DeliveryReport(Record):
    """How punctual the deliveries to one client were, for the client. It has no field for our own view."""

    client: str
    owner: str
    as_of: date
    quarters: tuple[DeliveryQuarter, ...]
    late_cases: tuple[Case, ...]
    asked_on: date | None  # when the client asked for this report, while that case is still open


class AllClients(Record):
    """All clients of one user, with everything that stays at Kestrel."""

    owner: str
    as_of: date
    clients: tuple[ClientView, ...]


class Worth(Record):
    """What the solution brings in one year, in lakh rupees. Saved time is not cash, so nothing adds up."""

    orders_kept_lakh: float
    margin_kept_lakh: float
    time_today_lakh: float  # what preparing and reporting costs now
    hours_saved_per_week: float  # for each rep, on average over all reps
    time_saved_lakh: float
    share_that_pays: float | None  # so much of the lost orders has to stay to pay for running it


class Table(Record):
    """One table on a page. The tables of a report are also in its Excel file."""

    title: str
    headings: tuple[str, ...]
    rows: tuple[tuple[str | int | float | date, ...], ...]
    note: str = ""
