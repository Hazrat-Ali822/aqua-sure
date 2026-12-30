"""Management reports (SRS section 9). Read-only; every figure comes from posted records."""

from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.mixins import LoginRequiredMixin, PermissionRequiredMixin, UserPassesTestMixin
from django.db.models import Case, Count, DecimalField, F, Q, Sum, Value, When
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView

from apps.accounting.models import JournalLine
from apps.accounting.services import account_for
from apps.catalog.models import ProductVariant
from apps.core.formats import show_date
from apps.core.numbers import ZERO, round_money
from apps.core.periods import period_links
from apps.core.tables import Col, Report, Table, csv_response, html_rows, link
from apps.customers.models import Customer
from apps.employees.models import Employee
from apps.expenses.models import Expense, ExpenseStatus, PaymentMode
from apps.inventory.models import MovementType, StockBalance, StockMovementLine, WarehouseType
from apps.materials.models import RawMaterial
from apps.payments.models import CustomerPayment
from apps.payroll.models import ItemCategory, Payroll, PayrollItem, PayrollStatus
from apps.production.models import BatchStatus, CheckResult, ProductionBatch
from apps.route_sales.models import OPEN_LOAD_STATUSES, LoadStatus, SalesmanLoad
from apps.sales.models import SalesChannel, SalesInvoice, SalesInvoiceItem, SalesReturn, SalesReturnItem
from apps.suppliers.models import Supplier

from .forms import DateRangeForm, ReportForm, RouteForm, SalesForm, StockForm

AMOUNT = DecimalField(max_digits=16, decimal_places=3)
ROW_LIMIT = 2000


def total(values) -> Decimal:
    return sum((value or ZERO for value in values), ZERO)


def percent(part: Decimal, whole: Decimal) -> Decimal | None:
    return (part / whole * 100) if whole else None


def sum_if(condition: Q, field: str):
    return Sum(Case(When(condition, then=F(field)), default=Value(ZERO), output_field=AMOUNT))


class ReportView(LoginRequiredMixin, PermissionRequiredMixin, TemplateView):
    """A report page with filters, a CSV download of the same figures, and a row limit."""

    template_name = "reports/report.html"
    slug = ""
    title = ""
    description = ""
    form_class: type[ReportForm] | None = DateRangeForm

    def build(self, form) -> Report:
        raise NotImplementedError

    def get(self, request, *args, **kwargs):
        form = self.form_class(request.GET or None) if self.form_class else None
        if form is not None and form.is_bound and not form.is_valid():
            report = Report(notes=["Correct the filters to see the report."])
        else:
            report = self.build(form)
        if request.GET.get("format") == "csv":
            return csv_response(self.slug, report)
        params = request.GET.copy()
        params["format"] = "csv"
        return self.render_to_response(
            {
                "nav_key": "reports",
                "title": self.title,
                "description": self.description,
                "form": form,
                "summary": report.summary,
                "notes": report.notes,
                "tables": [html_rows(table) for table in report.tables],
                "csv_url": f"?{params.urlencode()}",
                "periods": self.period_links(form),
                "custom": self.is_custom(form),
            }
        )

    def period_links(self, form) -> list[dict]:
        """One-click periods that keep the other filters (group by, salesman, godown)."""
        if not isinstance(form, DateRangeForm):
            return []
        current = None if form.is_bound and not form.is_valid() else form.dates()
        # Staff cost goes by salary month, so a day or two would show nothing.
        only = ("This month", "Last month") if isinstance(form, PayrollReportForm) else ()
        return period_links(self.request.GET, current, only=only)

    def is_custom(self, form) -> bool:
        """The From and To shown match none of the one-click periods."""
        return not any(link["current"] for link in self.period_links(form))


def limited(rows: list, report: Report) -> list:
    if len(rows) > ROW_LIMIT:
        report.notes.append(f"Only the first {ROW_LIMIT} rows are shown. Choose a shorter period.")
        return rows[:ROW_LIMIT]
    return rows


# ---- Sales --------------------------------------------------------------------------------------


class SalesReportView(ReportView):
    permission_required = "reports.view_sales_report"
    slug = "sales"
    title = "Sales and profit"
    description = (
        "What was sold, less returns, what those goods cost, and the profit made on them. "
        "These agree with the profit and loss."
    )
    form_class = SalesForm
    GROUP_FIELDS = {
        "product": ("product_variant", "invoice_item__product_variant"),
        "customer": ("invoice__customer", "sales_return__customer"),
        "salesman": ("invoice__salesman", "invoice_item__invoice__salesman"),
        "channel": ("invoice__channel", "invoice_item__invoice__channel"),
        "day": ("invoice__invoice_date", "sales_return__return_date"),
    }

    def labels(self, group: str, keys) -> dict:
        keys = [key for key in keys if key is not None]
        if group == "product":
            variants = ProductVariant.objects.filter(pk__in=keys).select_related("product", "capacity_unit")
            return {variant.pk: str(variant) for variant in variants}
        if group == "customer":
            return dict(Customer.objects.filter(pk__in=keys).values_list("pk", "name"))
        if group == "salesman":
            return dict(Employee.objects.filter(pk__in=keys).values_list("pk", "full_name"))
        if group == "channel":
            return dict(SalesChannel.choices)
        return {key: key for key in keys}

    def build(self, form):
        start, end = form.dates()
        group = form.value("group_by")
        sale_key, return_key = self.GROUP_FIELDS[group]
        sales = (
            SalesInvoiceItem.objects.filter(invoice__invoice_date__range=(start, end))
            .values(sale_key)
            .annotate(
                qty=Sum("quantity"),
                amount=Sum("line_total"),
                cost=Sum("cost_total"),
                invoices=Count("invoice", distinct=True),
            )
            .order_by()
        )
        returns = (
            SalesReturnItem.objects.filter(sales_return__return_date__range=(start, end))
            .values(return_key)
            .annotate(qty=Sum("quantity"), amount=Sum("credit_amount"), cost=Sum("cost_amount"))
            .order_by()
        )
        figures = defaultdict(lambda: defaultdict(lambda: ZERO))
        for row in sales:
            entry = figures[row[sale_key]]
            entry["invoices"] = row["invoices"]
            entry["qty"], entry["sales"], entry["cost"] = row["qty"], row["amount"], row["cost"]
        for row in returns:
            entry = figures[row[return_key]]
            entry["ret_qty"], entry["returns"], entry["ret_cost"] = row["qty"], row["amount"], row["cost"]
        names = self.labels(group, figures)
        rows = []
        for key, entry in figures.items():
            net = entry["sales"] - entry["returns"]
            cost = entry["cost"] - entry["ret_cost"]
            label = names.get(key, "No salesman (counter sales)" if group == "salesman" else str(key))
            rows.append(
                [
                    label,
                    entry["invoices"] or 0,
                    entry["qty"],
                    entry["sales"],
                    entry["ret_qty"],
                    entry["returns"],
                    net,
                    cost,
                    net - cost,
                    percent(net - cost, net),
                ]
            )
        if group == "day":
            rows.sort(key=lambda row: row[0])
        else:
            rows.sort(key=lambda row: (-row[6], str(row[0])))
        report = Report()
        net, cost = total(row[6] for row in rows), total(row[7] for row in rows)
        report.summary = [
            ("Period", f"{show_date(start)} to {show_date(end)}"),
            ("Net sales", f"PKR {net:,.2f}"),
            ("Earned on bottles", f"PKR {net - cost:,.2f}"),
        ]
        group_label = dict(SalesForm.GROUPS)[group]
        report.tables.append(
            Table(
                f"By {group_label.lower()}",
                [
                    Col(group_label),
                    Col("Sales made", "int"),
                    Col("Qty sold", "qty"),
                    Col("Sales", "money"),
                    Col("Qty returned", "qty"),
                    Col("Returns", "money"),
                    Col("Net sales", "money"),
                    Col("Cost", "money"),
                    Col("Earned on bottles", "money"),
                    Col("Earned %", "pct"),
                ],
                limited(rows, report),
                footer=[
                    "Total",
                    "",
                    total(row[2] for row in rows),
                    total(row[3] for row in rows),
                    total(row[4] for row in rows),
                    total(row[5] for row in rows),
                    net,
                    cost,
                    net - cost,
                    percent(net - cost, net),
                ],
            )
        )
        return report


# ---- Receivables and payables -------------------------------------------------------------------

BUCKETS = ("Not yet due", "1-30 days", "31-60 days", "61-90 days", "Over 90 days")


class ReceivablesReportView(ReportView):
    permission_required = "reports.view_receivables_report"
    slug = "receivables-ageing"
    title = "Money to collect"
    description = (
        "What each customer owes today and how late it is, less money and return credit not yet used "
        "on a sale."
    )
    form_class = None

    def build(self, form):
        today = timezone.localdate()
        due = F("total") - F("settled_amount")
        conditions = [
            Q(due_date__gte=today),
            Q(due_date__lt=today, due_date__gte=today - timedelta(days=30)),
            Q(due_date__lt=today - timedelta(days=30), due_date__gte=today - timedelta(days=60)),
            Q(due_date__lt=today - timedelta(days=60), due_date__gte=today - timedelta(days=90)),
            Q(due_date__lt=today - timedelta(days=90)),
        ]
        open_invoices = (
            SalesInvoice.objects.filter(total__gt=F("settled_amount"))
            .values("customer")
            .annotate(
                **{
                    f"b{index}": Sum(
                        Case(When(condition, then=due), default=Value(ZERO), output_field=AMOUNT)
                    )
                    for index, condition in enumerate(conditions)
                }
            )
            .order_by()
        )
        owed = {row["customer"]: [row[f"b{index}"] for index in range(len(BUCKETS))] for row in open_invoices}
        credits = defaultdict(lambda: ZERO)
        for model, amount in ((CustomerPayment, "amount"), (SalesReturn, "credit_amount")):
            unapplied = (
                model.objects.filter(**{f"{amount}__gt": F("allocated_amount")})
                .values("customer")
                .annotate(value=Sum(F(amount) - F("allocated_amount")))
                .order_by()
            )
            for row in unapplied:
                credits[row["customer"]] += row["value"]
        customers = Customer.objects.filter(pk__in=set(owed) | set(credits)).order_by("name")
        rows = []
        for customer in customers:
            buckets = owed.get(customer.pk, [ZERO] * len(BUCKETS))
            due_total = total(buckets)
            balance = due_total - credits[customer.pk]
            status = "Over limit" if balance > customer.credit_limit else ""
            rows.append(
                [
                    link(customer.name, reverse("payments:account_detail", args=[customer.pk])),
                    *buckets,
                    due_total,
                    credits[customer.pk],
                    balance,
                    customer.credit_limit,
                    status,
                ]
            )
        report = Report()
        balance = total(row[8] for row in rows)
        report.summary = [("As of", show_date(today)), ("Total to collect", f"PKR {balance:,.2f}")]
        report.tables.append(
            Table(
                "Customers",
                [
                    Col("Customer"),
                    *(Col(label, "money") for label in BUCKETS),
                    Col("Total due", "money"),
                    Col("Credit not used", "money"),
                    Col("Balance", "money"),
                    Col("Credit limit", "money"),
                    Col("Status"),
                ],
                limited(rows, report),
                footer=["Total", *(total(row[index] for row in rows) for index in range(1, 9)), "", ""],
                empty="No customer owes anything or holds credit.",
            )
        )
        return report


class PayablesReportView(ReportView):
    permission_required = "reports.view_payables_report"
    slug = "payables-ageing"
    title = "Money we owe"
    description = (
        "What we owe each supplier for stock received, and how old it is. Payments count against the "
        "oldest stock first."
    )
    form_class = None

    def build(self, form):
        today = timezone.localdate()
        lines = (
            JournalLine.objects.filter(account=account_for("accounts_payable"))
            .values_list("supplier", "entry__entry_date", "debit", "credit")
            .order_by("supplier", "entry__entry_date", "id")
        )
        received, paid = defaultdict(list), defaultdict(lambda: ZERO)
        for supplier_id, entry_date, debit_amount, credit_amount in lines:
            if credit_amount:
                received[supplier_id].append([entry_date, credit_amount])
            else:
                paid[supplier_id] += debit_amount
        suppliers = Supplier.objects.filter(pk__in=set(received) | set(paid)).order_by("name")
        rows = []
        for supplier in suppliers:
            remaining_payment = paid[supplier.pk]
            buckets = [ZERO] * 4
            for entry_date, amount in received[supplier.pk]:
                applied = min(amount, remaining_payment)
                remaining_payment -= applied
                open_amount = amount - applied
                if open_amount:
                    age = (today - entry_date).days
                    buckets[0 if age <= 30 else 1 if age <= 60 else 2 if age <= 90 else 3] += open_amount
            owed = total(buckets)
            rows.append([supplier.name, *buckets, owed, remaining_payment])
        report = Report()
        report.summary = [
            ("As of", show_date(today)),
            ("Total owed", f"PKR {total(row[5] for row in rows):,.2f}"),
            ("Advances paid", f"PKR {total(row[6] for row in rows):,.2f}"),
        ]
        report.tables.append(
            Table(
                "Suppliers",
                [
                    Col("Supplier"),
                    Col("0-30 days", "money"),
                    Col("31-60 days", "money"),
                    Col("61-90 days", "money"),
                    Col("Over 90 days", "money"),
                    Col("Owed", "money"),
                    Col("Advance paid", "money"),
                ],
                limited(rows, report),
                footer=["Total", *(total(row[index] for row in rows) for index in range(1, 7))],
                empty="Nothing is owed to suppliers.",
            )
        )
        return report


# ---- Routes ------------------------------------------------------------------------------------------


class RouteReportView(ReportView):
    permission_required = "reports.view_route_report"
    slug = "route-settlement"
    title = "Salesman cash check"
    description = (
        "Each load in the period: what was loaded, sold, returned, damaged and short, and the cash "
        "collected, spent on the route, expected and handed over."
    )
    form_class = RouteForm

    def build(self, form):
        start, end = form.dates()
        loads = (
            SalesmanLoad.objects.filter(load_date__range=(start, end))
            .exclude(status__in=[LoadStatus.DRAFT, LoadStatus.CANCELLED])
            .select_related("salesman", "settlement")
            .annotate(
                loaded=Sum("items__loaded_qty"),
                sold=Sum("items__sold_qty"),
                returned=Sum("items__returned_qty"),
                damaged=Sum("items__damaged_qty"),
                short=Sum("items__short_qty"),
            )
            .order_by("load_date", "load_number")
        )
        salesman = form.value("salesman")
        if salesman is not None:
            loads = loads.filter(salesman=salesman)
        rows = []
        for load in loads[: ROW_LIMIT + 1]:
            settlement = getattr(load, "settlement", None)
            settled = settlement is not None and settlement.settled_at is not None
            cash = settlement.cash_collected if settled else None
            spent = settlement.route_expenses if settled else None
            rows.append(
                [
                    load.load_date,
                    link(load.load_number, reverse("route_sales:load_detail", args=[load.pk])),
                    load.salesman.full_name,
                    load.get_status_display(),
                    load.loaded,
                    load.sold,
                    load.returned,
                    load.damaged,
                    load.short,
                    cash,
                    spent,
                    (cash - spent) if settled else None,
                    settlement.cash_handed_over if settled else None,
                    settlement.cash_difference if settled else None,
                ]
            )
        report = Report(notes=["Cash figures appear once the load's cash is settled."])
        report.tables.append(
            Table(
                "Loads",
                [
                    Col("Date", "date"),
                    Col("Load"),
                    Col("Salesman"),
                    Col("Status"),
                    Col("Loaded", "qty"),
                    Col("Sold", "qty"),
                    Col("Returned", "qty"),
                    Col("Damaged", "qty"),
                    Col("Short", "qty"),
                    Col("Cash collected", "money"),
                    Col("Route expenses", "money"),
                    Col("Expected", "money"),
                    Col("Handed over", "money"),
                    Col("Difference", "money"),
                ],
                limited(rows, report),
                footer=["Total", "", "", "", *(total(row[index] for row in rows) for index in range(4, 14))],
                empty="No loads in this period.",
            )
        )
        return report


class VehicleStockReportView(ReportView):
    permission_required = "reports.view_route_report"
    slug = "vehicle-stock"
    title = "Stock in vehicles"
    description = "What is in each vehicle right now, with the open load and salesman."
    form_class = None

    def build(self, form):
        loads = {
            load.vehicle_location_id: load
            for load in SalesmanLoad.objects.filter(status__in=OPEN_LOAD_STATUSES).select_related("salesman")
        }
        balances = (
            StockBalance.objects.filter(
                warehouse__warehouse_type=WarehouseType.VEHICLE, quantity_on_hand__gt=0
            )
            .select_related("warehouse", "product_variant__product", "product_variant__capacity_unit")
            .order_by("warehouse__name", "product_variant__sku")
        )
        rows = []
        for balance in balances:
            load = loads.get(balance.warehouse_id)
            rows.append(
                [
                    balance.warehouse.name,
                    link(load.load_number, reverse("route_sales:load_detail", args=[load.pk]))
                    if load
                    else "",
                    load.salesman.full_name if load else "",
                    str(balance.product_variant),
                    balance.quantity_on_hand,
                    balance.total_value,
                ]
            )
        report = Report()
        report.tables.append(
            Table(
                "Vehicles",
                [
                    Col("Vehicle stock location"),
                    Col("Open load"),
                    Col("Salesman"),
                    Col("Product"),
                    Col("Quantity", "qty"),
                    Col("Value at cost", "money"),
                ],
                rows,
                footer=["Total", "", "", "", total(row[4] for row in rows), total(row[5] for row in rows)],
                empty="No stock is on any vehicle.",
            )
        )
        return report


# ---- Production and stock ----------------------------------------------------------------------------


class ProductionReportView(ReportView):
    permission_required = "reports.view_production_report"
    slug = "production"
    title = "Bottles made"
    description = "Bottles made in the period: good, bad, material cost and failed checks."

    def build(self, form):
        start, end = form.dates()
        batches = (
            ProductionBatch.objects.filter(status=BatchStatus.COMPLETED, production_date__range=(start, end))
            .select_related("product_variant__product", "product_variant__capacity_unit")
            .annotate(failed=Count("quality_checks", filter=Q(quality_checks__result=CheckResult.FAIL)))
            .order_by("production_date", "batch_number")
        )
        rows = [
            [
                batch.production_date,
                link(batch.batch_number, reverse("production:batch_detail", args=[batch.pk])),
                str(batch.product_variant),
                batch.planned_qty,
                batch.actual_qty,
                batch.accepted_qty,
                batch.rejected_qty,
                percent(batch.accepted_qty, batch.actual_qty),
                batch.material_cost,
                batch.unit_cost,
                batch.failed,
            ]
            for batch in batches[: ROW_LIMIT + 1]
        ]
        report = Report()
        actual, accepted = total(row[4] for row in rows), total(row[5] for row in rows)
        report.summary = [
            ("Batches", str(len(rows))),
            ("Overall yield", f"{percent(accepted, actual) or 0:.1f}%"),
        ]
        report.tables.append(
            Table(
                "Batches",
                [
                    Col("Date", "date"),
                    Col("Batch"),
                    Col("Product"),
                    Col("Planned", "qty"),
                    Col("Actual", "qty"),
                    Col("Accepted", "qty"),
                    Col("Rejected", "qty"),
                    Col("Yield", "pct"),
                    Col("Material cost", "money"),
                    Col("Cost per unit", "money"),
                    Col("Failed checks", "int"),
                ],
                limited(rows, report),
                footer=[
                    "Total",
                    "",
                    "",
                    total(row[3] for row in rows),
                    actual,
                    accepted,
                    total(row[6] for row in rows),
                    percent(accepted, actual),
                    total(row[8] for row in rows),
                    "",
                    sum(row[10] for row in rows),
                ],
                empty="No batches were completed in this period.",
            )
        )
        return report


class StockMovementReportView(ReportView):
    permission_required = "reports.view_stock_report"
    slug = "stock-movement"
    title = "Stock history"
    description = (
        "Opening stock, stock in, stock out and closing stock for each item, in quantity and value at "
        "cost. For all locations together, transfers between locations are left out because they "
        "cancel out."
    )
    form_class = StockForm

    def build(self, form):
        start, end = form.dates()
        lines = StockMovementLine.objects.all()
        warehouse = form.value("warehouse")
        if warehouse is not None:
            lines = lines.filter(movement__warehouse=warehouse)
        else:
            lines = lines.exclude(
                movement__movement_type__in=[MovementType.TRANSFER_IN, MovementType.TRANSFER_OUT]
            )
        keys = ("product_variant", "raw_material")
        coming_in, going_out = Q(qty_in__gt=0), Q(qty_out__gt=0)
        opening = (
            lines.filter(movement__movement_date__lt=start)
            .values(*keys)
            .annotate(
                qty=Sum("qty_in") - Sum("qty_out"),
                value=sum_if(coming_in, "total_cost") - sum_if(going_out, "total_cost"),
            )
            .order_by()
        )
        within = (
            lines.filter(movement__movement_date__range=(start, end))
            .values(*keys)
            .annotate(
                in_qty=Sum("qty_in"),
                out_qty=Sum("qty_out"),
                in_value=sum_if(coming_in, "total_cost"),
                out_value=sum_if(going_out, "total_cost"),
            )
            .order_by()
        )
        figures = defaultdict(lambda: defaultdict(lambda: ZERO))
        for row in opening:
            entry = figures[(row["product_variant"], row["raw_material"])]
            entry["qty"], entry["value"] = row["qty"], row["value"]
        for row in within:
            entry = figures[(row["product_variant"], row["raw_material"])]
            for name in ("in_qty", "out_qty", "in_value", "out_value"):
                entry[name] = row[name]
        variants = {
            variant.pk: str(variant)
            for variant in ProductVariant.objects.filter(
                pk__in=[key[0] for key in figures if key[0]]
            ).select_related("product", "capacity_unit")
        }
        materials = {
            material.pk: str(material)
            for material in RawMaterial.objects.filter(pk__in=[key[1] for key in figures if key[1]])
        }
        rows = []
        for (variant_id, material_id), entry in figures.items():
            closing_qty = entry["qty"] + entry["in_qty"] - entry["out_qty"]
            closing_value = entry["value"] + entry["in_value"] - entry["out_value"]
            if not any((entry["qty"], entry["in_qty"], entry["out_qty"], closing_qty)):
                continue
            rows.append(
                [
                    variants.get(variant_id) if variant_id else materials.get(material_id),
                    "Product" if variant_id else "Material",
                    entry["qty"],
                    round_money(entry["value"]),
                    entry["in_qty"],
                    round_money(entry["in_value"]),
                    entry["out_qty"],
                    round_money(entry["out_value"]),
                    closing_qty,
                    round_money(closing_value),
                ]
            )
        rows.sort(key=lambda row: (row[1], row[0] or ""))
        report = Report()
        report.tables.append(
            Table(
                "Items",
                [
                    Col("Item"),
                    Col("Kind"),
                    Col("Opening qty", "qty"),
                    Col("Opening value", "money"),
                    Col("In qty", "qty"),
                    Col("In value", "money"),
                    Col("Out qty", "qty"),
                    Col("Out value", "money"),
                    Col("Closing qty", "qty"),
                    Col("Closing value", "money"),
                ],
                limited(rows, report),
                footer=[
                    "Total",
                    "",
                    "",
                    *(total(row[index] for row in rows) for index in (3,)),
                    "",
                    total(row[5] for row in rows),
                    "",
                    total(row[7] for row in rows),
                    "",
                    total(row[9] for row in rows),
                ],
                empty="No stock movements up to the end of this period.",
            )
        )
        return report


# ---- Expenses and payroll ------------------------------------------------------------------------------


class ExpenseReportView(ReportView):
    permission_required = "reports.view_expense_report"
    slug = "expenses"
    title = "Expenses by type"
    description = (
        "Approved expenses in the period by type, with how much came from route cash or is still to be paid."
    )

    def build(self, form):
        start, end = form.dates()
        rows_qs = (
            Expense.objects.filter(status=ExpenseStatus.APPROVED, expense_date__range=(start, end))
            .values("category__name", "category__expense_account__code")
            .annotate(
                count=Count("id"),
                total_amount=Sum("amount"),
                route=sum_if(Q(payment_mode=PaymentMode.ROUTE_CASH), "amount"),
                payable=sum_if(Q(is_paid=False), "amount"),
            )
            .order_by("-total_amount")
        )
        rows = [
            [
                row["category__name"],
                row["category__expense_account__code"],
                row["count"],
                row["total_amount"],
                round_money(row["route"]),
                round_money(row["payable"]),
            ]
            for row in rows_qs
        ]
        report = Report()
        report.summary = [("Total expenses", f"PKR {total(row[3] for row in rows):,.2f}")]
        report.tables.append(
            Table(
                "Categories",
                [
                    Col("Category"),
                    Col("Account"),
                    Col("Expenses", "int"),
                    Col("Amount", "money"),
                    Col("Paid from route cash", "money"),
                    Col("Still to pay", "money"),
                ],
                rows,
                footer=[
                    "Total",
                    "",
                    sum(row[2] for row in rows),
                    *(total(row[i] for row in rows) for i in (3, 4, 5)),
                ],
                empty="No approved expenses in this period.",
            )
        )
        return report


def year_start():
    return timezone.localdate().replace(month=1, day=1)


class PayrollReportForm(DateRangeForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["start"].initial = year_start
        self.fields["start"].label = "Periods from"
        self.fields["end"].label = "Periods to"


class EmployeeCostReportView(ReportView):
    permission_required = "reports.view_payroll_report"
    slug = "employee-cost"
    title = "Staff cost"
    description = "Pay of each employee, from approved and paid salaries of the chosen months."
    form_class = PayrollReportForm

    def build(self, form):
        start, end = form.dates()
        payrolls = Payroll.objects.filter(
            period__start_date__range=(start, end), status__in=[PayrollStatus.APPROVED, PayrollStatus.PAID]
        )
        commission = dict(
            PayrollItem.objects.filter(payroll__in=payrolls)
            .values("payroll__employee")
            .annotate(
                value=sum_if(Q(category=ItemCategory.COMMISSION), "amount")
                - sum_if(Q(category=ItemCategory.COMMISSION_CLAWBACK), "amount")
            )
            .values_list("payroll__employee", "value")
            .order_by()
        )
        rows_qs = (
            payrolls.values("employee", "employee__full_name", "employee__employee_code")
            .annotate(
                count=Count("id"),
                earnings=Sum("total_earnings"),
                deductions=Sum("total_deductions"),
                net=Sum("net_pay"),
                unpaid=sum_if(Q(status=PayrollStatus.APPROVED), "net_pay"),
            )
            .order_by("employee__full_name")
        )
        rows = [
            [
                f"{row['employee__full_name']} ({row['employee__employee_code']})",
                row["count"],
                row["earnings"],
                round_money(commission.get(row["employee"], ZERO)),
                row["deductions"],
                row["net"],
                round_money(row["unpaid"]),
            ]
            for row in rows_qs
        ]
        report = Report()
        report.summary = [("Gross pay", f"PKR {total(row[2] for row in rows):,.2f}")]
        report.tables.append(
            Table(
                "Employees",
                [
                    Col("Employee"),
                    Col("Payrolls", "int"),
                    Col("Gross pay", "money"),
                    Col("Of which commission", "money"),
                    Col("Deductions", "money"),
                    Col("Net pay", "money"),
                    Col("Not yet paid", "money"),
                ],
                rows,
                footer=[
                    "Total",
                    sum(row[1] for row in rows),
                    *(total(row[i] for row in rows) for i in range(2, 7)),
                ],
                empty="No approved payrolls for these periods.",
            )
        )
        return report


# ---- Index ----------------------------------------------------------------------------------------------

REPORTS = (
    (
        "Sales and profit",
        "reports:sales",
        "reports.view_sales_report",
        "What sold, and the profit on it.",
    ),
    (
        "Money to collect",
        "reports:receivables",
        "reports.view_receivables_report",
        "Which customers owe us, and how late.",
    ),
    (
        "Money we owe",
        "reports:payables",
        "reports.view_payables_report",
        "Which suppliers we owe, and for how long.",
    ),
    (
        "Salesman cash check",
        "reports:route",
        "reports.view_route_report",
        "For each load: sold, returned, short, and the cash handed over.",
    ),
    (
        "Stock in vehicles",
        "reports:vehicle_stock",
        "reports.view_route_report",
        "What is in the vehicles right now.",
    ),
    (
        "Bottles made",
        "reports:production",
        "reports.view_production_report",
        "How many bottles were made, and how many were bad.",
    ),
    (
        "Stock history",
        "reports:stock_movement",
        "reports.view_stock_report",
        "Stock at the start, in, out, and what is left.",
    ),
    (
        "Expenses by type",
        "reports:expenses",
        "reports.view_expense_report",
        "Where the money was spent.",
    ),
    (
        "Staff cost",
        "reports:employee_cost",
        "reports.view_payroll_report",
        "What each employee cost in salary and commission.",
    ),
)


# One picture for each report on the Reports page.
REPORT_ICONS = {
    "reports:sales": "tag",
    "reports:receivables": "users",
    "reports:payables": "store",
    "reports:route": "route",
    "reports:vehicle_stock": "truck",
    "reports:production": "flask",
    "reports:stock_movement": "exchange",
    "reports:expenses": "clipboard",
    "reports:employee_cost": "user",
}


class ReportIndexView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    """The reports the user may open; users with none are refused, whatever the method."""

    template_name = "reports/index.html"
    http_method_names = ["get"]

    def available(self) -> list[dict]:
        user = self.request.user
        return [
            {"title": title, "url": reverse(name), "about": about, "icon": REPORT_ICONS.get(name, "list")}
            for title, name, perm, about in REPORTS
            if user.has_perm(perm)
        ]

    def test_func(self) -> bool:
        return bool(self.available())

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context.update({"nav_key": "reports", "reports": self.available()})
        return context
