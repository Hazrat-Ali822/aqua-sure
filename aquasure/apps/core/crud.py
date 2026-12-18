"""Generic, permission-checked list/create/edit views for master-data records.

Records are never deleted from these screens; they are deactivated so history and
references stay intact. Every create and edit is written to the audit log.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.core.exceptions import ObjectDoesNotExist
from django.db import IntegrityError, models, transaction
from django.db.models import Q
from django.http import HttpResponseRedirect
from django.urls import NoReverseMatch, reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.generic import CreateView, ListView, UpdateView

from apps.audit.models import AuditEvent
from apps.audit.services import record_event
from apps.core.formats import show_date, show_datetime
from apps.core.periods import PeriodForm, period_context
from apps.core.suggestions import standard_and_used

SEARCH_MAX_LENGTH = 100
CONFLICT_MESSAGE = (
    "This record conflicts with a change saved at the same time. Review the values and try again."
)


def money(value) -> str:
    return "" if value is None else f"PKR {value:,.2f}"


def quantity(value) -> str:
    if value is None:
        return ""
    text = f"{value:,.3f}".rstrip("0").rstrip(".")
    return text or "0"


def display_value(value) -> str:
    if value is None or value == "":
        return "—"
    if isinstance(value, bool):
        return "Yes" if value else "No"
    if isinstance(value, Decimal):
        return quantity(value)
    if isinstance(value, date):
        # datetime is a kind of date, so it is checked inside.
        return show_datetime(value) if hasattr(value, "hour") else show_date(value)
    return str(value)


@dataclass(frozen=True)
class Column:
    label: str
    accessor: str | Callable
    formatter: Callable | None = None

    def value(self, obj) -> str:
        if callable(self.accessor):
            raw = self.accessor(obj)
        else:
            raw = obj
            for part in self.accessor.split("."):
                raw = getattr(raw, part, None) if raw is not None else None
            if callable(raw):
                raw = raw()
        if self.formatter is not None and raw is not None:
            return self.formatter(raw)
        return display_value(raw)


@dataclass(frozen=True)
class ListFilter:
    """A select filter on the list page. ``lookups`` maps each option value to a Q object."""

    name: str
    label: str
    options: tuple[tuple[str, str], ...]
    lookups: dict = field(default_factory=dict)
    default: str = ""

    def selected(self, params) -> str:
        value = params.get(self.name, self.default)
        valid = {option for option, _ in self.options}
        return value if value in valid else self.default

    def apply(self, queryset, params):
        condition = self.lookups.get(self.selected(params))
        return queryset.filter(condition) if condition is not None else queryset


ACTIVE_FILTER = ListFilter(
    name="status",
    label="Status",
    options=(("active", "Active"), ("inactive", "Inactive"), ("all", "All")),
    lookups={"active": Q(active=True), "inactive": Q(active=False)},
    default="active",
)


class RecordViewMixin:
    model: type[models.Model]
    nav_key = ""
    url_namespace = ""
    url_prefix = ""

    def permission_name(self, action: str) -> str:
        opts = self.model._meta
        return f"{opts.app_label}.{action}_{opts.model_name}"

    def url_name(self, suffix: str) -> str:
        return f"{self.url_namespace}:{self.url_prefix}_{suffix}"

    def base_context(self) -> dict:
        opts = self.model._meta
        return {
            "nav_key": self.nav_key,
            "verbose_name": opts.verbose_name,
            "verbose_name_plural": opts.verbose_name_plural,
            "list_url": reverse(self.url_name("list")),
        }


def back_link_context(user, back_link):
    """The "back to" link for the top bar, or None when the user may not open that page."""
    if not back_link:
        return None
    label, url_name, permission = back_link
    if not user.has_perm(permission):
        return None
    return {"label": label, "url": reverse(url_name)}


class RecordListView(LoginRequiredMixin, PermissionRequiredMixin, RecordViewMixin, ListView):
    template_name = "masterdata/list.html"
    paginate_by = 50
    title = ""
    description = ""
    columns: tuple[Column, ...] = ()
    search_fields: tuple[str, ...] = ()
    select_related: tuple[str, ...] = ()
    filters: tuple[ListFilter, ...] = ()
    # (label, url name, permission) shown as header buttons, e.g. links to lookup tables.
    related_links: tuple[tuple[str, str, str], ...] = ()
    # (label, url name, permission) of the page this one was opened from; shown as a back link.
    back_link: tuple[str, str, str] | None = None
    # Documents (orders, batches, movements) open a detail page instead of an edit form.
    row_opens_detail = False
    # False where records are created from another screen (receipts from an order).
    create_allowed = True
    add_label = ""
    # What an empty list says it has none of ("" uses the page title).
    empty_name = ""
    # The date a list can be narrowed by ("" for records that have none, like products or stock in hand).
    # For a record that covers a span, such as a month of salaries, date_field is its last day and
    # date_until_field its first, so any chosen date inside the month shows it.
    date_field = ""
    date_until_field = ""

    def get_permission_required(self):
        return (self.permission_name("view"),)

    def search_query(self) -> str:
        return self.request.GET.get("q", "").strip()[:SEARCH_MAX_LENGTH]

    def base_queryset(self):
        """Override to add annotations that columns and filters use."""
        return self.model._default_manager.all()

    def get_queryset(self):
        queryset = self.base_queryset()
        if self.select_related:
            queryset = queryset.select_related(*self.select_related)
        query = self.search_query()
        if query and self.search_fields:
            condition = Q()
            for name in self.search_fields:
                condition |= Q(**{f"{name}__icontains": query})
            queryset = queryset.filter(condition)
        for list_filter in self.filters:
            queryset = list_filter.apply(queryset, self.request.GET)
        if self.date_field:
            start, end = PeriodForm(self.request.GET).dates()
            if start:
                queryset = queryset.filter(**{f"{self.date_field}__gte": start})
            if end:
                queryset = queryset.filter(**{f"{self.date_until_field or self.date_field}__lte": end})
        return queryset

    def row_link(self, obj, can_change: bool) -> tuple[str, str]:
        """(label, url) for the link at the end of each row; documents open their detail page."""
        if self.row_opens_detail:
            return "Open", reverse(self.url_name("detail"), args=[obj.pk])
        if can_change:
            return "Edit", reverse(self.url_name("update"), args=[obj.pk])
        return "", ""

    def row_action(self, obj) -> tuple[str, str]:
        """(label, url) for the next thing to do with a row, shown as a button before its link."""
        return "", ""

    def has_page(self, suffix: str) -> bool:
        """Whether this list's records have a page of that kind (some, like stock balances, have
        no edit page). A superuser holds every permission, so the permission alone is not enough."""
        try:
            reverse(self.url_name(suffix), args=[1] if suffix != "create" else [])
        except NoReverseMatch:
            return False
        return True

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        can_change = user.has_perm(self.permission_name("change")) and self.has_page("update")
        can_add = (
            user.has_perm(self.permission_name("add")) and self.create_allowed and self.has_page("create")
        )
        rows = []
        labels = [column.label for column in self.columns]
        for obj in context["object_list"]:
            link_label, link_url = self.row_link(obj, can_change)
            cells = [column.value(obj) for column in self.columns]
            action_label, action_url = self.row_action(obj)
            rows.append(
                {
                    "object": obj,
                    "cells": cells,
                    # Each value with its column name: phones show every row as a small card.
                    "labelled_cells": list(zip(labels, cells, strict=True)),
                    "link_label": link_label,
                    "link_url": link_url,
                    "action_label": action_label,
                    "action_url": action_url,
                }
            )
        has_links = self.row_opens_detail or can_change
        context.update(self.base_context())
        context.update(
            {
                "title": self.title or self.model._meta.verbose_name_plural.capitalize(),
                "description": self.description,
                "column_labels": [column.label for column in self.columns],
                "column_count": len(self.columns) + (1 if has_links else 0),
                "rows": rows,
                "has_links": has_links,
                "can_add": can_add,
                "empty_name": self.empty_name or (self.title or self.model._meta.verbose_name_plural).lower(),
                "add_label": self.add_label or f"New {self.model._meta.verbose_name}",
                "create_url": reverse(self.url_name("create")) if can_add else "",
                "query": self.search_query(),
                "has_search": bool(self.search_fields),
                "filter_controls": [
                    {"filter": f, "selected": f.selected(self.request.GET)} for f in self.filters
                ],
                # Shown as links in the top bar.
                "related_links": [
                    {"label": label, "url": reverse(url_name)}
                    for label, url_name, permission in self.related_links
                    if user.has_perm(permission)
                ],
                "back_link": back_link_context(user, self.back_link),
                "filter_query": self.filter_query(),
            }
        )
        if self.date_field:
            context.update(period_context(self.request.GET))
        return context

    def filter_query(self) -> str:
        params = self.request.GET.copy()
        params.pop("page", None)
        return params.urlencode()


def snapshot(instance: models.Model, field_names) -> dict[str, str]:
    """Readable values of the given fields, for before/after audit details."""
    values = {}
    for name in field_names:
        try:
            value = getattr(instance, name)
        except ObjectDoesNotExist:
            value = None
        except AttributeError:
            continue  # a form box that is not a field of the record, for example one that adds a new choice
        values[name] = "" if value is None else str(value)
    return values


class RecordFormMixin(LoginRequiredMixin, PermissionRequiredMixin, RecordViewMixin):
    """Shared create/edit behaviour: optional inline formset, atomic save, audit event."""

    template_name = "masterdata/form.html"
    formset_class = None
    formset_title = ""
    formset_item_name = "item"
    formset_hint = ""
    permission_action = ""
    audit_action = ""
    # The plain name shown in headings and messages ("godown"); defaults to the model's name.
    record_name = ""
    # A dropdown whose record may be missing: field name -> (URL name of the page that adds one, link text).
    # The link shows only to someone who may add that kind of record, and brings the person back here
    # with the new record chosen.
    add_links: dict[str, tuple[str, str]] = {}

    # "Save and approve": the permission it needs ("" means the page has no such button). The view
    # that sets it also sets approve_errors and approve(), which calls the ordinary approval service.
    approve_permission = ""
    approve_errors: tuple[type[Exception], ...] = ()
    # Set where saving normally places the document: that button then comes first under this
    # name, and plain saving is offered as "Save as draft".
    place_label = ""

    def get_permission_required(self):
        return (self.permission_name(self.permission_action),)

    def offers_approve(self) -> bool:
        return bool(self.approve_permission) and self.request.user.has_perm(self.approve_permission)

    def approve(self, obj) -> None:
        raise NotImplementedError

    def then_approve(self) -> None:
        """After saving, approve if that button was pressed. The record stays saved if approval is refused."""
        if self.request.POST.get("then") != "approve" or not self.offers_approve():
            return
        # Approval is never done from an entry kept on a device: the person has not seen the record since.
        if getattr(self.request, "offline_entry_id", None) is not None:
            messages.warning(self.request, "Saved, not approved. Open it and press Approve.")
            return
        try:
            self.approve(self.object)
        except self.approve_errors as exc:
            messages.error(self.request, f"Saved, but not approved: {exc}")
        else:
            messages.success(self.request, f"“{self.object}” approved.")

    def plain_name(self) -> str:
        return self.record_name or self.model._meta.verbose_name

    def get_formset(self):
        if self.formset_class is None:
            return None
        instance = self.object if self.object is not None else self.model()
        data = self.request.POST if self.request.method == "POST" else None
        return self.formset_class(data=data, instance=instance, prefix="items")

    def get_initial(self):
        """Choose the record an "add" link has just made, for example ?customer=5 (create and edit pages)."""
        initial = super().get_initial()
        for name in self.add_links:
            if name in self.request.GET:
                initial[name] = self.request.GET[name]
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        new_choices = getattr(self.get_form_class(), "new_choices", ())
        if new_choices:
            user = self.request.user
            kwargs["can_add_new"] = {nc.field for nc in new_choices if user.has_perm(nc.permission)}
        return kwargs

    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        for name, (url_name, text) in self.add_links.items():
            field = form.fields.get(name)
            if field is None or field.disabled:
                continue
            opts = field.queryset.model._meta
            if not self.request.user.has_perm(f"{opts.app_label}.add_{opts.model_name}"):
                continue
            back = urlencode({"next": f"{self.request.path}?{name}="})
            field.add_link = (text, f"{reverse(url_name)}?{back}")
        return form

    def suggestions(self) -> dict[str, list[str]]:
        """Suggestion lists for text boxes (id -> values), printed once on the page; see core.suggestions."""
        form_class = self.get_form_class()
        return {
            list_id: standard_and_used(usual, form_class._meta.model.objects.all(), name)
            for name, (list_id, usual) in getattr(form_class, "open_lists", {}).items()
        }

    def get_context_data(self, **kwargs):
        kwargs.setdefault("formset", self.get_formset())
        context = super().get_context_data(**kwargs)
        context.update(self.base_context())
        context.update(
            {
                "suggestions": self.suggestions(),
                "formset_title": self.formset_title,
                "formset_item_name": self.formset_item_name,
                "formset_hint": self.formset_hint or "Leave unused rows empty.",
                "heading": self.heading(),
                "form_note": self.form_note(context["form"]),
                "offers_approve": self.offers_approve(),
                "place_label": self.place_label,
                # Not when the page was opened from another form's "add" link: that goes back there.
                "offers_another": (self.object is None or self.object.pk is None)
                and "next" not in self.request.GET,
            }
        )
        return context

    def heading(self) -> str:
        return ""

    def form_note(self, form) -> str:
        return getattr(form, "note", "")

    def post(self, request, *args, **kwargs):
        self.object = self.load_object()
        if self.object is not None and self.changed_since_page_was_saved(self.object):
            return self.changed_response()
        if self.object is not None and not self.can_edit(self.object):
            return self.locked_response()
        form = self.get_form()
        self.before = snapshot(self.object, form.fields) if self.object is not None else {}
        formset = self.get_formset()
        if form.is_valid() and (formset is None or formset.is_valid()):
            return self.save_all(form, formset)
        return self.render_invalid(form, formset)

    def load_object(self):
        return None

    def can_edit(self, obj) -> bool:
        """Override for documents that become read-only, for example after approval."""
        return True

    def locked_response(self):
        messages.error(self.request, f"“{self.object}” can no longer be edited.")
        return HttpResponseRedirect(self.get_success_url())

    def changed_since_page_was_saved(self, obj) -> bool:
        """Only for a change kept on a device and sent later: was the record changed after the page was saved?

        A phone that was offline holds a copy of the edit page. If somebody changed the record meanwhile,
        sending the form would overwrite their change without a word, so it is refused. A change sent
        the ordinary way is not checked here, and a kept change with no stamp (a page saved before this
        check existed) is refused too.
        """
        return False

    def changed_response(self):
        messages.error(
            self.request,
            f"“{self.object}” was changed after this page was saved. "
            "Open it again, look at the changes, and enter yours again.",
        )
        return HttpResponseRedirect(self.get_success_url())

    def prepare_instance(self, instance) -> None:
        """Hook run inside the save transaction before the main record is saved."""

    def after_save(self, formset) -> None:
        """Hook run inside the save transaction after the record and its rows are saved."""

    def get_success_url(self) -> str:
        if self.object is not None and getattr(self, "success_to_detail", False):
            return reverse(self.url_name("detail"), args=[self.object.pk])
        return reverse(self.url_name("list"))

    def render_invalid(self, form, formset):
        return self.render_to_response(self.get_context_data(form=form, formset=formset), status=400)

    def save_all(self, form, formset):
        creating = self.object is None
        try:
            with transaction.atomic():
                self.prepare_instance(form.instance)
                self.object = form.save()
                details = {}
                if formset is not None:
                    formset.instance = self.object
                    formset.save()
                    details["items"] = {
                        "added": len(formset.new_objects),
                        "changed": len(formset.changed_objects),
                        "removed": len(formset.deleted_objects),
                    }
                self.after_save(formset)
                for made in getattr(form, "created_choices", {}).values():
                    record_event(
                        AuditEvent.Action.RECORD_CREATED,
                        actor=self.request.user,
                        request=self.request,
                        obj=made,
                        details={"added_from": f"the {self.plain_name()} form"},
                    )
                if not creating:
                    after = snapshot(self.object, form.fields)
                    details["changes"] = {
                        name: [self.before.get(name, ""), value]
                        for name, value in after.items()
                        if self.before.get(name, "") != value
                    }
                record_event(
                    self.audit_action,
                    actor=self.request.user,
                    request=self.request,
                    obj=self.object,
                    details=details,
                )
        except IntegrityError:
            if creating:
                form.instance.pk = None
                form.instance._state.adding = True
                self.object = None
            form.add_error(None, CONFLICT_MESSAGE)
            return self.render_invalid(form, formset)
        verb = "added" if creating else "updated"
        label = self.plain_name().capitalize()
        messages.success(self.request, f"{label} “{self.object}” {verb}.")
        for made in getattr(form, "created_choices", {}).values():
            messages.info(self.request, f"New {made._meta.verbose_name} “{made}” added.")
        self.then_approve()
        if creating and self.request.POST.get("then") == "another":
            return HttpResponseRedirect(self.request.get_full_path())
        return HttpResponseRedirect(self.get_success_url())


class RecordCreateView(RecordFormMixin, CreateView):
    permission_action = "add"
    audit_action = AuditEvent.Action.RECORD_CREATED

    def get_success_url(self) -> str:
        """After adding a record from another form's "add" link, go back to that form with it chosen."""
        back = self.request.GET.get("next", "")
        safe = url_has_allowed_host_and_scheme(
            back, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure()
        )
        if back and safe and self.object is not None:
            return f"{back}{self.object.pk}"
        return super().get_success_url()

    def heading(self) -> str:
        return f"New {self.plain_name()}"


class RecordUpdateView(RecordFormMixin, UpdateView):
    permission_action = "change"
    audit_action = AuditEvent.Action.RECORD_UPDATED
    # A device may keep an edit made without a connection and send it later, because this view refuses
    # a page saved before the record changed (apps/offline/rules.py: entry_mode).
    offline_basis_check = True

    def load_object(self):
        if getattr(self.request, "offline_entry_id", None) is not None:
            # Inside the transaction of a kept entry: hold the row, so two kept edits cannot both pass.
            return self.get_object(self.get_queryset().select_for_update(of=("self",)))
        return self.get_object()

    def offline_basis(self, obj) -> str:
        """A stamp of the record as the page shows it: it changes whenever the record is saved."""
        return obj.updated_at.isoformat()

    def changed_since_page_was_saved(self, obj) -> bool:
        if getattr(self.request, "offline_entry_id", None) is None:
            return False
        return self.request.POST.get("offline_basis", "") != self.offline_basis(obj)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.object is not None and self.object.pk:
            context["offline_basis"] = self.offline_basis(self.object)
        return context

    def get(self, request, *args, **kwargs):
        self.object = self.get_object()
        if not self.can_edit(self.object):
            return self.locked_response()
        return self.render_to_response(self.get_context_data())

    def heading(self) -> str:
        return f"Edit {self.plain_name()}: {self.object}"
