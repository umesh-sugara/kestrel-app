"""The knowledge graph of one client: which record came from where, what it shows, and what that does to
the health. Every line is a link that the records and the saved scan already have. Nothing is guessed here.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import streamlit as st
from markupsafe import Markup

from kestrel import config
from kestrel.schema import Band, ClientView, SignalKind
from kestrel.ui import parts

HERE = Path(__file__).parent
PLATFORMS = SALESFORCE, QUOTING, OUTLOOK = "Salesforce", "Quoting tool", "Outlook"
CLIENT = "client"

# Per column: its heading, the left side, the width, and how many letters fit into a box.
COLUMNS = (
    ("Platform", 8, 132, 16),
    ("Records, joined by the client ID", 212, 380, 55),
    ("What they show", 664, 292, 41),
    ("Health of the client", 1028, 204, 26),
)
WIDTH, TOP = 1240, 40
BOX, STEP, GAP = 25, 31, 12  # height of a box, from one box to the next, extra room between two platforms


@dataclass(frozen=True)
class Box:
    name: str
    column: int
    kind: str  # its color
    label: str
    words: str  # what the page says after a click


@dataclass(frozen=True)
class Line:
    start: str
    end: str
    costs: bool = False  # it takes points or lowers the health


def show_client_graph(clients: list[ClientView]) -> None:
    """The user picks one of the own clients, and sees its graph."""
    if not clients:
        st.markdown("You have no clients yet.")
        return
    st.markdown(
        "Every record names its client. Each part of the score and each sign names the records it comes "
        "from. These links make the graph."
    )
    names = {client.account_id: client for client in clients}
    chosen = st.selectbox("Client", names, format_func=lambda account_id: names[account_id].name, width=360)
    client = names[chosen]
    if not client.result:
        st.info("There is no scan of this client yet, so the graph has only its records.")
    show_graph(client)
    st.caption(
        "Drawn from the links in the records and in the saved scan, each time the page opens. Code makes the "
        "links. AI has to name the record of each sign and copy its words. There is no graph database: "
        "nothing here needs one yet."
    )


def show_graph(client: ClientView) -> None:
    css, js = (HERE.joinpath(f"graph.{kind}").read_text(encoding="utf-8") for kind in ("css", "js"))
    graph = st.components.v2.component(
        "knowledge_graph",
        html='<p class="words" aria-live="polite"></p><div class="graph"></div>',
        css=css,
        js=js,
    )
    graph(key="knowledge_graph", data={"drawing": str(drawing(client))})


def drawing(client: ClientView) -> Markup:
    boxes, lines = _boxes_and_lines(client)
    places, height = _places(boxes, lines)
    costs = {line.start for line in lines if line.costs} | {CLIENT}
    return parts.html(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" role="group" '
        'aria-label="Knowledge graph of {name}" style="{style};--costs:{red}">{heads}{lines}{boxes}</svg>',
        width=WIDTH,
        height=height,
        name=client.name,
        style=parts.band_style(parts.band_of(client)),
        red=config.BAND_COLORS[Band.DANGER],
        heads=parts.join(
            parts.html('<text class="head" x="{}" y="18">{}</text>', left, heading)
            for heading, left, _, _ in COLUMNS
        ),
        lines=parts.join(_draw_line(line, places) for line in lines),
        boxes=parts.join(
            _draw_client(client, box, places)
            if box.name == CLIENT
            else _draw_box(box, places[box.name], box.name in costs)
            for box in boxes
        ),
    )


def _boxes_and_lines(client: ClientView) -> tuple[list[Box], list[Line]]:
    records = _records(client)
    findings, lines = _findings(client)
    used = dict.fromkeys(platform for platform, _ in records)
    platforms = [
        Box(
            name,
            0,
            _color(name),
            name,
            f"{name}: {parts.counted(sum(platform == name for platform, _ in records), 'record')} "
            "of this client.",
        )
        for name in used
    ]
    lines = [Line(platform, box.name) for platform, box in records] + lines
    boxes = [*platforms, *(box for _, box in records), *findings, _client_box(client)]
    drawn = {box.name for box in boxes}
    # An older scan can name a record that is no longer in the data.
    return boxes, [line for line in lines if {line.start, line.end} <= drawn]


def _color(platform: str) -> str:
    return platform.split()[0].lower()


def _records(client: ClientView) -> list[tuple[str, Box]]:
    """Every record of the client with the platform it comes from."""
    names = parts.record_names(client)
    said = {
        text.activity_id: " ".join(
            f"“{signal.quote}”" for signal in client.said if signal.source_id == text.activity_id
        )
        for text in client.logged
    }
    found: list[tuple[str, str, str, str]] = [
        (
            SALESFORCE,
            f"{client.account_id}_record",
            client.origin,
            f"{client.territory}, owner {client.owner}. {parts.renewal(client)}.",
        )
    ]
    found += [
        (
            SALESFORCE,
            deal.opportunity_id,
            deal.origin,
            f"{parts.money(deal.value_lakh)}, {deal.stage}, close date {parts.long_day(deal.close_on)}.",
        )
        for deal in client.open_deals
    ]
    found += [
        (SALESFORCE, case.case_id, case.origin, f"Opened on {parts.long_day(case.opened_on)}.")
        for case in client.cases
    ]
    for kind, platform in (("call", SALESFORCE), ("email", OUTLOOK)):
        for text in client.logged:
            if text.kind == kind:
                words = said[text.activity_id]
                nothing = "AI found nothing to report in it." if client.was_read else "AI has not read it."
                about = f"AI copied these words: {words}" if words else nothing
                logged = "Logged in Salesforce. " if platform == OUTLOOK else ""
                found.append((platform, text.activity_id, text.origin, logged + about))
    found += [
        (QUOTING, row.orders_id, row.origin, f"The quarter ended on {parts.long_day(row.ends_on)}.")
        for row in client.orders
    ]
    found += [(QUOTING, row.delivery_id, row.origin, "") for row in client.deliveries]
    names[f"{client.account_id}_record"] = f"Client record, {client.territory}, {client.owner}"
    return [
        (
            platform,
            Box(
                name,
                1,
                _color(platform),
                names[name],
                f"{names[name]}. {about} From: {config.ORIGIN_NAMES[origin].lower()}.".replace(".  ", ". "),
            ),
        )
        for platform, name, origin, about in found
    ]


def _findings(client: ClientView) -> tuple[list[Box], list[Line]]:
    """What code and AI made of the records: the parts of the score, the signs, and two plain facts."""
    boxes, lines = [], []

    def add(box: Box, records: Iterable[str], costs: bool = False, leads_on: bool = True) -> None:
        boxes.append(box)
        lines.extend(Line(record, box.name, costs) for record in records)
        if leads_on:
            lines.append(Line(box.name, CLIENT, costs))

    renewal = parts.renewal(client)
    words = (
        f"{renewal}. No points. When the health is good, a contract that ends soon can become the next step."
    )
    add(Box("contract", 2, "fact", renewal.split(",")[0], words), [f"{client.account_id}_record"])
    for part in client.score.parts if client.score else ():
        lost = part.out_of - part.points
        label = f"−{lost:.0f}: {part.reason}" if lost else part.reason
        words = (
            f"{config.PART_NAMES[part.name]}: {part.points:.0f} of {part.out_of} points. {part.reason}. "
            "Code works this out."
        ) + ("" if part.evidence_ids else " There is no record to link it to.")
        add(Box(part.name, 2, "code", label, words), part.evidence_ids, costs=lost > 0)
    signals = client.result.signals if client.result else ()
    for kind in dict.fromkeys(signal.kind for signal in signals):
        sources = dict.fromkeys(signal.source_id for signal in signals if signal.kind is kind)
        lowered = client.score.lowered_by in sources and kind in config.SERIOUS_SIGNALS
        label = config.SIGNAL_NAMES[kind]
        words = f"{label}. AI found this in {parts.counted(len(sources), 'record')}. {_effect(kind, lowered)}"
        is_order = kind is SignalKind.INSTRUCTION_TO_AI
        add(Box(kind, 2, "sign", label, words), sources, costs=lowered, leads_on=not is_order)
    if client.deliveries:
        late = sum(bool(row.days_late(client.as_of)) for row in client.deliveries)
        label = f"Late deliveries: {late} of {len(client.deliveries)}"
        words = f"{label}. No points. It helps to explain the health."
        add(Box("deliveries", 2, "fact", label, words), [row.delivery_id for row in client.deliveries])
    return boxes, lines


def _effect(kind: SignalKind, lowered: bool) -> str:
    if kind is SignalKind.INSTRUCTION_TO_AI:
        return "It was ignored, so no line goes on from here."
    if lowered:
        return "This is a serious sign. It lowered the health by one level."
    if kind in config.SERIOUS_SIGNALS:
        return "This is a serious sign, but the health was already at the lowest level."
    return "It gives no points. It helps to explain the health."


def _client_box(client: ClientView) -> Box:
    health = parts.band_name(parts.band_of(client))
    words = f"{client.name}. {health}, {_points(client)}."
    if client.score:
        points, out_of = (
            sum(getattr(part, name) for part in client.score.parts) for name in ("points", "out_of")
        )
        if client.score.points is not None and out_of != 100:
            words += f" That is {points:.0f} of {out_of} points, scaled to 100."
        words += f" Do next: {client.score.next_step}."
    return Box(CLIENT, 3, "health", client.name, words)


def _points(client: ClientView) -> str:
    points = client.score.points if client.score else None
    return "no score" if points is None else f"score {points} of 100"


def _places(boxes: list[Box], lines: list[Line]) -> tuple[dict[str, float], float]:
    """The middle of each box from the top. A finding stands near its records, so that few lines cross."""
    came_from = {line.end: line.start for line in lines if line.start in PLATFORMS}
    columns = [[box.name for box in boxes if box.column == number] for number in range(len(COLUMNS))]
    records, findings = columns[1], columns[2]
    breaks = sum(came_from[a] != came_from[b] for a, b in zip(records, records[1:], strict=False))
    height = max(len(records) * STEP + breaks * GAP, len(findings) * STEP, 6 * STEP)
    places, y = {}, TOP + (height - len(records) * STEP - breaks * GAP) / 2 + STEP / 2
    for number, name in enumerate(records):
        if number and came_from[name] != came_from[records[number - 1]]:
            y += GAP
        places[name] = y
        y += STEP

    def middle(names: list[str]) -> float:
        return sum(places[name] for name in names) / len(names) if names else 0

    for platform in columns[0]:
        places[platform] = middle([line.end for line in lines if line.start == platform])
    findings.sort(key=lambda name: middle([line.start for line in lines if line.end == name]))
    room = height / len(findings)
    places |= {name: TOP + room * (number + 0.5) for number, name in enumerate(findings)}
    places[CLIENT] = TOP + height / 2
    return places, TOP + height + 8


def _draw_line(line: Line, places: dict[str, float]) -> Markup:
    column = 0 if line.start in PLATFORMS else 2 if line.end == CLIENT else 1
    left = COLUMNS[column][1] + COLUMNS[column][2]
    right = COLUMNS[column + 1][1]
    middle = (left + right) / 2
    y1, y2 = places[line.start], places[line.end]
    return parts.html(
        '<path class="{kind}" data-from="{start}" data-to="{end}" '
        'd="M{left},{y1:.1f} C{middle:.1f},{y1:.1f} {middle:.1f},{y2:.1f} {right},{y2:.1f}"/>',
        kind="line costs" if line.costs else "line",
        start=line.start,
        end=line.end,
        left=left,
        middle=middle,
        right=right,
        y1=y1,
        y2=y2,
    )


def _draw_box(box: Box, y: float, costs: bool) -> Markup:
    _, left, width, letters = COLUMNS[box.column]
    return parts.html(
        '<g class="box {kind}{costs}" data-box="{name}" data-words="{words}">'
        '<rect x="{left}" y="{top:.1f}" width="{width}" height="{height}" rx="3"/>'
        '<text x="{text}" y="{base:.1f}">{label}</text></g>',
        kind=box.kind,
        costs=" costs" if costs else "",
        name=box.name,
        words=box.words,
        left=left,
        top=y - BOX / 2,
        width=width,
        height=BOX,
        text=left + 10,
        base=y + 4.5,
        label=_cut(box.label, letters),
    )


def _draw_client(client: ClientView, box: Box, places: dict[str, float]) -> Markup:
    _, left, width, letters = COLUMNS[box.column]
    y = places[CLIENT]
    return parts.html(
        '<g class="box health" data-box="{name}" data-words="{words}">'
        '<rect x="{left}" y="{top:.1f}" width="{width}" height="92" rx="3"/>'
        '<text class="name" x="{text}" y="{one:.1f}">{label}</text>'
        '<text class="band" x="{text}" y="{two:.1f}">{band}</text>'
        '<text x="{text}" y="{three:.1f}">{points}</text></g>',
        name=box.name,
        words=box.words,
        left=left,
        top=y - 46,
        width=width,
        text=left + 12,
        one=y - 21,
        two=y + 7,
        three=y + 30,
        label=_cut(box.label, letters),
        band=parts.band_name(parts.band_of(client)),
        points=_points(client).capitalize(),
    )


def _cut(text: str, letters: int) -> str:
    return text if len(text) <= letters else f"{text[: letters - 1].rstrip()}…"
