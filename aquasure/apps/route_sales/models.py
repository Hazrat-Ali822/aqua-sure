"""Salesman loads, route drops, end-of-day settlement and salesman shortages
(SRS 5.11 FR-065 to FR-080, workflow 6.6, BR-011 to BR-015; ERD 4.8 and 4.11).

Every delivery is a drop on a load: a trip by one vehicle with one responsible salesman. Stock
issued to a load moves to the vehicle's stock location and stays company stock until a drop
delivers it (BR-012). Sold quantity, empties collected and expected cash are always derived from
posted drops, never typed in (BR-013).
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.fields import MONEY, QUANTITY
from apps.core.immutable import ImmutableModel
from apps.core.models import TimeStampedModel
from apps.core.numbers import ZERO


class LoadStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    ISSUED = "issued", "Issued, awaiting salesman"
    ON_ROUTE = "on_route", "On route"
    CHECKED_IN = "checked_in", "Checked in, cash pending"
    SETTLED = "settled", "Settled"
    CANCELLED = "cancelled", "Cancelled"


# A salesman and a vehicle stock location have at most one open load at a time (FR-068).
OPEN_LOAD_STATUSES = (LoadStatus.ISSUED, LoadStatus.ON_ROUTE, LoadStatus.CHECKED_IN)
# Stock may be issued (first issue or top-up) and orders planned until the load is checked in.
LOADING_STATUSES = (LoadStatus.DRAFT, LoadStatus.ISSUED, LoadStatus.ON_ROUTE)


class SalesmanLoad(TimeStampedModel):
    load_number = models.CharField(max_length=20, unique=True, editable=False)
    load_date = models.DateField()
    salesman = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="loads")
    driver = models.ForeignKey(
        "employees.Employee", null=True, blank=True, on_delete=models.PROTECT, related_name="driven_loads"
    )
    vehicle_location = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="vehicle stock location",
        help_text="The vehicle's stock location; it identifies the vehicle.",
    )
    source_warehouse = models.ForeignKey(
        "inventory.Warehouse",
        on_delete=models.PROTECT,
        related_name="+",
        help_text="Stock is issued from here, and good returns go back here.",
    )
    route_area = models.CharField("route or area", max_length=120, blank=True)
    status = models.CharField(max_length=20, choices=LoadStatus.choices, default=LoadStatus.DRAFT)
    remarks = models.TextField(max_length=1000, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", editable=False
    )
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        editable=False,
    )
    issued_at = models.DateTimeField(null=True, blank=True, editable=False)
    # When the salesman accepted the load and left (FR-066).
    accepted_at = models.DateTimeField(null=True, blank=True, editable=False)

    class Meta:
        ordering = ["-load_date", "-id"]
        permissions = [
            ("issue_salesmanload", "Can issue stock to salesman loads"),
            ("check_in_salesmanload", "Can check in returned stock and empties"),
            ("settle_salesmanload", "Can settle salesman cash"),
            ("manage_all_loads", "Can see every load and record drops on any load"),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(status__in=LoadStatus.values), name="route_load_status_valid"),
            models.UniqueConstraint(
                fields=["salesman"],
                condition=Q(status__in=OPEN_LOAD_STATUSES),
                name="route_one_open_load_per_salesman",
                violation_error_message="This salesman already has an open load.",
            ),
            models.UniqueConstraint(
                fields=["vehicle_location"],
                condition=Q(status__in=OPEN_LOAD_STATUSES),
                name="route_one_open_load_per_vehicle",
                violation_error_message="This vehicle already has an open load.",
            ),
            models.CheckConstraint(
                condition=Q(status__in=[LoadStatus.DRAFT, LoadStatus.CANCELLED])
                | Q(issued_by__isnull=False, issued_at__isnull=False),
                name="route_load_issued_has_issuer",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.load_number} ({self.salesman.full_name})"

    @property
    def vehicle(self):
        return self.vehicle_location.vehicle

    @property
    def is_editable(self) -> bool:
        return self.status == LoadStatus.DRAFT

    def crew_user_ids(self) -> set[int]:
        """Sign-in accounts of the salesman and the driver."""
        return {person.user_id for person in (self.salesman, self.driver) if person and person.user_id}

    def takes_deliveries_from(self, user) -> bool:
        """On the road, or issued and ``user`` is its salesman: their first delivery accepts it."""
        if self.status == LoadStatus.ON_ROUTE:
            return True
        return self.status == LoadStatus.ISSUED and self.salesman.user_id == user.pk

    def visible_to(self, user) -> bool:
        return user.has_perm("route_sales.manage_all_loads") or user.pk in self.crew_user_ids()


class SalesmanLoadItem(models.Model):
    """Per product size: loaded (issue plus top-ups), sold (from posted drops), and the check-in count.

    After check-in, loaded = sold + returned + damaged + short (BR-011).
    """

    load = models.ForeignKey(SalesmanLoad, on_delete=models.PROTECT, related_name="items")
    product_variant = models.ForeignKey("catalog.ProductVariant", on_delete=models.PROTECT, related_name="+")
    loaded_qty = models.DecimalField(**QUANTITY, default=ZERO)
    sold_qty = models.DecimalField(**QUANTITY, default=ZERO)
    returned_qty = models.DecimalField("returned good", **QUANTITY, default=ZERO)
    damaged_qty = models.DecimalField(**QUANTITY, default=ZERO)
    short_qty = models.DecimalField(**QUANTITY, default=ZERO)

    class Meta:
        ordering = ["id"]
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(
                fields=["load", "product_variant"], name="route_load_item_unique_variant"
            ),
            models.CheckConstraint(
                condition=Q(
                    loaded_qty__gte=0,
                    sold_qty__gte=0,
                    returned_qty__gte=0,
                    damaged_qty__gte=0,
                    short_qty__gte=0,
                )
                & Q(loaded_qty__gte=F("sold_qty") + F("returned_qty") + F("damaged_qty") + F("short_qty")),
                name="route_load_item_quantities_reconcile",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.product_variant} on {self.load.load_number}"

    @property
    def on_vehicle_qty(self) -> Decimal:
        """Still on the vehicle for this load: loaded, less sold and anything already checked in."""
        return self.loaded_qty - self.sold_qty - self.returned_qty - self.damaged_qty - self.short_qty


class DropStatus(models.TextChoices):
    PLANNED = "planned", "Planned"
    DELIVERED = "delivered", "Delivered"
    NOT_DELIVERED = "not_delivered", "Visited, nothing delivered"
    CANCELLED = "cancelled", "Cancelled"


POSTED_DROP_STATUSES = (DropStatus.DELIVERED, DropStatus.NOT_DELIVERED)


class Delivery(TimeStampedModel):
    """A customer drop on a load (FR-069, FR-074). It may deliver goods (with an invoice), collect
    empties and collect a payment. A planned drop carries a pre-booked order until it is posted."""

    delivery_number = models.CharField("drop number", max_length=20, unique=True, editable=False)
    load = models.ForeignKey(SalesmanLoad, on_delete=models.PROTECT, related_name="drops")
    customer = models.ForeignKey("customers.Customer", on_delete=models.PROTECT, related_name="deliveries")
    order = models.ForeignKey(
        "sales.SalesOrder", null=True, blank=True, on_delete=models.PROTECT, related_name="deliveries"
    )
    invoice = models.OneToOneField(
        "sales.SalesInvoice", null=True, blank=True, on_delete=models.PROTECT, related_name="drop"
    )
    payment = models.OneToOneField(
        "payments.CustomerPayment", null=True, blank=True, on_delete=models.PROTECT, related_name="drop"
    )
    status = models.CharField(max_length=20, choices=DropStatus.choices)
    # Proof of delivery (FR-074). Signature and photo capture are not offered yet.
    received_by_name = models.CharField("received by", max_length=120, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=1000, blank=True)
    posted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    submission_key = models.UUIDField(null=True, blank=True, unique=True, editable=False)

    class Meta:
        ordering = ["-id"]
        verbose_name = "drop"
        default_permissions = ("view", "add")
        constraints = [
            models.CheckConstraint(condition=Q(status__in=DropStatus.values), name="route_drop_status_valid"),
            models.CheckConstraint(
                condition=~Q(status=DropStatus.PLANNED) | Q(order__isnull=False),
                name="route_planned_drop_has_order",
            ),
            models.CheckConstraint(
                condition=~Q(status__in=POSTED_DROP_STATUSES)
                | Q(delivered_at__isnull=False, posted_by__isnull=False),
                name="route_posted_drop_has_time",
            ),
            models.CheckConstraint(
                condition=~Q(status=DropStatus.DELIVERED) | Q(invoice__isnull=False),
                name="route_delivered_drop_has_invoice",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.delivery_number} ({self.customer.name})"

    @property
    def is_posted(self) -> bool:
        return self.status in POSTED_DROP_STATUSES


class DeliveryItem(ImmutableModel):
    """What was taken to the customer and what happened to it (FR-040, AT-06). Returned (refused at
    the door) and undelivered quantities stay on the vehicle."""

    delivery = models.ForeignKey(Delivery, on_delete=models.PROTECT, related_name="items")
    product_variant = models.ForeignKey("catalog.ProductVariant", on_delete=models.PROTECT, related_name="+")
    order_item = models.ForeignKey(
        "sales.SalesOrderItem", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    dispatched_qty = models.DecimalField(**QUANTITY)
    delivered_qty = models.DecimalField(**QUANTITY)
    returned_qty = models.DecimalField("returned at the door", **QUANTITY)
    undelivered_qty = models.DecimalField(**QUANTITY)

    class Meta:
        ordering = ["id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(
                condition=Q(
                    dispatched_qty__gt=0, delivered_qty__gte=0, returned_qty__gte=0, undelivered_qty__gte=0
                ),
                name="route_drop_item_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(dispatched_qty=F("delivered_qty") + F("returned_qty") + F("undelivered_qty")),
                name="route_drop_item_reconciles",
            ),
        ]


class SalesmanLoadContainer(models.Model):
    """Per container type, at check-in: full containers given and empties collected on the load
    (derived from drops), and the count of empties handed in. collected = returned + damaged + short."""

    load = models.ForeignKey(SalesmanLoad, on_delete=models.PROTECT, related_name="containers")
    container_type = models.ForeignKey("catalog.ContainerType", on_delete=models.PROTECT, related_name="+")
    issued_qty = models.PositiveIntegerField(default=0)
    collected_qty = models.PositiveIntegerField(default=0)
    returned_qty = models.PositiveIntegerField("empties handed in", default=0)
    damaged_qty = models.PositiveIntegerField(default=0)
    short_qty = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]
        default_permissions = ()
        constraints = [
            models.UniqueConstraint(fields=["load", "container_type"], name="route_load_container_unique"),
            models.CheckConstraint(
                condition=Q(collected_qty=F("returned_qty") + F("damaged_qty") + F("short_qty")),
                name="route_load_container_reconciles",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.container_type} on {self.load.load_number}"


class SettlementStatus(models.TextChoices):
    CHECKED_IN = "checked_in", "Stock checked in, cash pending"
    SETTLED = "settled", "Settled"


class SalesmanSettlement(TimeStampedModel):
    """End-of-day settlement of one load (FR-075 to FR-080). The storekeeper checks in stock and
    empties; then the cashier or accountant receives the cash. Settling locks the load."""

    settlement_number = models.CharField(max_length=20, unique=True, editable=False)
    load = models.OneToOneField(SalesmanLoad, on_delete=models.PROTECT, related_name="settlement")
    status = models.CharField(
        max_length=20, choices=SettlementStatus.choices, default=SettlementStatus.CHECKED_IN
    )
    damaged_location = models.ForeignKey(
        "inventory.Warehouse", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    stock_checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    stock_checked_at = models.DateTimeField()
    # Cash part (FR-077). Expected cash is the cash collected on the load's drops.
    cash_collected = models.DecimalField(**MONEY, null=True, blank=True)
    non_cash_collected = models.DecimalField(**MONEY, null=True, blank=True)
    # Approved expenses the salesman paid from the collected cash (FR-077).
    route_expenses = models.DecimalField(**MONEY, null=True, blank=True)
    cash_handed_over = models.DecimalField(**MONEY, null=True, blank=True)
    cash_difference = models.DecimalField(**MONEY, null=True, blank=True)
    cash_received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    settled_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(max_length=1000, blank=True)

    class Meta:
        ordering = ["-id"]
        default_permissions = ("view",)
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=SettlementStatus.values), name="route_settlement_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(status=SettlementStatus.CHECKED_IN)
                | Q(
                    cash_collected__isnull=False,
                    non_cash_collected__isnull=False,
                    route_expenses__gte=0,
                    cash_handed_over__gte=0,
                    cash_received_by__isnull=False,
                    settled_at__isnull=False,
                    cash_difference=F("cash_handed_over") - (F("cash_collected") - F("route_expenses")),
                ),
                name="route_settlement_cash_complete",
            ),
        ]

    def __str__(self) -> str:
        return self.settlement_number


class ShortageType(models.TextChoices):
    STOCK = "stock", "Stock"
    CONTAINER = "container", "Empty containers"
    CASH = "cash", "Cash"


class ShortageStatus(models.TextChoices):
    OPEN = "open", "Open"
    RECOVERED = "recovered", "Recovered through payroll"
    WAIVED = "waived", "Waived"


class EmployeeShortage(TimeStampedModel):
    """A stock, container or cash shortage charged to the salesman (FR-079, BR-015).

    Stock shortages are valued at the cost they left stock at; container shortages are counted
    only, until the owner approves the shortage valuation policy. A valued shortage is recovered
    through payroll deductions (Sprint 5) or waived with the owner's approval and a reason.
    """

    shortage_number = models.CharField(max_length=20, unique=True, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="shortages")
    load = models.ForeignKey(SalesmanLoad, on_delete=models.PROTECT, related_name="shortages")
    settlement = models.ForeignKey(SalesmanSettlement, on_delete=models.PROTECT, related_name="shortages")
    shortage_type = models.CharField(max_length=20, choices=ShortageType.choices)
    product_variant = models.ForeignKey(
        "catalog.ProductVariant", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    container_type = models.ForeignKey(
        "catalog.ContainerType", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    quantity = models.DecimalField(**QUANTITY, null=True, blank=True)
    amount = models.DecimalField(**MONEY, default=ZERO)
    # Deducted through approved payrolls; changed only while this row is locked.
    recovered_amount = models.DecimalField(**MONEY, default=ZERO)
    status = models.CharField(max_length=20, choices=ShortageStatus.choices, default=ShortageStatus.OPEN)
    waived_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    waived_at = models.DateTimeField(null=True, blank=True)
    waiver_reason = models.CharField(max_length=500, blank=True)

    class Meta:
        ordering = ["-id"]
        default_permissions = ("view",)
        permissions = [("waive_employeeshortage", "Can waive salesman shortages")]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gte=0), name="route_shortage_amount_non_negative"),
            models.CheckConstraint(
                condition=Q(recovered_amount__gte=0) & Q(recovered_amount__lte=F("amount")),
                name="route_shortage_recovered_within_amount",
            ),
            models.CheckConstraint(
                condition=Q(status__in=ShortageStatus.values), name="route_shortage_status_valid"
            ),
            models.CheckConstraint(
                condition=Q(
                    shortage_type=ShortageType.STOCK,
                    product_variant__isnull=False,
                    container_type__isnull=True,
                    quantity__gt=0,
                )
                | Q(
                    shortage_type=ShortageType.CONTAINER,
                    product_variant__isnull=True,
                    container_type__isnull=False,
                    quantity__gt=0,
                )
                | Q(
                    shortage_type=ShortageType.CASH,
                    product_variant__isnull=True,
                    container_type__isnull=True,
                    amount__gt=0,
                ),
                name="route_shortage_item_matches_type",
            ),
            models.CheckConstraint(
                condition=~Q(status=ShortageStatus.WAIVED)
                | Q(waived_by__isnull=False, waived_at__isnull=False),
                name="route_shortage_waiver_has_approver",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.shortage_number} ({self.get_shortage_type_display()})"

    @property
    def outstanding(self) -> Decimal:
        return self.amount - self.recovered_amount
