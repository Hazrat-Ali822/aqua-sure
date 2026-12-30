"""Read-only detail pages and state-changing actions for posted business documents.

Actions (approve, cancel, reverse) are POST-only, permission-checked on the server, and call a
service function that enforces the business rules inside a transaction.
"""

from dataclasses import dataclass, field

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import View
from django.views.generic import DetailView

REASON_MAX_LENGTH = 500


@dataclass
class Action:
    label: str
    url: str
    method: str = "post"
    style: str = "primary"
    needs_reason: bool = False
    reason_label: str = "Reason"


# How far along a step is: finished, the one to do now, or still to come.
STEP_DONE, STEP_NOW, STEP_LATER = "done", "now", "later"


@dataclass
class Step:
    label: str
    state: str = STEP_LATER


@dataclass
class InlineForm:
    """A form shown on the document page itself, posting to the screen that does the work."""

    title: str
    intro: str
    form: object
    action_url: str
    template: str  # partial that draws the form's fields
    submit_label: str
    css_id: str = ""


def next_url(request) -> str:
    """The page to return to after a save, only if it is a page of this site."""
    url = request.POST.get("next") or request.GET.get("next") or ""
    allowed = url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    )
    return url if url.startswith("/") and allowed else ""


@dataclass
class Section:
    title: str
    headers: list[str]
    rows: list[list] = field(default_factory=list)
    empty: str = "Nothing to show."
    footer: list | None = None
    numeric_from: int | None = None  # index of the first right-aligned (numeric) column
    note: str = ""  # optional plain-text line shown under the table


class DocumentDetailView(LoginRequiredMixin, PermissionRequiredMixin, DetailView):
    template_name = "documents/detail.html"
    nav_key = ""
    list_url_name = ""
    # Breadcrumb text; defaults to the model's plural name.
    list_label = ""

    def get_permission_required(self):
        opts = self.model._meta
        return (f"{opts.app_label}.view_{opts.model_name}",)

    def document_fields(self) -> list[tuple[str, object]]:
        return []

    def document_sections(self) -> list[Section]:
        return []

    def document_actions(self) -> list[Action]:
        return []

    def status(self) -> tuple[str, str]:
        """(label, tone) where tone is ok, warn, muted or danger."""
        return "", "muted"

    def flow_steps(self) -> list[Step]:
        """The steps of this document's job, shown as a bar; empty for none."""
        return []

    def next_step(self) -> str:
        """One plain sentence on what to do next; empty for none."""
        return ""

    def inline_forms(self) -> list[InlineForm]:
        """Forms to fill in on this page instead of on another screen; empty for none."""
        return []

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        status_label, status_tone = self.status()
        context.update(
            {
                "nav_key": self.nav_key,
                "list_url": reverse(self.list_url_name),
                "verbose_name_plural": self.list_label or self.model._meta.verbose_name_plural,
                "heading": str(self.object),
                "status_label": status_label,
                "status_tone": status_tone,
                "fields": self.document_fields(),
                "sections": self.document_sections(),
                "actions": self.document_actions(),
                "flow_steps": self.flow_steps(),
                "next_step": self.next_step(),
                "inline_forms": self.inline_forms(),
                "return_to": self.request.path,
            }
        )
        return context


class DocumentActionView(LoginRequiredMixin, PermissionRequiredMixin, View):
    """POST-only action on one document. Subclasses implement ``perform``."""

    http_method_names = ["post"]
    model = None
    permission_required = ""
    errors: tuple[type[Exception], ...] = ()
    success_message = ""
    detail_url_name = ""

    def post(self, request, pk):
        document = get_object_or_404(self.model, pk=pk)
        reason = request.POST.get("reason", "").strip()[:REASON_MAX_LENGTH]
        try:
            result = self.perform(document, reason)
        except self.errors as exc:
            messages.error(request, str(exc))
            return HttpResponseRedirect(reverse(self.detail_url_name, args=[document.pk]))
        messages.success(request, self.success_message.format(document=result or document))
        return HttpResponseRedirect(self.success_url(result or document))

    def perform(self, document, reason: str):
        raise NotImplementedError

    def success_url(self, document) -> str:
        return reverse(self.detail_url_name, args=[document.pk])


def link(text: str, url: str) -> dict:
    """A cell or field value that the detail template renders as a link."""
    return {"text": text, "url": url}


@dataclass
class Table:
    """One line table on a posting form: info cells followed by input fields per row."""

    title: str
    headers: list[str]
    rows: list[dict] = field(default_factory=list)
    empty: str = "Nothing to enter."
    hint: str = ""


def table_row(label, cells=(), inputs=()) -> dict:
    return {"label": label, "cells": list(cells), "inputs": list(inputs)}
