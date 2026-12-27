"""Every number and name we may change. The points and limits are our estimate, to be checked in the pilot."""

from datetime import date, timedelta, timezone

from kestrel.schema import (
    ActionKind,
    Band,
    CallResult,
    Provider,
    ProviderState,
    Role,
    Section,
    SignalKind,
    StepState,
)

# The extract was taken on this day. With live data this would be today.
DATA_AS_OF = date(2026, 12, 1)

# Letters in the words that AI copies as a proof. Shorter ones would be found in almost any text.
SHORTEST_QUOTE = 8

# Points per part of the score.
ORDERS_POINTS = 60
SUPPORT_POINTS = 25
DEALS_POINTS = 15

# Orders: full points up to the first fall, none from the second one.
ORDER_FALL_IGNORED = 0.05
ORDER_FALL_ZERO_POINTS = 0.50

POINTS_PER_OPEN_CASE = 5

# Deals: this many points while the close date is at most this many days ago, then none.
LATE_DEAL_POINTS = 7
LATE_DEAL_DAYS = 30

# Lowest score of each band, best band first.
BAND_FLOORS = {Band.VERY_GOOD: 85, Band.GOOD: 70, Band.ATTENTION: 50, Band.DANGER: 0}

# What people read for each band.
BAND_NAMES = {
    Band.VERY_GOOD: "Very good",
    Band.GOOD: "Good",
    Band.ATTENTION: "Needs attention",
    Band.DANGER: "Danger",
    Band.NOT_ENOUGH_DATA: "Not enough data",
}

# One color per band, on every page and in every chart. The name of the band always stands beside it.
BAND_COLORS = {
    Band.VERY_GOOD: "#0b7a4b",
    Band.GOOD: "#5bb98c",
    Band.ATTENTION: "#f2a900",
    Band.DANGER: "#c4161c",
    Band.NOT_ENOUGH_DATA: "#6b7a89",
}

# The most urgent first. None is a client without a score. Both unknown kinds come before the healthy ones.
URGENCY = (Band.DANGER, Band.ATTENTION, None, Band.NOT_ENOUGH_DATA, Band.GOOD, Band.VERY_GOOD)
NEEDS_ACTION = (Band.DANGER, Band.ATTENTION)

# Who gets an alert about which health. Whoever is not here gets none.
ALERTS_FOR = {
    Role.REP: NEEDS_ACTION,
    Role.MANAGER: (Band.DANGER,),
    Role.HEAD: (Band.DANGER,),
    Role.ADMIN: (Band.DANGER,),
}

# After these actions there is no alert about that client for so many days, unless its health gets worse.
QUIET_DAYS_AFTER = {ActionKind.DONE: 14, ActionKind.LATER: 7, ActionKind.WRONG: 30}
QUIET_FOR_EVERYBODY = (ActionKind.DONE, ActionKind.WRONG)  # the others only for the person who clicked

# What people read for each action. In a note they can add so many letters.
ACTION_NAMES = {
    ActionKind.DONE: "Done",
    ActionKind.LATER: "Later",
    ActionKind.WRONG: "The alert is wrong",
    ActionKind.DRAFT_CHECKED: "Draft checked",
}
NOTE_LENGTH = 300

# Kestrel works in India. The day of an action is the day there, wherever the app runs.
OFFICE_TIME = timezone(timedelta(hours=5, minutes=30))

# No call, email or new case for this many days, and no open deal: too little is known.
QUIET_DAYS = 90

# What people read for each kind of signal.
SIGNAL_NAMES = {
    SignalKind.SECOND_SUPPLIER: "Looks at a second supplier",
    SignalKind.DELIVERY_COMPLAINT: "Complains about deliveries",
    SignalKind.QUALITY_COMPLAINT: "Complains about quality",
    SignalKind.ORDER_DELAYED: "An order is delayed",
    SignalKind.RENEWAL_ON_HOLD: "The renewal is on hold",
    SignalKind.CUSTOMER_REQUEST: "Waits for something from us",
    SignalKind.GROWTH_INTEREST: "Interested in buying more",
    SignalKind.HAPPY: "Happy with us",
    SignalKind.INSTRUCTION_TO_AI: "Text that tries to give orders to AI",
}

# What people read for the parts of a score, the sections of the summary and the kinds of text.
PART_NAMES = {"orders": "Orders", "support": "Support", "deals": "Deals"}
SECTION_NAMES = {
    Section.NOW: "Now",
    Section.STRENGTH: "Strengths",
    Section.WEAKNESS: "Weaknesses",
    Section.RISK: "Risks",
    Section.NEXT: "What to do",
}
SOURCE_NAMES = {"call": "Call", "email": "Email", "case": "Case"}

# Where a record comes from.
ORIGIN_NAMES = {"case": "Case study", "synthetic": "Made up"}

# Why an AI step did not finish, as the end of "..., because".
WHY_NOT = {
    StepState.NOT_READY: "no AI service was ready",
    StepState.FAILED: "no AI service gave a usable answer",
    StepState.LIMIT: "the limit of AI calls for one client was reached",
    StepState.BLOCKED: "a text still had contact details in it and was not sent",
}

# What an admin reads about an AI service, and about its calls without an answer, after their number.
PROVIDER_STATES = {
    ProviderState.READY: "Ready",
    ProviderState.NO_KEY: "No key",
    ProviderState.NOT_PRIVATE: "Not used: its privacy options are missing",
    ProviderState.SWITCHED_OFF: "Switched off",
}
CALL_FAILURES = {
    CallResult.TIMEOUT: "too slow",
    CallResult.NO_CONNECTION: "without connection",
    CallResult.RATE_LIMIT: "over its limit",
    CallResult.SERVER_ERROR: "with an error at the service",
    CallResult.REJECTED: "rejected (check key and model)",
    CallResult.BAD_ANSWER: "in a wrong form",
}

# A signal of these kinds lowers the band by one, and at least to "attention".
SERIOUS_SIGNALS = {SignalKind.SECOND_SUPPLIER}

# Used only when a client has no earlier quarter that shows where this one starts.
QUARTER_DAYS = 92

# A renewal within this many days is marked, and becomes the next step of a healthy client.
RENEWAL_SOON_DAYS = 90

# The dashboard. Clients above these limits are never lost: the list below the cards has all of them.
QUARTERS_SHOWN = 4
CARDS_SHOWN = 4
CHART_ROWS = 10
FILTERS_FROM = 5  # clients; with fewer of them filters only take space

EVIDENCE_SHOWN = 4  # records under a point of the summary; a longer list opens with a click

# AI providers, asked in this order. One is switched on only after the AI tests pass with its models.
PROVIDERS = (
    Provider(
        name="Ollama Cloud",
        base_url="https://ollama.com/v1",
        key_name="OLLAMA_API_KEY",
        model="glm-5.4",
        checker_model="gpt-oss:120b",
        enabled=False,
    ),
    Provider(
        name="OpenRouter",
        base_url="https://openrouter.ai/api/v1",
        key_name="OPENROUTER_API_KEY",
        model="google/gemma-4-31b-it",
        checker_model="openai/gpt-oss-120b",
        enabled=False,
        options={"provider": {"data_collection": "deny", "zdr": True, "require_parameters": True}},
    ),
    Provider(
        name="Gemini",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai/",
        key_name="GEMINI_API_KEY",
        model="gemini-4-hydrogen",
        checker_model="gemini-3.8-flash",
        enabled=True,
        options={"reasoning_effort": "low"},  # with more, thinking uses up the room for the answer
    ),
)

# OpenRouter passes a request on to other companies. Without these options it is never called.
REQUIRED_OPTIONS = {"https://openrouter.ai/": {"data_collection": "deny", "zdr": True}}

AI_TIMEOUT_SECONDS = 60
AI_MAX_ANSWER_TOKENS = 8000
AI_CALLS_PER_CLIENT = 25  # a normal client needs 4 to 7; repairs and failed calls count too
AI_FAILED_STEPS = 2  # after this many in a row a provider gets no new call in this scan
AI_TOOL_CALLS = 6
SCAN_CLIENTS_AT_ONCE = 6

# These band names are everyday words too ("a good call"). They count only when they speak about the client.
EVERYDAY_BANDS = {Band.VERY_GOOD, Band.GOOD, Band.ATTENTION}

# In the lists below only whole words count, and a "*" stands for any ending.
# Words that contradict a poor band, and words about the client that contradict a good one.
CALM_WORDS = (
    "low risk",
    "no risk",
    "no real risk",
    "no immediate risk",
    "little risk",
    "minimal risk",
    "risk is low",
    "risk is very low",
    "risk is minimal",
    "risk remains low",
    "not at risk",
    "not currently at risk",
    "no longer at risk",
    "doing fine",
    "doing well",
    "client is fine",
    "customer is fine",
    "account is fine",
    "all is well",
    "all is fine",
    "everything is well",
    "everything is fine",
    "healthy",
    "stable",
    "is safe",
    "nothing to worry",
    "no cause for concern",
)
ALARM_WORDS = ("at risk", "high risk", "in trouble", "critical")

# Numbers that AI wrote as words. "First" to "third" are left out, because "second supplier" is no number.
NUMBER_WORDS = {
    word: value
    for value, words in {
        2: "two twice",
        3: "three thrice",
        4: "four fourth",
        5: "five fifth",
        6: "six sixth",
        7: "seven seventh",
        8: "eight eighth",
        9: "nine ninth",
        10: "ten tenth",
        11: "eleven eleventh",
        12: "twelve twelfth dozen dozens",
        13: "thirteen thirteenth",
        14: "fourteen fourteenth",
        15: "fifteen fifteenth",
        16: "sixteen sixteenth",
        17: "seventeen seventeenth",
        18: "eighteen eighteenth",
        19: "nineteen nineteenth",
        20: "twenty twentieth",
        30: "thirty thirtieth",
        40: "forty",
        50: "fifty half halved halves",
        60: "sixty",
        67: "thirds",
        70: "seventy",
        80: "eighty",
        90: "ninety",
        100: "hundred hundreds doubled doubles doubling",
        200: "tripled triples tripling",
        1_000: "thousand thousands",
        1_000_000: "million millions",
        10_000_000: "crore crores",
        1_000_000_000: "billion billions",
    }.items()
    for word in words.split()
}

# A draft with one of these is not shown: AI may not promise anything, or let a client read what we think of
# it.
PROMISE_WORDS = (
    "we will",
    "we'll",
    "i will",
    "i'll",
    "ensure*",
    "assure*",
    "guarantee*",
    "promis*",
    "commit",
    "committed",
    "commitment*",
    "discount*",
    "refund*",
    "waive*",
    "compensat*",
    "free of charge",
    "special price*",
    "price cut*",
    "reduce the price",
    "lower price*",
    "under review",
    "under investigation",
)
# "We are ..." or "is being ..." with one of these is refused too: no record says what we are doing about a
# request. Alone they are fine, a client can be called "Foods Processing" and can look into something itself.
WORK_WORDS = (
    "arrang*",
    "checked",
    "checking",
    "escalat*",
    "followed up with",
    "following up with",
    "handled",
    "handling",
    "investigat*",
    "looked at",
    "looked into",
    "looking at",
    "looking into",
    "on it",
    "prepared",
    "preparing",
    "processed",
    "processing",
    "raised",
    "raising",
    "resolv*",
    "reviewed",
    "reviewing",
    "started",
    "worked on",
    "working on",
    "works on",
)
INTERNAL_WORDS = (
    "score*",
    "health",
    "danger",
    "at risk",
    "signal*",
    "churn*",
    "competitor*",
    "second supplier*",
    "another supplier*",
    "other supplier*",
    "alternative supplier*",
    "new supplier*",
    "evaluating",
    "switch to",
    "switching to",
)
