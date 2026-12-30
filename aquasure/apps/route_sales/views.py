from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin
from django.db import transaction
from django.db.models import Q
from django.http import Http404, HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.views.generic import TemplateView

from apps.catalog.models import ProductVariant
from apps.core.crud import (
    Column,
    ListFilter,
    RecordCreateView,
    RecordListView,
    RecordUpdateView,
    money,
    quantity,
)
from apps.core.documents import (
    STEP_DONE,
    STEP_LATER,
    STEP_NOW,
    Action,
    DocumentActionView,
    DocumentDetailView,
    InlineForm,
    Section,
    Step,
    link,
)
from apps.core.formats import show_date, show_datetime
from apps.customers.services import named_buyer
from apps.expenses.services import approved_route_expenses
from apps.inventory.models import StockBalance, StockMovement
from apps.payments.services import PaymentInput
from apps.sales.models import SalesOrder

from .forms import (
    CheckInForm,
    DropForm,
    EndOfDayForm,
    IssueStockForm,
    LoadForm,
    PlanOrderForm,
    PutOnLoadForm,
    SettleCashForm,
)
from .models import (
    LOADING_STATUSES,
    Delivery,
    DropStatus,
    EmployeeShortage,
    LoadStatus,
    SalesmanLoad,
    ShortageStatus,
)
from .services import (
    DropLine,
    IssueLine,
    ReturnCount,
    RouteError,
    accept_load,
    assign_load_number,
    cancel_load,
    cancel_planned_drop,
    check_in_load,
    container_summary,
    issue_stock,
    load_collections,
    plan_order_drop,
    post_drop,
    settle_cash,
    waive_shortage,
)

MANAGE_ALL = "route_sales.manage_all_loads"
LOAD_TONES = {
    LoadStatus.DRAFT: "muted",
    LoadStatus.ISSUED: "warn",
    LoadStatus.ON_ROUTE: "ok",
    LoadStatus.CHECKED_IN: "warn",
    LoadStatus.SETTLED: "ok",
    LoadStatus.CANCELLED: "danger",
}


def when(value) -> str:
    return show_datetime(value) if value else ""


def own_loads(user):
    """Loads a user may see: every load with the manage-all permission, else their own as crew."""
    if user.has_perm(MANAGE_ALL):
        return Q()
    return Q(salesman__user=user) | Q(driver__user=user)


class VisibleLoadMixin:
    """Load a load (or a drop's load) and hide it from users who are not its crew."""

    def visible_load(self, pk) -> SalesmanLoad:
        load = get_object_or_404(
            SalesmanLoad.objects.select_related("salesman", "driver", "vehicle_location", "source_warehouse"),
            pk=pk,
        )
        if not load.visible_to(self.request.user):
            raise Http404
        return load


# ---- Loads ----------------------------------------------------------------------------------------


class LoadViewMixin:
    model = SalesmanLoad
    form_class = LoadForm
    url_namespace = "route_sales"
    url_prefix = "load"
    nav_key = "loads"


class LoadListView(LoadViewMixin, RecordListView):
    date_field = "load_date"
    title = "Salesman loads"
    description = (
        "Each load is one trip: stock put on a vehicle, the deliveries, and the cash check "
        "at the end of the day."
    )
    row_opens_detail = True
    columns = (
        Column("Load", "load_number"),
        Column("Date", "load_date"),
        Column("Salesman", "salesman.full_name"),
        Column("Vehicle", "vehicle_location.name"),
        Column("Route", "route_area"),
        Column("Status", "get_status_display"),
    )
    search_fields = ("load_number", "salesman__full_name", "route_area")
    select_related = ("salesman", "vehicle_location")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("open", "Not settled"), *LoadStatus.choices, ("all", "All")),
            lookups={
                "open": Q(status__in=[*LOADING_STATUSES, LoadStatus.CHECKED_IN]),
                **{value: Q(status=value) for value in LoadStatus.values},
            },
            default="open",
        ),
    )

    def base_queryset(self):
        return SalesmanLoad.objects.filter(own_loads(self.request.user))


class LoadFormMixin(LoadViewMixin):
    success_to_detail = True


class LoadCreateView(LoadFormMixin, RecordCreateView):
    def prepare_instance(self, instance):
        assign_load_number(instance)
        instance.created_by = self.request.user


class LoadUpdateView(LoadFormMixin, RecordUpdateView):
    def can_edit(self, obj):
        return obj.is_editable


class LoadDetailView(VisibleLoadMixin, DocumentDetailView):
    model = SalesmanLoad
    nav_key = "loads"
    list_url_name = "route_sales:load_list"

    def get_object(self, queryset=None):
        return self.visible_load(self.kwargs["pk"])

    def status(self):
        return self.object.get_status_display(), LOAD_TONES[self.object.status]

    def flow_steps(self):
        status = self.object.status
        if status == LoadStatus.CANCELLED:
            return []
        labels = ("Plan the load", "Give stock", "Deliver", "Check in returned stock", "Settle cash")
        # How many steps are finished; the next one is the step to do now.
        finished = {
            LoadStatus.DRAFT: 1,
            LoadStatus.ISSUED: 2,
            LoadStatus.ON_ROUTE: 2,
            LoadStatus.CHECKED_IN: 4,
            LoadStatus.SETTLED: 5,
        }[status]
        return [
            Step(label, STEP_DONE if i < finished else STEP_NOW if i == finished else STEP_LATER)
            for i, label in enumerate(labels)
        ]

    def next_step(self):
        return {
            LoadStatus.DRAFT: "Fill in the Issue stock form below to hand the bottles to the salesman.",
            LoadStatus.ISSUED: "The salesman presses Accept load, then records each delivery.",
            LoadStatus.ON_ROUTE: ("Record each delivery. At the end of the day, fill in the form below."),
            LoadStatus.CHECKED_IN: "Count the cash and fill in the Settle cash form below.",
            LoadStatus.SETTLED: "Done. This load is settled.",
        }.get(self.object.status, "")

    def document_fields(self):
        load = self.object
        cash, non_cash = load_collections(load)
        fields = [
            ("Load date", show_date(load.load_date)),
            ("Salesman", str(load.salesman)),
            ("Driver", str(load.driver) if load.driver else ""),
            ("Vehicle", str(load.vehicle) if load.vehicle else str(load.vehicle_location)),
            ("Issued from", str(load.source_warehouse)),
            ("Route or area", load.route_area),
            ("Issued", f"{load.issued_by} on {when(load.issued_at)}" if load.issued_by else ""),
            ("Accepted by salesman", when(load.accepted_at)),
            ("Cash collected", money(cash)),
            ("Non-cash collected", money(non_cash)),
            ("Remarks", load.remarks),
        ]
        settlement = getattr(load, "settlement", None)
        if settlement is not None:
            fields += [
                ("Settlement", settlement.settlement_number),
                (
                    "Stock checked in by",
                    f"{settlement.stock_checked_by} on {when(settlement.stock_checked_at)}",
                ),
            ]
            if settlement.settled_at:
                fields += [
                    ("Route expenses paid from cash", money(settlement.route_expenses)),
                    ("Cash handed over", money(settlement.cash_handed_over)),
                    ("Cash difference", money(settlement.cash_difference)),
                    ("Cash received by", f"{settlement.cash_received_by} on {when(settlement.settled_at)}"),
                ]
        return fields

    def document_sections(self):
        load = self.object
        stock = [
            [
                str(item.product_variant),
                quantity(item.loaded_qty),
                quantity(item.sold_qty),
                quantity(item.returned_qty),
                quantity(item.damaged_qty),
                quantity(item.short_qty),
                quantity(item.on_vehicle_qty),
            ]
            for item in load.items.select_related(
                "product_variant__product", "product_variant__capacity_unit"
            )
        ]
        drops = [
            [
                link(drop.delivery_number, reverse("route_sales:drop_detail", args=[drop.pk])),
                drop.customer.name,
                drop.get_status_display(),
                link(drop.invoice.invoice_number, reverse("sales:invoice_detail", args=[drop.invoice_id]))
                if drop.invoice_id
                else "",
                money(drop.payment.amount) if drop.payment_id else "",
            ]
            for drop in load.drops.select_related("customer", "invoice", "payment").order_by("id")
        ]
        counted = list(load.containers.select_related("container_type"))
        if counted:
            empties = [
                [
                    row.container_type.name,
                    str(row.issued_qty),
                    str(row.collected_qty),
                    str(row.returned_qty),
                    str(row.damaged_qty),
                    str(row.short_qty),
                ]
                for row in counted
            ]
            empties_headers = [
                "Container",
                "Full given",
                "Empties collected",
                "Handed in",
                "Damaged",
                "Short",
            ]
        else:
            empties = [
                [entry["container_type"].name, str(entry["issued"]), str(entry["collected"])]
                for entry in container_summary(load).values()
            ]
            empties_headers = ["Container", "Full given", "Empties collected"]
        shortages = [
            [
                link(shortage.shortage_number, reverse("route_sales:shortage_detail", args=[shortage.pk])),
                shortage.get_shortage_type_display(),
                str(shortage.product_variant or shortage.container_type or ""),
                quantity(shortage.quantity) if shortage.quantity is not None else "",
                money(shortage.amount),
                shortage.get_status_display(),
            ]
            for shortage in load.shortages.select_related("product_variant", "container_type")
        ]
        movements = [
            [
                link(movement.movement_number, reverse("inventory:movement_detail", args=[movement.pk])),
                movement.get_movement_type_display(),
                str(movement.warehouse),
                movement.notes,
            ]
            for movement in StockMovement.objects.filter(
                source_type=SalesmanLoad._meta.label_lower, source_id=str(load.pk)
            ).select_related("warehouse")
        ]
        return [
            Section(
                "Stock",
                ["Product", "Loaded", "Sold", "Returned good", "Damaged", "Short", "On vehicle"],
                stock,
                empty="No stock issued yet.",
                numeric_from=1,
            ),
            Section(
                "Deliveries",
                ["Delivery", "Customer", "Status", "Sale", "Collected"],
                drops,
                empty="No deliveries yet.",
            ),
            Section(
                "Empty containers",
                empties_headers,
                empties,
                empty="No containers moved on this load.",
                numeric_from=1,
            ),
            Section(
                "Shortages",
                ["Shortage", "Kind", "Item", "Quantity", "Amount", "Status"],
                shortages,
                empty="No shortages.",
            ),
            Section(
                "Stock history",
                ["Movement", "Type", "Location", "Notes"],
                movements,
                empty="No stock moved yet.",
            ),
        ]

    def inline_form(self, view_class, css_id, title):
        """The form of one of the load's posting screens, shown on this page instead."""
        screen = view_class()
        screen.request, screen.load = self.request, self.object
        form = screen.make_form()
        form.auto_id = f"{css_id}_%s"
        return InlineForm(
            title,
            getattr(screen, "form_note", ""),
            form,
            reverse(f"route_sales:{view_class.url_name}", args=[self.object.pk]),
            "documents/_inline_posting_fields.html",
            screen.submit_label,
            css_id=css_id,
        )

    def inline_forms(self):
        """Give the stock, count what came back and settle the cash on this page."""
        load, user, forms = self.object, self.request.user, []
        status = load.status
        if status == LoadStatus.DRAFT and user.has_perm("route_sales.issue_salesmanload"):
            forms.append(self.inline_form(IssueStockView, "issue-stock", "Issue stock"))
        if status in (LoadStatus.ISSUED, LoadStatus.ON_ROUTE):
            if user.has_perms(EndOfDayView.permission_required):
                forms.append(self.inline_form(EndOfDayView, "end-of-day", "End of day"))
            elif user.has_perm("route_sales.check_in_salesmanload"):
                forms.append(self.inline_form(CheckInView, "check-in", "Check in returned stock"))
        if status == LoadStatus.CHECKED_IN and user.has_perm("route_sales.settle_salesmanload"):
            forms.append(self.inline_form(SettleCashView, "settle-cash", "Settle cash"))
        return forms

    def document_actions(self):
        load, user, actions = self.object, self.request.user, []
        status = load.status
        if status == LoadStatus.DRAFT and user.has_perm("route_sales.change_salesmanload"):
            actions.append(
                Action(
                    "Edit", reverse("route_sales:load_update", args=[load.pk]), method="get", style="outline"
                )
            )
        if status in (LoadStatus.ISSUED, LoadStatus.ON_ROUTE) and user.has_perm(
            "route_sales.issue_salesmanload"
        ):
            actions.append(
                Action("Top up stock", reverse("route_sales:load_issue", args=[load.pk]), method="get")
            )
        if status in LOADING_STATUSES and user.has_perm("route_sales.change_salesmanload"):
            actions.append(
                Action(
                    "Add pre-booked order",
                    reverse("route_sales:load_plan_order", args=[load.pk]),
                    method="get",
                    style="outline",
                )
            )
        if status == LoadStatus.ISSUED and load.salesman.user_id == user.pk:
            actions.append(
                Action(
                    "Accept load",
                    reverse("route_sales:load_accept", args=[load.pk]),
                    style="outline",
                )
            )
        if load.takes_deliveries_from(user) and user.has_perm("route_sales.add_delivery"):
            actions.append(
                Action("Record delivery", reverse("route_sales:drop_create", args=[load.pk]), method="get")
            )
        if status == LoadStatus.DRAFT and user.has_perm("route_sales.change_salesmanload"):
            actions.append(
                Action(
                    "Cancel load",
                    reverse("route_sales:load_cancel", args=[load.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Reason for cancelling",
                )
            )
        return actions


class LoadActionView(VisibleLoadMixin, DocumentActionView):
    model = SalesmanLoad
    errors = (RouteError,)
    detail_url_name = "route_sales:load_detail"

    def post(self, request, pk):
        self.visible_load(pk)
        return super().post(request, pk)


class AcceptLoadView(LoadActionView):
    permission_required = "route_sales.view_salesmanload"
    success_message = "Load {document.load_number} accepted. You can now record deliveries."

    def perform(self, document, reason):
        return accept_load(document, user=self.request.user, request=self.request)


class CancelLoadView(LoadActionView):
    permission_required = "route_sales.change_salesmanload"
    success_message = "Load {document.load_number} cancelled."

    def perform(self, document, reason):
        return cancel_load(document, user=self.request.user, reason=reason, request=self.request)


class LoadFormView(VisibleLoadMixin, LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """Base for the posting screens of one load."""

    template_name = "documents/posting_form.html"
    allowed_statuses: tuple = ()
    heading = ""
    submit_label = "Save"
    intro = ""

    def detail_redirect(self):
        return HttpResponseRedirect(reverse("route_sales:load_detail", args=[self.load.pk]))

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "loads",
                "heading": f"{self.heading}: {self.load.load_number}",
                "intro": self.intro or f"{self.load.salesman.full_name}, {self.load.vehicle_location}.",
                "back_url": reverse("route_sales:load_detail", args=[self.load.pk]),
                "back_label": self.load.load_number,
                "submit_label": self.submit_label,
                "form_note": getattr(self, "form_note", ""),
            },
            status=status,
        )

    def closed_response(self):
        messages.error(self.request, f"{self.load.load_number} is {self.load.get_status_display().lower()}.")
        return self.detail_redirect()

    def get(self, request, pk):
        self.load = self.visible_load(pk)
        if self.load.status not in self.allowed_statuses:
            return self.closed_response()
        return self.render_form(self.make_form())

    def post(self, request, pk):
        self.load = self.visible_load(pk)
        if self.load.status not in self.allowed_statuses:
            # For example a second click after the first submission already moved the load on.
            return self.closed_response()
        form = self.make_form()
        if not form.is_valid():
            return self.render_form(form, status=400)
        try:
            message = self.perform(form)
        except RouteError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, message)
        return self.success_redirect()

    def success_redirect(self):
        return self.detail_redirect()

    def data(self):
        return self.request.POST if self.request.method == "POST" else None


class IssueStockView(LoadFormView):
    url_name = "load_issue"
    permission_required = "route_sales.issue_salesmanload"
    allowed_statuses = LOADING_STATUSES
    heading = "Issue stock"
    submit_label = "Issue stock"

    def make_form(self):
        loaded = {item.product_variant_id: item.loaded_qty for item in self.load.items.all()}
        available = {
            balance.product_variant_id: balance.quantity_on_hand
            for balance in StockBalance.objects.filter(
                warehouse=self.load.source_warehouse, product_variant__isnull=False, quantity_on_hand__gt=0
            )
        }
        variants = ProductVariant.objects.filter(
            Q(pk__in=available.keys(), active=True) | Q(pk__in=loaded.keys())
        ).select_related("product", "capacity_unit")
        rows = [(variant, available.get(variant.pk, 0), loaded.get(variant.pk, 0)) for variant in variants]
        return IssueStockForm(self.data(), rows=rows)

    def perform(self, form):
        issue_stock(
            self.load,
            lines=[IssueLine(variant, qty) for variant, qty in form.lines()],
            user=self.request.user,
            request=self.request,
        )
        return f"Stock issued to {self.load.load_number}."


class PlanOrderView(LoadFormView):
    permission_required = "route_sales.change_salesmanload"
    allowed_statuses = LOADING_STATUSES
    template_name = "masterdata/form.html"
    heading = "Add pre-booked order"

    def make_form(self):
        return PlanOrderForm(self.data())

    def render_form(self, form, status=200):
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "loads",
                "heading": f"Add pre-booked order to {self.load.load_number}",
                "list_url": reverse("route_sales:load_detail", args=[self.load.pk]),
                "verbose_name_plural": self.load.load_number,
                "form_note": "The order becomes a planned delivery. The salesman saves it at the customer.",
            },
            status=status,
        )

    def perform(self, form):
        drop = plan_order_drop(
            self.load, form.cleaned_data["order"], user=self.request.user, request=self.request
        )
        return f"Order {drop.order.order_number} planned as delivery {drop.delivery_number}."


class PutOrderOnLoadView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """From an order: choose the salesman load that will deliver it."""

    permission_required = "route_sales.change_salesmanload"
    template_name = "masterdata/form.html"

    def setup_order(self, pk):
        self.order = get_object_or_404(SalesOrder.objects.select_related("customer"), pk=pk)

    def make_form(self):
        data = self.request.POST if self.request.method == "POST" else None
        return PutOnLoadForm(data, loads=SalesmanLoad.objects.filter(own_loads(self.request.user)))

    def render_form(self, form, status=200):
        note = "The salesman delivers the order from this load and saves the delivery at the customer."
        if not form.fields["load"].queryset.exists():
            note = "There is no load to put this order on. Make a salesman load first, then come back."
        return self.render_to_response(
            {
                "form": form,
                "nav_key": "sales_orders",
                "heading": f"Put {self.order.order_number} on a load",
                "list_url": reverse("sales:order_detail", args=[self.order.pk]),
                "verbose_name_plural": self.order.order_number,
                "form_note": note,
            },
            status=status,
        )

    def get(self, request, pk):
        self.setup_order(pk)
        return self.render_form(self.make_form())

    def post(self, request, pk):
        self.setup_order(pk)
        form = self.make_form()
        if not form.is_valid():
            return self.render_form(form, status=400)
        load = form.cleaned_data["load"]
        try:
            plan_order_drop(load, self.order, user=request.user, request=request)
        except RouteError as exc:
            form.add_error(None, str(exc))
            return self.render_form(form, status=400)
        messages.success(request, f"Order {self.order.order_number} is on load {load.load_number}.")
        return HttpResponseRedirect(reverse("sales:order_detail", args=[self.order.pk]))


class CheckInView(LoadFormView):
    url_name = "load_check_in"
    permission_required = "route_sales.check_in_salesmanload"
    allowed_statuses = (LoadStatus.ISSUED, LoadStatus.ON_ROUTE)
    heading = "Check in returned stock"
    submit_label = "Save count"
    form_note = (
        "Count what came back. Sold quantities and empties collected come from the saved deliveries. "
        "If the salesman works on a phone without a connection, wait until their entries under "
        "\u201cWaiting to send\u201d have been sent: a delivery sent after the check-in is refused."
    )

    def make_form(self):
        items = list(
            self.load.items.select_related("product_variant__product", "product_variant__capacity_unit")
        )
        return CheckInForm(self.data(), items=items, containers=container_summary(self.load))

    def perform(self, form):
        check_in_load(
            self.load,
            counts={pk: ReturnCount(*values) for pk, values in form.counts().items()},
            container_counts={pk: ReturnCount(*values) for pk, values in form.container_counts().items()},
            damaged_location=form.cleaned_data["damaged_location"],
            user=self.request.user,
            notes=form.cleaned_data["notes"],
            request=self.request,
        )
        return f"{self.load.load_number} checked in. The cash can now be settled."


class EndOfDayView(LoadFormView):
    """Count what came back and take the cash on one screen. Both are saved, or neither."""

    permission_required = ("route_sales.check_in_salesmanload", "route_sales.settle_salesmanload")
    url_name = "end_of_day"
    allowed_statuses = (LoadStatus.ISSUED, LoadStatus.ON_ROUTE)
    heading = "End of day"
    submit_label = "Save end of day"

    @property
    def form_note(self):
        cash, _ = load_collections(self.load)
        expenses = approved_route_expenses(self.load)
        return (
            f"Cash to hand over: {money(cash - expenses)} (collected {money(cash)}, less approved expenses "
            f"{money(expenses)}). Count what came back. If the salesman works on a phone without a "
            "connection, wait until their \u201cWaiting to send\u201d list is empty."
        )

    def make_form(self):
        items = list(
            self.load.items.select_related("product_variant__product", "product_variant__capacity_unit")
        )
        return EndOfDayForm(self.data(), items=items, containers=container_summary(self.load))

    def perform(self, form):
        data = form.cleaned_data
        with transaction.atomic():
            check_in_load(
                self.load,
                counts={pk: ReturnCount(*values) for pk, values in form.counts().items()},
                container_counts={pk: ReturnCount(*values) for pk, values in form.container_counts().items()},
                damaged_location=data["damaged_location"],
                user=self.request.user,
                notes=data["notes"],
                request=self.request,
            )
            settlement = settle_cash(
                self.load,
                cash_handed_over=data["cash_handed_over"],
                user=self.request.user,
                request=self.request,
            )
        if settlement.cash_difference < 0:
            shortfall = money(-settlement.cash_difference)
            return f"{self.load.load_number} closed with a cash shortage of {shortfall}."
        return f"{self.load.load_number} closed for the day."


class SettleCashView(LoadFormView):
    url_name = "load_settle"
    permission_required = "route_sales.settle_salesmanload"
    allowed_statuses = (LoadStatus.CHECKED_IN,)
    heading = "Settle cash"
    submit_label = "Settle load"

    def make_form(self):
        cash, non_cash = load_collections(self.load)
        return SettleCashForm(
            self.data(), cash=cash, non_cash=non_cash, expenses=approved_route_expenses(self.load)
        )

    def perform(self, form):
        settlement = settle_cash(
            self.load,
            cash_handed_over=form.cleaned_data["cash_handed_over"],
            user=self.request.user,
            notes=form.cleaned_data["notes"],
            request=self.request,
        )
        if settlement.cash_difference < 0:
            shortfall = money(-settlement.cash_difference)
            return f"{self.load.load_number} settled with a cash shortage of {shortfall}."
        return f"{self.load.load_number} settled."


# ---- Drops ----------------------------------------------------------------------------------------


class DropFormView(LoadFormView):
    permission_required = "route_sales.add_delivery"
    submit_label = "Save delivery"

    @property
    def allowed_statuses(self):
        if self.load.takes_deliveries_from(self.request.user):
            return (self.load.status,)
        return (LoadStatus.ON_ROUTE,)

    def vehicle_stock(self):
        return {
            item.product_variant_id: item
            for item in self.load.items.select_related(
                "product_variant__product", "product_variant__capacity_unit"
            )
        }

    def make_form(self):
        return DropForm(self.data(), product_rows=self.product_rows(), planned=self.planned_drop is not None)

    def delivered_at(self):
        """When the delivery was made: the phone's time for an entry sent later, else the server's.

        The phone's clock is not trusted to be right, so the time is kept between the moment the load
        was accepted (or issued) and now (the middleware already keeps it from the future).
        """
        made_at = getattr(self.request, "offline_made_at", None)
        if made_at is None:
            return None
        started_at = self.load.accepted_at or self.load.issued_at
        return max(made_at, started_at) if started_at else made_at

    def perform(self, form):
        data = form.cleaned_data
        amount = data["amount_received"]
        with transaction.atomic():
            customer = data.get("customer")
            if data.get("new_name"):
                customer = named_buyer(
                    name=data["new_name"],
                    phone=data["new_phone"],
                    user=self.request.user,
                    request=self.request,
                )
            drop = self.post_delivery(form, customer, amount)
        self.drop = drop
        return f"Delivery saved ({drop.delivery_number})."

    def post_delivery(self, form, customer, amount):
        data = form.cleaned_data
        return post_drop(
            self.load,
            customer=customer,
            planned_drop=self.planned_drop,
            lines=[
                DropLine(variant, *values, order_item=order_item)
                for variant, order_item, values in form.lines()
            ],
            empties=form.empties(),
            payment=PaymentInput(amount, data["method"], data["reference"]) if amount else None,
            receiver_name=data["receiver_name"],
            notes=data["notes"],
            user=self.request.user,
            submission_key=data["submission_key"],
            delivered_at=self.delivered_at(),
            request=self.request,
        )

    def success_redirect(self):
        return HttpResponseRedirect(reverse("route_sales:drop_detail", args=[self.drop.pk]))


class SpotDropView(DropFormView):
    heading = "Record delivery"
    planned_drop = None
    form_note = "For a customer without a pre-booked order. Prices come from the customer's price list."

    def product_rows(self):
        rows = []
        for item in self.vehicle_stock().values():
            if item.on_vehicle_qty <= 0:
                continue
            rows.append(
                (item.product_variant_id, item.product_variant, None, [quantity(item.on_vehicle_qty)])
            )
        return rows


class PlannedDropView(DropFormView):
    heading = "Planned delivery"

    def get(self, request, pk):
        self.setup_drop(pk)
        if self.planned_drop.status != DropStatus.PLANNED:
            raise Http404
        return super().get(request, self.planned_drop.load_id)

    def post(self, request, pk):
        # A drop already posted is not refused here: a repeated submission returns the posted drop,
        # and any other submission is rejected by the service.
        self.setup_drop(pk)
        return super().post(request, self.planned_drop.load_id)

    def setup_drop(self, pk):
        self.planned_drop = get_object_or_404(Delivery.objects.select_related("order", "customer"), pk=pk)
        if self.planned_drop.order_id is None:
            raise Http404
        self.intro = f"{self.planned_drop.customer}, order {self.planned_drop.order.order_number}."

    def product_rows(self):
        stock = self.vehicle_stock()
        rows = []
        for order_item in self.planned_drop.order.items.select_related(
            "product_variant__product", "product_variant__capacity_unit"
        ):
            if order_item.outstanding_qty <= 0:
                continue
            on_vehicle = (
                stock[order_item.product_variant_id].on_vehicle_qty
                if order_item.product_variant_id in stock
                else 0
            )
            rows.append(
                (
                    order_item.pk,
                    order_item.product_variant,
                    order_item,
                    [
                        quantity(order_item.quantity),
                        quantity(order_item.outstanding_qty),
                        quantity(on_vehicle),
                    ],
                )
            )
        return rows


class DropListView(RecordListView):
    date_field = "delivered_at__date"
    model = Delivery
    url_namespace = "route_sales"
    url_prefix = "drop"
    nav_key = "drops"
    title = "Deliveries"
    description = "Deliveries made by salesmen. Record a delivery from its salesman load."
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Delivery", "delivery_number"),
        Column("Load", "load.load_number"),
        Column("Customer", "customer.name"),
        Column("Status", "get_status_display"),
        Column("Delivered at", lambda drop: when(drop.delivered_at)),
        Column("Received by", "received_by_name"),
    )
    search_fields = ("delivery_number", "load__load_number", "customer__name")
    select_related = ("load", "customer")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(("", "All"), *DropStatus.choices),
            lookups={value: Q(status=value) for value in DropStatus.values},
        ),
    )

    def base_queryset(self):
        user = self.request.user
        if user.has_perm(MANAGE_ALL):
            return Delivery.objects.all()
        return Delivery.objects.filter(Q(load__salesman__user=user) | Q(load__driver__user=user))


class DropDetailView(VisibleLoadMixin, DocumentDetailView):
    model = Delivery
    nav_key = "drops"
    list_url_name = "route_sales:drop_list"

    def get_object(self, queryset=None):
        drop = get_object_or_404(
            Delivery.objects.select_related("load", "customer", "invoice", "payment", "order"),
            pk=self.kwargs["pk"],
        )
        self.visible_load(drop.load_id)
        return drop

    def status(self):
        tones = {
            DropStatus.PLANNED: "warn",
            DropStatus.DELIVERED: "ok",
            DropStatus.NOT_DELIVERED: "muted",
            DropStatus.CANCELLED: "danger",
        }
        return self.object.get_status_display(), tones[self.object.status]

    def next_step(self):
        drop = self.object
        if drop.status == DropStatus.PLANNED:
            return "Press Save delivery once the bottles are handed over."
        if drop.status == DropStatus.DELIVERED and drop.invoice_id:
            return f"Delivered. Sale {drop.invoice.invoice_number} is saved. Open it for money or empties."
        return ""

    def document_fields(self):
        drop = self.object
        return [
            ("Load", link(drop.load.load_number, reverse("route_sales:load_detail", args=[drop.load_id]))),
            ("Customer", str(drop.customer)),
            (
                "Order",
                link(drop.order.order_number, reverse("sales:order_detail", args=[drop.order_id]))
                if drop.order_id
                else "Spot sale",
            ),
            (
                "Sale",
                link(drop.invoice.invoice_number, reverse("sales:invoice_detail", args=[drop.invoice_id]))
                if drop.invoice_id
                else "",
            ),
            (
                "Payment collected",
                link(
                    f"{drop.payment.payment_number} ({money(drop.payment.amount)}, "
                    f"{drop.payment.get_method_display()})",
                    reverse("payments:payment_detail", args=[drop.payment_id]),
                )
                if drop.payment_id
                else "",
            ),
            ("Received by", drop.received_by_name),
            ("Delivered at", when(drop.delivered_at)),
            ("Saved by", str(drop.posted_by) if drop.posted_by else ""),
            ("Notes", drop.notes),
        ]

    def document_sections(self):
        items = [
            [
                str(item.product_variant),
                quantity(item.dispatched_qty),
                quantity(item.delivered_qty),
                quantity(item.returned_qty),
                quantity(item.undelivered_qty),
            ]
            for item in self.object.items.select_related(
                "product_variant__product", "product_variant__capacity_unit"
            )
        ]
        containers = [
            [
                row.container_type.name,
                row.get_transaction_type_display(),
                str(row.quantity),
                str(row.balance_after),
            ]
            for row in self.object.container_transactions.select_related("container_type")
        ]
        if self.object.invoice_id:
            containers = [
                [
                    row.container_type.name,
                    row.get_transaction_type_display(),
                    str(row.quantity),
                    str(row.balance_after),
                ]
                for row in self.object.invoice.container_transactions.select_related("container_type")
            ] + containers
        return [
            Section(
                "Goods",
                ["Product", "Taken to customer", "Delivered", "Refused at door", "Not delivered"],
                items,
                empty="No goods on this delivery.",
                numeric_from=1,
            ),
            Section(
                "Containers",
                ["Container", "Movement", "Quantity", "Customer holds after"],
                containers,
                empty="No containers moved.",
                numeric_from=2,
            ),
        ]

    def document_actions(self):
        drop, user, actions = self.object, self.request.user, []
        if drop.status == DropStatus.PLANNED:
            if drop.load.takes_deliveries_from(user) and user.has_perm("route_sales.add_delivery"):
                actions.append(
                    Action("Save delivery", reverse("route_sales:drop_post", args=[drop.pk]), method="get")
                )
            if user.has_perm("route_sales.change_salesmanload"):
                actions.append(
                    Action(
                        "Cancel planned delivery",
                        reverse("route_sales:drop_cancel", args=[drop.pk]),
                        style="danger",
                        needs_reason=True,
                        reason_label="Reason for cancelling",
                    )
                )
        return actions


class CancelDropView(VisibleLoadMixin, DocumentActionView):
    model = Delivery
    permission_required = "route_sales.change_salesmanload"
    errors = (RouteError,)
    success_message = "Planned delivery {document.delivery_number} cancelled."
    detail_url_name = "route_sales:drop_detail"

    def perform(self, document, reason):
        self.visible_load(document.load_id)
        return cancel_planned_drop(document, user=self.request.user, reason=reason, request=self.request)


# ---- Shortages ------------------------------------------------------------------------------------


class ShortageListView(RecordListView):
    date_field = "created_at__date"
    model = EmployeeShortage
    url_namespace = "route_sales"
    url_prefix = "shortage"
    nav_key = "shortages"
    title = "Salesman shortages"
    description = "Stock, empty bottles and cash missing at the end of a trip, charged to the salesman."
    row_opens_detail = True
    create_allowed = False
    columns = (
        Column("Shortage", "shortage_number"),
        Column("Salesman", "employee.full_name"),
        Column("Load", "load.load_number"),
        Column("Kind", "get_shortage_type_display"),
        Column("Quantity", "quantity"),
        Column("Amount", "amount", money),
        Column("Recovered", "recovered_amount", money),
        Column("Status", "get_status_display"),
    )
    search_fields = ("shortage_number", "employee__full_name", "load__load_number")
    select_related = ("employee", "load")
    filters = (
        ListFilter(
            name="status",
            label="Status",
            options=(*ShortageStatus.choices, ("all", "All")),
            lookups={value: Q(status=value) for value in ShortageStatus.values},
            default="open",
        ),
    )


class ShortageDetailView(DocumentDetailView):
    model = EmployeeShortage
    nav_key = "shortages"
    list_url_name = "route_sales:shortage_list"

    def status(self):
        return (
            self.object.get_status_display(),
            "warn" if self.object.status == ShortageStatus.OPEN else "muted",
        )

    def document_fields(self):
        shortage = self.object
        return [
            ("Salesman", str(shortage.employee)),
            (
                "Load",
                link(shortage.load.load_number, reverse("route_sales:load_detail", args=[shortage.load_id])),
            ),
            ("Settlement", shortage.settlement.settlement_number),
            ("Kind", shortage.get_shortage_type_display()),
            ("Item", str(shortage.product_variant or shortage.container_type or "")),
            ("Quantity", quantity(shortage.quantity) if shortage.quantity is not None else ""),
            ("Amount", money(shortage.amount)),
            ("Recovered through payroll", money(shortage.recovered_amount)),
            ("Outstanding", money(shortage.outstanding) if shortage.status == ShortageStatus.OPEN else ""),
            (
                "Waived by",
                f"{shortage.waived_by} on {when(shortage.waived_at)}" if shortage.waived_by else "",
            ),
            ("Waiver reason", shortage.waiver_reason),
        ]

    def document_actions(self):
        if self.object.status == ShortageStatus.OPEN and self.request.user.has_perm(
            "route_sales.waive_employeeshortage"
        ):
            return [
                Action(
                    "Waive shortage",
                    reverse("route_sales:shortage_waive", args=[self.object.pk]),
                    style="danger",
                    needs_reason=True,
                    reason_label="Reason for the waiver",
                )
            ]
        return []


class WaiveShortageView(DocumentActionView):
    model = EmployeeShortage
    permission_required = "route_sales.waive_employeeshortage"
    errors = (RouteError,)
    success_message = "Shortage {document.shortage_number} waived."
    detail_url_name = "route_sales:shortage_detail"

    def perform(self, document, reason):
        return waive_shortage(document, user=self.request.user, reason=reason, request=self.request)
