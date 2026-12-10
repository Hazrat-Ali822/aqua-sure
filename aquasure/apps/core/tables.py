"""Tables shown as an HTML page or downloaded as CSV (reports, audit log)."""

import csv
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from django.http import HttpResponse
from django.utils import timezone

from apps.core.crud import quantity
from apps.core.formats import show_date

# Spreadsheet programs run cells starting with these as formulas (CSV injection).
FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


@dataclass(frozen=True)
class Col:
    label: str
    # text, money, qty, pct, int or date
    kind: str = "text"

    @property
    def numeric(self) -> bool:
        return self.kind in {"money", "qty", "pct", "int"}


@dataclass
class Table:
    title: str
    columns: list[Col]
    rows: list[list] = field(default_factory=list)
    footer: list | None = None
    empty: str = "Nothing to show for these filters."


@dataclass
class Report:
    tables: list[Table] = field(default_factory=list)
    summary: list[tuple[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def link(text: str, url: str) -> dict:
    return {"text": text, "url": url}


def display(value, kind: str) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, dict):
        return value["text"]
    if kind == "money":
        return f"{value:,.2f}"
    if kind == "qty":
        return quantity(value)
    if kind == "pct":
        return f"{value:.1f}%"
    if kind == "date" and isinstance(value, date):
        return show_date(value)
    return str(value)


def html_rows(table: Table) -> dict:
    """The table with each cell as {text, url, num} for the template."""

    def cells(values):
        return [
            {
                "text": display(value, column.kind),
                "url": value.get("url") if isinstance(value, dict) else "",
                "num": column.numeric,
            }
            for value, column in zip(values, table.columns, strict=True)
        ]

    return {
        "title": table.title,
        "headers": [{"label": column.label, "num": column.numeric} for column in table.columns],
        "rows": [cells(row) for row in table.rows],
        "footer": cells(table.footer) if table.footer else None,
        "empty": table.empty,
    }


def csv_value(value, kind: str) -> str:
    if value is None:
        return ""
    if isinstance(value, dict):
        value = value["text"]
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    if kind not in {"money", "qty", "pct", "int"} and text.startswith(FORMULA_PREFIXES):
        return "'" + text
    return text


def csv_response(slug: str, report: Report) -> HttpResponse:
    """All tables of the report, one after another, with a blank line between them."""
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    filename = f"{slug}-{timezone.localdate():%Y-%m-%d}.csv"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("﻿")  # lets spreadsheet programs read UTF-8 names correctly
    writer = csv.writer(response)
    for index, table in enumerate(report.tables):
        if index:
            writer.writerow([])
        if len(report.tables) > 1:
            writer.writerow([table.title])
        writer.writerow([column.label for column in table.columns])
        for row in table.rows:
            writer.writerow(
                [csv_value(value, column.kind) for value, column in zip(row, table.columns, strict=True)]
            )
        if table.footer:
            writer.writerow(
                [
                    csv_value(value, column.kind)
                    for value, column in zip(table.footer, table.columns, strict=True)
                ]
            )
    return response
