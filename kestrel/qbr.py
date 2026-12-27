"""The quarterly review (QBR) of one client: its content, and the Excel file. The page shows the same tables.

There are two of them, in two files, so that our own view cannot be sent to a client by mistake.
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
from kestrel.schema import ClientView, QbrCustomer, QbrInternal, Table

WARNING = "Kestrel internal. Do not send to the client."
SAMPLE = "Our own sample layout. Kestrel's format replaces it."
WIDTHS = (36, 22, 20, 14)  # of the columns, in letters
INTERNAL_WIDTHS = (36, 64, 16, 16)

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


def sheets(review: QbrCustomer | QbrInternal) -> dict[str, list[Table]]:
    """All tables by the name of their sheet."""
    if isinstance(review, QbrInternal):
        return {"Internal": _internal_tables(review)} | sheets(review.customer)
    return {
        "Review": [_glance(review), _next_steps(review)],
        "Orders": [_orders(review)],
        "Deliveries": [_deliveries(review)],
        "Support cases": [_cases(review)],
    }


def file_name(review: QbrCustomer | QbrInternal) -> str:
    customer = review.customer if isinstance(review, QbrInternal) else review
    name = re.sub(r"[^\w ()-]+", " ", f"{customer.client} review {customer.quarter} {customer.as_of.year}")
    kind = "INTERNAL " if isinstance(review, QbrInternal) else ""
    return f"{kind}{' '.join(name.split())}.xlsx"


def workbook(review: QbrCustomer | QbrInternal) -> bytes:
    book = Workbook()
    book.remove(book.active)
    customer = review.customer if isinstance(review, QbrInternal) else review
    for name, tables in sheets(review).items():
        sheet = book.create_sheet(name)
        _set_up(sheet, INTERNAL_WIDTHS if name == "Internal" else WIDTHS)
        _write(sheet, 1, [f"Quarterly review: {customer.client}"], Font(bold=True, size=16, color=BLUE))
        prepared = f"Prepared by {customer.owner}, Kestrel Industrial Supplies, as of {_day(customer.as_of)}"
        _write(sheet, 2, [prepared])
        if name == "Internal":
            _write(sheet, 3, [WARNING], Font(bold=True, color=RED))
        row = 5
        for table in tables:
            row = _write_table(sheet, row, table) + 2
    _add_chart(book["Review"], book["Orders"], len(customer.orders))
    file = io.BytesIO()
    book.save(file)
    return file.getvalue()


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


def _deliveries(review: QbrCustomer) -> Table:
    made_up = any(delivery.origin == "synthetic" for delivery in review.deliveries)
    note = "These dates are made up for the demo." if made_up else ""
    return Table(
        title="Deliveries of this quarter",
        headings=("Promised for", "Delivered on", "Days late"),
        rows=[
            (one.promised_on, one.delivered_on or "Not delivered yet", one.days_late(review.as_of))
            for one in review.deliveries
        ],
        note=note if review.deliveries else "No deliveries in this quarter.",
    )


def _cases(review: QbrCustomer) -> Table:
    return Table(
        title="Support cases, open or closed in this quarter",
        headings=("Case", "Opened on", "Closed on", "Days open"),
        rows=[
            (
                case.subject,
                case.opened_on,
                case.closed_on or "Open",
                ((case.closed_on or review.as_of) - case.opened_on).days,
            )
            for case in review.cases
        ],
        note="" if review.cases else "No support cases.",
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
