"""Plain pages for documents that go to someone outside the business.

Each page is a clean sheet to print or to save as a PDF (the browser's print window does both, and
a phone can share the PDF by WhatsApp or email). It shows only what the other side needs: no
internal columns, no costs, no ledger entries. The sale's bill has its own view in apps/sales.

A document adds one small view: name the model, the permission comes from it, and say what goes
on the sheet.
"""

from dataclasses import dataclass, field
from decimal import Decimal

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.urls import reverse
from django.utils import timezone
from django.views.generic import DetailView

from .crud import money
from .formats import show_datetime


@dataclass
class PrintTable:
    headers: list[str]
    rows: list[list[str]] = field(default_factory=list)
    numeric_from: int = 1  # index of the first right-aligned (number) column


def price_text(value: Decimal) -> str:
    """A price as two decimals, or four when the price really has them (a cap at PKR 6.5025)."""
    two = value.quantize(Decimal("0.01"))
    return f"{two:,.2f}" if two == value else f"{value:,.4f}"


def person_name(user) -> str:
    return user.get_full_name() or user.get_username() if user else ""


class PrintDocumentView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    template_name = "documents/print.html"
    # The page to go back to (the document's own page) and what to call it.
    detail_url_name = ""
    back_label = ""
    heading = ""  # "Order to supplier", "Receipt"

    def get_permission_required(self):
        opts = self.model._meta
        return (f"{opts.app_label}.view_{opts.model_name}",)

    def number(self) -> str:
        raise NotImplementedError

    def details(self) -> list[tuple[str, str]]:
        """Who it is for and when, as label and value; blank values are left out."""
        return []

    def table(self) -> PrintTable | None:
        return None

    def totals(self) -> list[tuple[str, str, bool]]:
        """Label, amount, and whether the line is the one to stand out."""
        return []

    def notes(self) -> str:
        return ""

    def closing(self) -> str:
        return ""

    def signed_off(self) -> str:
        return ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update(
            {
                "doc_title": self.heading,
                "doc_number": self.number(),
                "back_url": reverse(self.detail_url_name, args=[self.object.pk]),
                "back_label": self.back_label,
                "details": [(label, value) for label, value in self.details() if value],
                "table": self.table(),
                "totals": [(label, money(value), strong) for label, value, strong in self.totals()],
                "notes": self.notes(),
                "closing": self.closing(),
                "signed_off": self.signed_off(),
                "printed_on": show_datetime(timezone.now()),
            }
        )
        return context
