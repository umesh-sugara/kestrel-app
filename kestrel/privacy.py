"""Removes contact details and price lists, and finds words about somebody's health or family."""

import re
import unicodedata

from kestrel import config

HIDDEN = "[private detail removed]"
NOT_SHOWN = "[words not shown]"  # they belong to an order to AI, or may belong to one

# Nine or more digits with anything but letters between them.
PHONE = re.compile(r"(?:\+\s?)?\(?\d(?:[\W_]{0,20}\d){8,}")
# The same digits as a list of short numbers: "7731, 7740, 7802" or "142, 138, 97".
SHORT_NUMBERS = re.compile(r"\d{1,3}(?:[,;]\s\d{1,3})+|\d{4}(?:[,;]\s\d{4})+")
# Numbers whose form says what they are. They are taken out before the search for phone numbers.
MOBILE = r"(?:91|0)?[6-9]\d{4}\s?\d{5}(?!\d)"
NO_PHONE = re.compile(
    "|".join(
        (
            # 2026-10-07, and 7/10/2026 with any of three signs
            r"(?<!\d)(?:19|20)\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?!\d)",
            r"(?<!\d)(?:0?[1-9]|[12]\d|3[01])(?P<sign>[/.-])(?:0?[1-9]|1[0-2])(?P=sign)(?:19|20)\d\d(?!\d)",
            # an amount: after a rupee sign, in Indian groups, in western groups, or with a decimal point
            rf"(?:₹|\brs\.?|\binr)[^\S\n]?(?!{MOBILE})\d[\d,]*(?:\.\d{{1,2}})?(?!\d|\.\d)",
            r"(?<![\d,.])\d{1,2}(?:,\d\d){0,2},\d{3}(?:\.\d{1,2})?(?![,.]?\d)",
            r"(?<![\d,.])\d{1,3}(?:,\d{3}){1,2}(?:\.\d{1,2})?(?![,.]?\d)",
            r"(?<![\d.])\d{1,8}\.\d{1,2}(?![\d.])",
            # PO-2024-00123456, invoice no. 4400123456
            r"\b(?:po|inv|invoice|sku|qty|quantity)[\s#:.-]{0,3}(?:no\.?\s)?(?:20\d\d[/-])?"
            rf"(?!{MOBILE})\d{{6,}}(?![\W_]{{0,3}}\d)",
        )
    ),
    re.IGNORECASE,
)
# A shorter number is one to call only next to a word that says so: "call his office on 2654 3210".
CALLED = re.compile(
    r"(\b(?:call|phone|mobile|mob|cell|tel|telephone|ph|landline|whatsapp|fax|dial|contact|"
    r"(?:reach|ring|text)(?=\s(?:him|her|them|me|us)\b))"
    r"(?:[\s:.,-]{1,3}(?:on|at|him|her|them|his|their|the|my|me|us|office|home|desk|direct|line|number|no|is)\b)"
    r"{0,5}[\s:.,#-]{0,3})\(?\d(?:[\s()-]{0,2}\d){5,}",
    re.IGNORECASE,
)
# A name on another service, as a link or after the name of the service.
HANDLE = re.compile(
    r"\b(?:linkedin\.com/(?:in/)?|wa\.me/|t\.me/)[\w.%+/-]{2,100}|"
    r"\b(?:skype|telegram|wechat)(?:\s(?:id|name|is)|\s?:){0,2}\s?"
    r"(?:@|(?=[a-z][\w-]{0,30}[\d._]\w))[\w.-]{3,64}",
    re.IGNORECASE,
)
# At most 64 letters stand before the @. Without this limit a very long text would take minutes.
AT = r"\s{0,3}(?:@|[\[({<]\s?(?:at|@)\s?[\])}>])\s{0,3}"
SPOKEN_DOT = r"(?:\sdot\s|\s?[\[({<]\s?(?:dot|\.)\s?[\])}>]\s?)"
DOT = rf"(?:\s?[.。](?=\S)|\s[.。]\s|{SPOKEN_DOT})"
LABEL = r"[\w-]{1,63}"
LETTERS = r"[^\W\d_]{2,}"
ENDING = r"(?:com|in|net|org|co|io|biz|info|gov|edu)\b"  # "at" is also a normal word, so not any ending
EMAIL = re.compile(
    rf"[\w.+%-]{{1,64}}(?:{AT}(?:{LABEL}{DOT})+{LETTERS}|"
    rf"\sat\s(?:(?:{LABEL}{SPOKEN_DOT})+{LETTERS}|(?:{LABEL}[.。])+{ENDING}))",
    re.IGNORECASE,
)

# The price of one item: "₹450", "Rs 520/-", "450 rupees", "1,200 per set", or "145.00". A larger amount, or
# one in lakh, is a payment or a deal.
UP_TO_99999 = r"(?:\d{1,2},\d{3}|\d{1,5})"
AMOUNT = rf"{UP_TO_99999}(?:\.\d{{1,2}})?(?![\d.,]?\d)"
PER_ITEM = (
    r"(?:\s?(?:/|per\s|a\s)\s?(?:pieces?|pcs?|nos?|units?|each|sets?|kits?|kgs?|tons?|tonnes?|met(?:er|re)s?|"
    r"mtrs?|lit(?:er|re)s?|ltrs?|box(?:es)?|bags?|drums?|dozens?|rolls?|pairs?)\b|\s?/-(?:\s?each\b)?|"
    r"\seach\b(?!\sof\b)|\sapiece\b)"
)
NO_ITEM = r"(?!\s?(?:lakhs?|lacs?|crores?|cr|million|mn|mm|cm|m|kg|g|bar|hours?|days?)\b|\s?%)"
# In "SKF 6205 Rs 450" the word belongs to the number behind it, and "6205-2RS" is the name of a bearing.
RUPEES_AFTER = r"(?<=\d\d)(?:\s|(?-i:(?!RS)))(?:rs|rupees?|inr)\b(?![ \t.:-]{0,4}\d)"
# "12.11" is also a day and "10.30" a time, so a short number is a price only in a column of a table.
WITH_CENTS = r"(?:(?:(?<=[\t|])|(?<=\|\s)|(?<=[ ]{3}))\d{1,2}|\d{1,2},\d{3}|\d{3,5})\.\d\d"
PRICE = re.compile(
    rf"(?:₹|\b(?:rs\.?|rupees|inr))\s?{AMOUNT}{NO_ITEM}{PER_ITEM}?|"
    rf"(?<![\w.,]){AMOUNT}(?:{PER_ITEM}|{RUPEES_AFTER})|"
    rf"(?<![\w.,]){WITH_CENTS}(?![\d.,]?\d){NO_ITEM}",
    re.IGNORECASE,
)

# Health and family. A word list misses some cases, so a person still reads every draft.
PRIVATE_WORDS = re.compile(
    r"\b(?:surger\w*|hospital\w*|medical|medicine|illness|ill|sick\w*|disease|cancer|diabet\w*|covid|"
    r"pregnan\w*|maternity|paternity|injur\w*|depress\w*|diagnos\w*|doctor|chemo\w*|"
    r"unwell|icu|clinic|ambulance|cardiac|dialysis|kidney|liver|asthma|fever|tumou?r|therapy|transplant\w*|"
    r"paralys\w*|anxiety|burnout|addict\w*|miscarriage|blood pressure|"
    r"heart (?:trouble|attack|problems?|condition|disease|failure)|(?:had|suffered|after) a stroke|"
    r"(?:his|her|their|poor|ill|bad|mental) health|health (?:reasons?|problems?|issues?|conditions?|trouble)|"
    r"(?:his|her) (?:operation|treatment|recovery)|personal (?:reasons?|emergency|problems?|loss|tragedy)|"
    r"passed away|died|death|funeral|bereave\w*|"
    r"wife|husband|spouse|sons?|daughters?|mother|father|parents|brothers?|sisters?|"
    r"grand(?:mother|father|parents|sons?|daughters?|child|children)|uncle|aunt|nephew|niece|in-laws|"
    r"child|children|kids?|baby|family|divorc\w*|marriage|wedding)\b",
    re.IGNORECASE,
)
# The same words in the names of firms and of things that Kestrel sells or repairs.
WORK_WORDS = re.compile(
    r"(?-i:\b[A-Z]\w+ (?:(?:&|and) )?(?:Brothers|Sons)\b)|"
    r"\b(?:(?:valve|pump|product|bearing|seal|part) family|sister (?:concern|compan(?:y|ies)|unit|plant)|"
    r"mother (?:coil|plant|board|roll)|child parts?|hospital (?:equipment|project|supplies)|"
    r"medical (?:gas|devices?|equipment|grade)|(?:pump|motor|engine|compressor|machine|line) died)\b",
    re.IGNORECASE,
)


def clean(text: str) -> str:
    """The text without contact details and without the prices of a price list. Names of people stay.

    The contacts go first, because half of a phone number can look like a price. One or two amounts are
    part of normal business, for example an open invoice.
    """
    normal = plain(text)
    cleaned = _without_contacts(normal)
    is_price_list = len(PRICE.findall(normal)) >= config.PRICE_LIST_FROM
    return PRICE.sub("[price removed]", cleaned) if is_price_list else cleaned


def has_contact(text: str) -> bool:
    """Finds a text that was never cleaned. A form that `clean` does not know is not found here either."""
    normal = plain(text)
    return _without_contacts(normal) != normal


def has_private_details(text: str) -> bool:
    return bool(PRIVATE_WORDS.search(WORK_WORDS.sub(" ", plain(text))))


def shown(text: str) -> str:
    """A short text from a record as a page, a file or a next step may show it."""
    return HIDDEN if has_private_details(text) else clean(text)


def plain(text: str) -> str:
    """Wide letters become normal ones and invisible characters go, so that neither can hide a number."""
    normal = unicodedata.normalize("NFKC", text)
    return "".join(letter for letter in normal if unicodedata.category(letter) != "Cf")


def _without_contacts(normal: str) -> str:
    text = HANDLE.sub("[contact removed]", EMAIL.sub("[email removed]", normal))
    cleaned, position = [], 0
    for known in NO_PHONE.finditer(text):
        cleaned += [_without_phones(text[position : known.start()]), known[0]]
        position = known.end()
    return "".join([*cleaned, _without_phones(text[position:])])


def _without_phones(text: str) -> str:
    return CALLED.sub(
        lambda found: found[1] + _removed(found[0][len(found[1]) :]), PHONE.sub(_unless_a_list, text)
    )


def _unless_a_list(numbers: re.Match) -> str:
    return numbers[0] if SHORT_NUMBERS.fullmatch(numbers[0].lstrip("(")) else _removed(numbers[0])


def _removed(number: str) -> str:
    """A bracket that opens before the number and closes behind it stays."""
    return "([phone removed]" if number.startswith("(") and ")" not in number else "[phone removed]"
