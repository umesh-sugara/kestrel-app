"""The reports: their content, and their Excel files. The page shows the same tables.

For a client: the quarterly review (QBR) and the delivery performance report. For us: the internal review
and one file with all clients. They are separate files, so that our own view cannot reach a client by mistake.
"""

import io
import re
from datetime import date, timedelta

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from kestrel import access, config
from kestrel.followups import follow_ups
from kestrel.schema import (
    AllClients,
    ClientView,
    Delivery,
    DeliveryQuarter,
    DeliveryReport,
    QbrCustomer,
    QbrInternal,
    Table,
)

type Review = QbrCustomer | QbrInternal | DeliveryReport | AllClients

WARNING = "Kestrel internal. Do not send to the client."
SAMPLE = "Our own sample layout. Kestrel's format replaces it."
WIDTHS = (36, 22, 20, 14, 18)  # of the columns, in letters
INTERNAL_WIDTHS = {  # by sheet; only these sheets have our own view
    "Internal": (36, 64, 16, 16),
    "Clients": (28, 12, 16, 12, 16, 16, 12, 18, 60),
    "Follow-ups": (28, 12, 14, 60, 64),
    "Open deals": (28, 12, 32, 16, 18, 16, 12),
}

BLUE, GRAY, RED = "1F4A6B", "5B6B79", "C4161C"
LINE = Border(bottom=Side(style="thin", color="CDD7DF"))


def for_client(user_id: str, account_id: str) -> QbrCustomer:
    return _customer(access.open_client(user_id, account_id))


def for_us(user_id: str, account_id: str) -> QbrInternal:
    client = access.open_client(user_id, account_id)
    result = client.result
    return QbrInternal(
        customer=_customer(client),
        score=client.score,
        was_read=client.was_read,
        said=client.said,
        points=result.brief.points if result and result.brief else (),
        open_deals=client.open_deals,
    )


def for_deliveries(user_id: str, account_id: str) -> DeliveryReport:
    client = access.open_client(user_id, account_id)
    asked = [case.opened_on for case in client.open_cases if config.REPORT_REQUEST in case.subject.lower()]
    return DeliveryReport(
        client=client.name,
        owner=client.owner,
        as_of=client.as_of,
        quarters=_delivery_quarters(client),
        late_cases=[case for case in client.cases if config.LATE_DELIVERY in case.subject.lower()],
        asked_on=min(asked, default=None),
    )


def for_all(user_id: str) -> AllClients:
    clients = access.list_clients(user_id)
    as_of = clients[0].as_of if clients else config.DATA_AS_OF
    return AllClients(owner=access.user(user_id).name, as_of=as_of, clients=clients)


def sheets(review: Review) -> dict[str, list[Table]]:
    """All tables by the name of their sheet."""
    match review:
        case QbrInternal():
            return {"Internal": _internal_tables(review)} | sheets(review.customer)
        case QbrCustomer():
            return {
                "Review": [_glance(review), _next_steps(review)],
                "Orders": [_orders(review)],
                "Deliveries": [_deliveries(review)],
                "Support cases": [_cases("Support cases, open or closed in this quarter", review)],
            }
        case DeliveryReport():
            return {
                "Performance": [
                    _punctuality(review),
                    _by_quarter(review),
                    _cases("Your cases about late deliveries", review),
                ],
                "Deliveries": [_deliveries(review)],
            }
        case AllClients():
            return {
                "Clients": [_all_clients(review)],
                "Follow-ups": [_all_follow_ups(review)],
                "Open deals": [_all_deals(review)],
            }


def headline(review: Review) -> str:
    match review:
        case QbrInternal():
            return headline(review.customer)
        case QbrCustomer():
            return f"Quarterly review: {review.client}"
        case DeliveryReport():
            return f"Delivery performance: {review.client}"
        case AllClients():
            return f"All clients of {review.owner}"


def file_name(review: Review) -> str:
    facts = _facts(review)
    match facts:
        case QbrCustomer():
            name = f"{facts.client} review {facts.quarter} {facts.as_of.year}"
        case DeliveryReport():
            name = f"{facts.client} delivery performance {_day(facts.as_of)}"
        case AllClients():
            name = f"{headline(facts)} {_day(facts.as_of)}"
    kind = "INTERNAL " if isinstance(review, QbrInternal | AllClients) else ""
    return f"{kind}{' '.join(re.sub(r'[^\w ()-]+', ' ', name).split())}.xlsx"


def workbook(review: Review) -> bytes:
    book = Workbook()
    book.remove(book.active)
    facts = _facts(review)
    for name, tables in sheets(review).items():
        sheet = book.create_sheet(name)
        _set_up(sheet, INTERNAL_WIDTHS.get(name, WIDTHS))
        _write(sheet, 1, [headline(review)], Font(bold=True, size=16, color=BLUE))
        by = f"Prepared by {facts.owner}, Kestrel Industrial Supplies"
        _write(sheet, 2, [f"{by}, as of {_day(facts.as_of)}"])
        if name in INTERNAL_WIDTHS:
            _write(sheet, 3, [WARNING], Font(bold=True, color=RED))
        row = 5
        for table in tables:
            row = _write_table(sheet, row, table) + 2
    if isinstance(facts, QbrCustomer):
        _add_chart(book["Review"], book["Orders"], len(facts.orders))
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


def _facts(review: Review) -> QbrCustomer | DeliveryReport | AllClients:
    return review.customer if isinstance(review, QbrInternal) else review


# --- What is in the review ---


def _customer(client: ClientView) -> QbrCustomer:
    """The last quarter that has orders. It starts when the one before it ends."""
    orders = client.orders[-config.QUARTERS_SHOWN :]
    before = orders[-2].ends_on if len(orders) > 1 else client.as_of - timedelta(days=config.QUARTER_DAYS)
    deliveries = [delivery for delivery in client.deliveries if delivery.promised_on > before]
    cases = [case for case in client.cases if case.closed_on is None or case.closed_on > before]
    return QbrCustomer(
        client=client.name,
        owner=client.owner,
        quarter=orders[-1].quarter if orders else "",
        as_of=client.as_of,
        renewal_on=client.renewal_on,
        orders=orders,
        deliveries=deliveries,
        cases=cases,
        next_steps=_what_we_do(client, deliveries),
    )


def _delivery_quarters(client: ClientView) -> list[DeliveryQuarter]:
    """The same quarters as in the orders, and what was promised after the last of them."""
    ends = [(quarter.quarter, quarter.ends_on) for quarter in client.orders[-config.QUARTERS_SHOWN :]]
    if not ends:
        return [DeliveryQuarter(name="All", deliveries=client.deliveries)]
    start = ends[0][1] - timedelta(days=config.QUARTER_DAYS)
    quarters = []
    for name, end in [*ends, (f"After {ends[-1][0]}", date.max)]:
        within = [delivery for delivery in client.deliveries if start < delivery.promised_on <= end]
        quarters.append(DeliveryQuarter(name=name, deliveries=within))
        start = end
    return quarters if quarters[-1].deliveries else quarters[:-1]


def _what_we_do(client: ClientView, deliveries: list) -> list[str]:
    """Written for the client to read, so without any judgement or promise."""
    steps = []
    late = sum(delivery.days_late(client.as_of) > 0 for delivery in deliveries)
    if late:
        steps.append(
            f"Go through the {_count(late, 'late delivery', 'late deliveries')} of this quarter with you"
        )
    if client.open_cases:
        count = _count(len(client.open_cases), "open support case", "open support cases")
        steps.append(f"Give you an answer on the {count}, the oldest first")
    steps.append("Plan the next quarter with you")
    if (client.renewal_on - client.as_of).days <= config.RENEWAL_SOON_DAYS:
        steps.append(f"Talk about the contract, which ends on {_day(client.renewal_on)}")
    return steps


def _day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def _count(number: int, one: str, more: str) -> str:
    return f"{number} {one if number == 1 else more}"


# --- The tables ---


def _glance(review: QbrCustomer) -> Table:
    rows = []
    if review.orders:
        rows.append(("Orders, ₹ lakh", review.orders[-1].value_lakh))
    if len(review.orders) > 1:
        rows.append(("Orders in the quarter before, ₹ lakh", review.orders[-2].value_lakh))
    if review.deliveries:
        on_time = sum(delivery.days_late(review.as_of) == 0 for delivery in review.deliveries)
        rows.append(("Deliveries on time", f"{on_time} of {len(review.deliveries)}"))
    rows.append(("Open support cases", sum(case.closed_on is None for case in review.cases)))
    rows.append(("Contract ends on", review.renewal_on))
    return Table(title="The quarter in numbers", headings=("", review.quarter), rows=rows, note=SAMPLE)


def _next_steps(review: QbrCustomer) -> Table:
    rows = [(step,) for step in review.next_steps]
    return Table(title="What we do next", headings=(), rows=rows)


def _orders(review: QbrCustomer) -> Table:
    return Table(
        title="Orders per quarter",
        headings=("Quarter", "Ends on", "Orders, ₹ lakh"),
        rows=[(quarter.quarter, quarter.ends_on, quarter.value_lakh) for quarter in review.orders],
        note="" if review.orders else "No orders yet.",
    )


def _promised(review: QbrCustomer | DeliveryReport) -> list[Delivery]:
    if isinstance(review, QbrCustomer):
        return list(review.deliveries)
    return [delivery for quarter in review.quarters for delivery in quarter.deliveries]


def _deliveries(review: QbrCustomer | DeliveryReport) -> Table:
    deliveries = _promised(review)
    made_up = any(delivery.origin == "synthetic" for delivery in deliveries)
    note = "These dates are made up for the demo." if made_up else ""
    this_quarter = isinstance(review, QbrCustomer)
    return Table(
        title="Deliveries of this quarter" if this_quarter else "All deliveries, the oldest first",
        headings=("Promised for", "Delivered on", "Days late"),
        rows=[
            (one.promised_on, one.delivered_on or "Not delivered yet", one.days_late(review.as_of))
            for one in deliveries
        ],
        note=note if deliveries else f"No deliveries in this {'quarter' if this_quarter else 'time'}.",
    )


def _punctuality(review: DeliveryReport) -> Table:
    delays = [delivery.days_late(review.as_of) for delivery in _promised(review)]
    late = [days for days in delays if days]
    rows = [
        ("Deliveries", len(delays)),
        ("On time", f"{len(delays) - len(late)} of {len(delays)}"),
        ("Late", len(late)),
    ]
    if late:
        rows.append(("Days late on average, when late", round(sum(late) / len(late))))
        rows.append(("Longest delay in days", max(late)))
    return Table(title="Delivery performance", headings=("", "Result"), rows=rows, note=SAMPLE)


def _by_quarter(review: DeliveryReport) -> Table:
    rows = []
    for quarter in review.quarters:
        delays = [delivery.days_late(review.as_of) for delivery in quarter.deliveries]
        late = sum(days > 0 for days in delays)
        rows.append((quarter.name, len(delays), len(delays) - late, late, max(delays, default=0)))
    return Table(
        title="Quarter by quarter",
        headings=("Quarter", "Deliveries", "On time", "Late", "Longest delay in days"),
        rows=rows,
        note="A delivery counts in the quarter it was promised for.",
    )


def _all_clients(review: AllClients) -> Table:
    rows = []
    for client in review.clients:
        score = client.score
        change = score.order_change if score else None
        rows.append(
            (
                client.name,
                client.owner,
                config.BAND_NAMES[score.band] if score else "Not scored",
                score.points if score and score.points is not None else "No score",
                client.orders[-1].value_lakh if client.orders else "None",
                "Not known" if change is None else f"{change:+.0%}",
                len(client.open_cases),
                client.renewal_on,
                score.next_step if score else "",
            )
        )
    return Table(
        title="Clients, the most urgent first",
        headings=(
            "Client",
            "Owner",
            "Health",
            "Score of 100",
            "Orders in the last quarter, ₹ lakh",
            "Against the own average",
            "Open cases",
            "Contract ends on",
            "Do next",
        ),
        rows=rows,
        note="" if rows else "No clients.",
    )


def _all_follow_ups(review: AllClients) -> Table:
    return Table(
        title="Follow-ups of every client",
        headings=("Client", "Owner", "When", "What to do", "Why"),
        rows=[
            (client.name, client.owner, config.DUE_NAMES[point.due], point.what, point.why)
            for client in review.clients
            for point in follow_ups(client)
        ],
        note="" if review.clients else "No clients.",
    )


def _all_deals(review: AllClients) -> Table:
    """The list that a manager goes through before a forecast call."""
    found = [(client, deal) for client in review.clients for deal in client.open_deals]
    found.sort(key=lambda pair: pair[1].close_on)
    late = [deal.value_lakh for _, deal in found if deal.close_on < review.as_of]
    total = sum(deal.value_lakh for _, deal in found)
    note = (
        f"{len(late)} of {_count(len(found), 'open deal has', 'open deals have')} a close date in the past, "
        f"₹{sum(late):,.0f} lakh of ₹{total:,.0f} lakh. No forecast can be right before these dates are."
    )
    return Table(
        title="Open deals, close dates in the past first",
        headings=("Client", "Owner", "Deal", "Stage", "Close date", "Days in the past", "₹ lakh"),
        rows=[
            (
                client.name,
                client.owner,
                deal.name,
                deal.stage,
                deal.close_on,
                max(0, (review.as_of - deal.close_on).days),
                deal.value_lakh,
            )
            for client, deal in found
        ],
        note=(note if late else "No close date is in the past.") if found else "No open deals.",
    )


def _cases(title: str, review: QbrCustomer | DeliveryReport) -> Table:
    cases = review.cases if isinstance(review, QbrCustomer) else review.late_cases
    return Table(
        title=title,
        headings=("Case", "Opened on", "Closed on", "Days open"),
        rows=[
            (
                case.subject,
                case.opened_on,
                case.closed_on or "Open",
                ((case.closed_on or review.as_of) - case.opened_on).days,
            )
            for case in cases
        ],
        note="" if cases else "No support cases.",
    )


def _internal_tables(review: QbrInternal) -> list[Table]:
    score = review.score
    health = [("Health", config.BAND_NAMES[score.band] if score else "Not scored")]
    if score:
        health.append(("Score of 100", "No score" if score.points is None else score.points))
        health += [
            (f"{config.PART_NAMES[part.name]}, {part.points:.0f} of {part.out_of} points", part.reason)
            for part in score.parts
        ]
        health += [("Not known", missing) for missing in score.missing]
        health.append(("Do next", score.next_step))
    said = [
        (config.SIGNAL_NAMES[one.kind], one.quote, config.SOURCE_NAMES[one.source_kind], one.seen_on)
        for one in review.said
    ]
    nothing_said = (
        "AI read all notes, emails and cases and found nothing to report."
        if review.was_read
        else "AI did not read the notes, emails and cases in this scan."
    )
    return [
        Table(title="Health", headings=(), rows=health),
        Table(
            title="What was said",
            headings=("What", "Words", "Where", "On"),
            rows=said,
            note="" if said else nothing_said,
        ),
        Table(
            title="Summary",
            headings=("About", "Point"),
            rows=[(config.SECTION_NAMES[point.section], point.text) for point in review.points],
            note="Written by AI. The records behind each point are on the page of the client."
            if review.points
            else "There is no AI summary in this scan.",
        ),
        Table(
            title="Open deals",
            headings=("Deal", "Stage", "Closes on", "₹ lakh"),
            rows=[(deal.name, deal.stage, deal.close_on, deal.value_lakh) for deal in review.open_deals],
            note="" if review.open_deals else "No open deal.",
        ),
    ]


# --- The Excel file ---


def _set_up(sheet: Worksheet, widths: tuple[int, ...]) -> None:
    sheet.sheet_view.showGridLines = False
    for number, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(number)].width = width
    sheet.page_setup.orientation = "landscape"
    sheet.page_setup.fitToHeight = 0
    sheet.sheet_properties.pageSetUpPr.fitToPage = True


def _write(sheet: Worksheet, row: int, values: list | tuple, font: Font | None = None) -> None:
    """A text that stands alone in its row runs over the empty cells beside it. Others wrap in their cell."""
    for column, value in enumerate(values, start=1):
        is_text = isinstance(value, str)
        cell = sheet.cell(row, column, ILLEGAL_CHARACTERS_RE.sub("", value) if is_text else value)
        if is_text:
            cell.data_type = "s"  # otherwise a text that starts with "=" would run as a formula
        elif isinstance(value, date):
            cell.number_format = "d mmm yyyy"
        cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=len(values) > 1)
        if font:
            cell.font = font


def _write_table(sheet: Worksheet, row: int, table: Table) -> int:
    """Returns the last row it used."""
    _write(sheet, row, [table.title], Font(bold=True, size=13, color=BLUE))
    if table.headings and table.rows:
        row += 1
        _write(sheet, row, table.headings, Font(bold=True, color="FFFFFF"))
        for cell in sheet[row][: len(table.headings)]:
            cell.fill = PatternFill("solid", start_color=BLUE)
    for values in table.rows:
        row += 1
        _write(sheet, row, values)
        for cell in sheet[row][: len(values) if len(values) > 1 else 0]:
            cell.border = LINE
    if table.note:
        row += 1
        _write(sheet, row, [table.note], Font(italic=True, color=GRAY))
    return row


def _add_chart(sheet: Worksheet, orders: Worksheet, count: int) -> None:
    if not count:
        return
    first = 7  # under the title of the table and its headings
    chart = BarChart()
    chart.title, chart.legend, chart.gapWidth = "Orders per quarter, ₹ lakh", None, 60
    chart.add_data(Reference(orders, min_col=3, min_row=first, max_row=first + count - 1))
    chart.set_categories(Reference(orders, min_col=1, min_row=first, max_row=first + count - 1))
    chart.series[0].graphicalProperties.solidFill = BLUE
    chart.title.overlay = False
    # Everything that is not switched off here is shown by Excel, such as "Series1".
    chart.dataLabels = DataLabelList(
        showVal=True, showSerName=False, showCatName=False, showLegendKey=False, showPercent=False
    )
    chart.x_axis.delete, chart.y_axis.delete = False, True
    chart.y_axis.majorGridlines = None
    chart.width, chart.height = 14, 7.5
    sheet.add_chart(chart, "D5")
