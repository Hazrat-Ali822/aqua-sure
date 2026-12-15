"""Posting rules: the journal each business document creates (SRS FR-061, ERD section 7).

Every rule runs inside the document's own transaction and uses a posting key, so a document
and its journal are saved together and never twice. All amounts come from the posted
documents and stock movements (never retyped), which keeps the ledger reconciled to stock,
customer balances and salesman shortages. The account behind each rule is in ``PostingAccount``.
"""

from collections import defaultdict
from decimal import Decimal

from apps.core.numbers import ZERO
from apps.expenses.models import PaymentMode as ExpensePaymentMode
from apps.inventory.models import AdjustmentReason, StockMovement
from apps.payments.models import PaymentMethod
from apps.payroll.models import ItemCategory

from .models import Account, JournalEntry
from .services import Line, account_for, credit, debit, post_journal, source_key


def inventory_account(line) -> Account:
    """Finished goods for product variants, raw materials for materials and packaging."""
    return account_for("finished_goods_inventory" if line.product_variant_id else "raw_material_inventory")


def inventory_value(movement: StockMovement) -> dict[Account, Decimal]:
    """The stock value a movement moved, per inventory account."""
    values = defaultdict(lambda: ZERO)
    for line in movement.lines.all():
        values[inventory_account(line)] += line.total_cost
    return dict(values)


# ---- Purchasing, production and stock -----------------------------------------------------------


def post_goods_receipt(receipt, movement: StockMovement, *, user):
    """Accepted goods at net cost: Dr raw material inventory, Cr accounts payable (supplier)."""
    values = inventory_value(movement)
    total = sum(values.values(), ZERO)
    supplier = receipt.purchase.supplier
    lines = [debit(account, value) for account, value in values.items()]
    lines.append(credit(account_for("accounts_payable"), total, party=supplier))
    return post_journal(
        entry_date=receipt.received_date,
        description=f"Goods receipt {receipt.receipt_number} from {supplier.name}",
        lines=lines,
        user=user,
        source=receipt,
        source_number=receipt.receipt_number,
        posting_key=source_key(receipt),
    )


def post_production_batch(batch, consumption: StockMovement, output: StockMovement | None, *, user):
    """Materials into work in process, accepted output into finished goods; anything left is a loss."""
    work_in_process = account_for("work_in_process")
    consumed = inventory_value(consumption)
    consumed_total = sum(consumed.values(), ZERO)
    lines = [debit(work_in_process, consumed_total, description="Materials consumed")]
    lines += [credit(account, value) for account, value in consumed.items()]
    produced_total = ZERO
    if output is not None:
        produced = inventory_value(output)
        produced_total = sum(produced.values(), ZERO)
        lines += [debit(account, value, description="Accepted output") for account, value in produced.items()]
        lines.append(credit(work_in_process, produced_total))
    loss = consumed_total - produced_total
    if loss > 0:
        lines += [
            debit(account_for("production_losses"), loss, description="Batch with no accepted output"),
            credit(work_in_process, loss),
        ]
    return post_journal(
        entry_date=batch.production_date,
        description=f"Production batch {batch.batch_number}",
        lines=lines,
        user=user,
        source=batch,
        source_number=batch.batch_number,
        posting_key=source_key(batch),
    )


def post_stock_adjustment(movement: StockMovement, *, user):
    """Stock added: Dr inventory, Cr opening balance equity (opening stock) or inventory gains.
    Stock removed: Dr inventory losses, Cr inventory. Values are the posted line costs."""
    contra_in = account_for(
        "opening_balance_equity" if movement.reason == AdjustmentReason.OPENING else "inventory_gains"
    )
    losses = account_for("inventory_losses")
    added, removed = defaultdict(lambda: ZERO), defaultdict(lambda: ZERO)
    for line in movement.lines.all():
        (added if line.qty_in > 0 else removed)[inventory_account(line)] += line.total_cost
    lines = []
    for account, value in added.items():
        lines += [debit(account, value), credit(contra_in, value)]
    for account, value in removed.items():
        lines += [debit(losses, value), credit(account, value)]
    return post_journal(
        entry_date=movement.movement_date,
        description=f"Stock adjustment {movement.movement_number} ({movement.get_reason_display()})",
        lines=lines,
        user=user,
        source=movement,
        source_number=movement.movement_number,
        posting_key=source_key(movement),
    )


def post_stock_reversal(reversal: StockMovement, original: StockMovement, *, user):
    """Reverse an adjustment's journal, with inventory at the value that actually moved.

    Stock taken back out leaves at the current average cost, which can differ from what it came
    in at. The original contra entries (opening equity, gains, losses) are reversed exactly, the
    inventory accounts move by the reversal's real value, and the difference is an inventory gain
    or loss. Inventory therefore stays equal to the stock ledger.
    """
    original_entry = JournalEntry.objects.filter(posting_key=source_key(original)).first()
    if original_entry is None:
        return None
    inventory_ids = {
        account_for("finished_goods_inventory").pk,
        account_for("raw_material_inventory").pk,
    }
    lines = [
        Line(account=line.account, debit=line.credit, credit=line.debit, description=line.description)
        for line in original_entry.lines.select_related("account")
        if line.account_id not in inventory_ids
    ]
    for line in reversal.lines.all():
        if line.qty_in > 0:
            lines.append(debit(inventory_account(line), line.total_cost))
        else:
            lines.append(credit(inventory_account(line), line.total_cost))
    difference = sum((line.debit - line.credit for line in lines), ZERO)
    if difference > 0:
        lines.append(credit(account_for("inventory_gains"), difference, description="Cost difference"))
    elif difference < 0:
        lines.append(debit(account_for("inventory_losses"), -difference, description="Cost difference"))
    return post_journal(
        entry_date=reversal.movement_date,
        description=f"Stock reversal {reversal.movement_number} of {original.movement_number}",
        lines=lines,
        user=user,
        source=reversal,
        source_number=reversal.movement_number,
        posting_key=source_key(reversal),
    )


# ---- Sales and receipts --------------------------------------------------------------------


def post_sales_invoice(invoice, *, user):
    """Dr accounts receivable, Cr sales revenue; Dr cost of goods sold, Cr finished goods (FR-034)."""
    customer = invoice.customer
    return post_journal(
        entry_date=invoice.invoice_date,
        description=f"Sales invoice {invoice.invoice_number} to {customer.name}",
        lines=[
            debit(account_for("accounts_receivable"), invoice.total, party=customer),
            credit(account_for("sales_revenue"), invoice.total),
            debit(account_for("cost_of_goods_sold"), invoice.cost_total),
            credit(account_for("finished_goods_inventory"), invoice.cost_total),
        ],
        user=user,
        source=invoice,
        source_number=invoice.invoice_number,
        posting_key=source_key(invoice),
    )


def post_sales_return(sales_return, *, user):
    """Dr sales returns, Cr accounts receivable; goods back at their original cost."""
    customer = sales_return.customer
    cost = sum((item.cost_amount for item in sales_return.items.all()), ZERO)
    return post_journal(
        entry_date=sales_return.return_date,
        description=f"Sales return {sales_return.return_number} from {customer.name}",
        lines=[
            debit(account_for("sales_returns"), sales_return.credit_amount),
            credit(account_for("accounts_receivable"), sales_return.credit_amount, party=customer),
            debit(account_for("finished_goods_inventory"), cost),
            credit(account_for("cost_of_goods_sold"), cost),
        ],
        user=user,
        source=sales_return,
        source_number=sales_return.return_number,
        posting_key=source_key(sales_return),
    )


def money_account(method: str, *, salesman=None) -> tuple[Account, object]:
    """Where received money goes: cash collected on a route stays with the salesman until handover
    (BR-014); other cash goes to the office cash, and non-cash to the bank or wallet."""
    if method == PaymentMethod.CASH:
        if salesman is not None:
            return account_for("salesman_cash"), salesman
        return account_for("cash_in_hand"), None
    if method == PaymentMethod.MOBILE_WALLET:
        return account_for("mobile_wallet"), None
    return account_for("bank"), None


def post_customer_payment(payment, *, user):
    """Dr cash, bank or salesman cash; Cr accounts receivable (customer)."""
    account, party = money_account(payment.method, salesman=payment.collected_by)
    return post_journal(
        entry_date=payment.payment_date,
        description=f"Customer receipt {payment.payment_number} from {payment.customer.name}",
        lines=[
            debit(account, payment.amount, party=party),
            credit(account_for("accounts_receivable"), payment.amount, party=payment.customer),
        ],
        user=user,
        source=payment,
        source_number=payment.payment_number,
        posting_key=source_key(payment),
    )


# ---- Route settlement and shortages --------------------------------------------------------------------


def post_load_shortage(settlement, movement: StockMovement, *, entry_date, user):
    """Missing stock leaves inventory at cost and is charged to the salesman (FR-078, FR-079)."""
    load = settlement.load
    value = sum(inventory_value(movement).values(), ZERO)
    return post_journal(
        entry_date=entry_date,
        description=f"Stock shortage on load {load.load_number}",
        lines=[
            debit(account_for("employee_shortages"), value, party=load.salesman),
            credit(account_for("finished_goods_inventory"), value),
        ],
        user=user,
        source=settlement,
        source_number=settlement.settlement_number,
        posting_key=source_key(settlement, "stock"),
    )


def post_cash_settlement(settlement, *, expected_cash: Decimal, entry_date, user):
    """The salesman's cash goes to the office cash; a shortfall is charged to the salesman and an
    excess is cash over (ERD section 7, AT-17)."""
    load = settlement.load
    handed = settlement.cash_handed_over
    difference = handed - expected_cash
    lines = [
        debit(account_for("cash_in_hand"), handed, description="Cash handed over"),
        credit(account_for("salesman_cash"), expected_cash, party=load.salesman),
    ]
    if difference < 0:
        lines.append(debit(account_for("employee_shortages"), -difference, party=load.salesman))
    elif difference > 0:
        lines.append(credit(account_for("cash_over_short"), difference, description="Cash over"))
    return post_journal(
        entry_date=entry_date,
        description=f"Cash settlement {settlement.settlement_number} for load {load.load_number}",
        lines=lines,
        user=user,
        source=settlement,
        source_number=settlement.settlement_number,
        posting_key=source_key(settlement, "cash"),
    )


def post_shortage_waiver(shortage, amount: Decimal, *, entry_date, user):
    """A waived shortage is written off: Dr shortage write-offs, Cr employee receivable."""
    return post_journal(
        entry_date=entry_date,
        description=f"Shortage {shortage.shortage_number} waived",
        lines=[
            debit(account_for("shortage_write_offs"), amount),
            credit(account_for("employee_shortages"), amount, party=shortage.employee),
        ],
        user=user,
        source=shortage,
        source_number=shortage.shortage_number,
        posting_key=source_key(shortage, "waiver"),
    )


# ---- Payables --------------------------------------------------------------------


def post_supplier_payment(payment, *, user):
    """Dr accounts payable (supplier), Cr the cash or bank account paid from."""
    return post_journal(
        entry_date=payment.payment_date,
        description=f"Supplier payment {payment.payment_number} to {payment.supplier.name}",
        lines=[
            debit(account_for("accounts_payable"), payment.amount, party=payment.supplier),
            credit(payment.paid_from, payment.amount),
        ],
        user=user,
        source=payment,
        source_number=payment.payment_number,
        posting_key=source_key(payment),
    )


# ---- Expenses --------------------------------------------------------------------


def post_expense(expense, *, user):
    """Dr the category's expense account; Cr the cash or bank paid from, expenses payable (unpaid,
    FR-062), or the salesman's cash in hand for a route expense (ERD section 7)."""
    if expense.payment_mode == ExpensePaymentMode.PAID:
        source = credit(expense.paid_from, expense.amount)
    elif expense.payment_mode == ExpensePaymentMode.UNPAID:
        source = credit(account_for("expenses_payable"), expense.amount)
    else:
        source = credit(
            account_for("salesman_cash"),
            expense.amount,
            party=expense.load.salesman,
            description=f"Paid on load {expense.load.load_number}",
        )
    return post_journal(
        entry_date=expense.expense_date,
        description=f"Expense {expense.expense_number}: {expense.description}",
        lines=[
            debit(
                expense.category.expense_account,
                expense.amount,
                description=expense.payee or expense.description,
            ),
            source,
        ],
        user=user,
        source=expense,
        source_number=expense.expense_number,
        posting_key=source_key(expense),
    )


def post_expense_payment(expense, *, user):
    """Paying an expense recorded as payable: Dr expenses payable, Cr cash or bank."""
    return post_journal(
        entry_date=expense.paid_date,
        description=f"Payment of expense {expense.expense_number}",
        lines=[
            debit(account_for("expenses_payable"), expense.amount),
            credit(expense.paid_from, expense.amount),
        ],
        user=user,
        source=expense,
        source_number=expense.expense_number,
        posting_key=source_key(expense, "payment"),
    )


# ---- Payroll --------------------------------------------------------------------


def post_salary_advance(advance, *, user):
    """Dr employee salary advances (employee), Cr the cash or bank account paid from."""
    return post_journal(
        entry_date=advance.advance_date,
        description=f"Salary advance {advance.advance_number} to {advance.employee.full_name}",
        lines=[
            debit(account_for("employee_advances"), advance.amount, party=advance.employee),
            credit(advance.paid_from, advance.amount),
        ],
        user=user,
        source=advance,
        source_number=advance.advance_number,
        posting_key=source_key(advance),
    )


def post_payroll_accrual(payroll, *, user):
    """Approved payroll (ERD section 7): Dr salaries and commission expense; Cr payroll payable
    (net pay), and the employee receivables the payroll recovers."""
    totals = defaultdict(lambda: ZERO)
    for item in payroll.items.all():
        totals[item.category] += item.amount
    salaries = sum(
        (
            totals[category]
            for category in (
                ItemCategory.BASIC,
                ItemCategory.ALLOWANCE,
                ItemCategory.BONUS,
                ItemCategory.OVERTIME,
                ItemCategory.OTHER_EARNING,
            )
        ),
        ZERO,
    )
    employee = payroll.employee
    lines = [
        debit(account_for("salaries"), salaries, description="Salary, allowances, bonus and overtime"),
        debit(account_for("commission"), totals[ItemCategory.COMMISSION], description="Commission"),
        credit(account_for("salaries"), totals[ItemCategory.OTHER_DEDUCTION], description="Deductions"),
        credit(
            account_for("commission"),
            totals[ItemCategory.COMMISSION_CLAWBACK],
            description="Commission reversed for returns",
        ),
        credit(account_for("payroll_payable"), payroll.net_pay, party=employee),
        credit(account_for("employee_shortages"), totals[ItemCategory.SHORTAGE_RECOVERY], party=employee),
        credit(account_for("employee_advances"), totals[ItemCategory.ADVANCE_RECOVERY], party=employee),
    ]
    return post_journal(
        entry_date=payroll.accrual_date,
        description=f"Payroll {payroll.payroll_number} for {employee.full_name}, {payroll.period.name}",
        lines=lines,
        user=user,
        source=payroll,
        source_number=payroll.payroll_number,
        posting_key=source_key(payroll),
    )


def post_payroll_payment(payroll, *, user):
    """Dr payroll payable (employee), Cr the cash or bank account paid from."""
    return post_journal(
        entry_date=payroll.payment_date,
        description=f"Salary payment {payroll.payroll_number} to {payroll.employee.full_name}",
        lines=[
            debit(account_for("payroll_payable"), payroll.net_pay, party=payroll.employee),
            credit(payroll.paid_from, payroll.net_pay),
        ],
        user=user,
        source=payroll,
        source_number=payroll.payroll_number,
        posting_key=source_key(payroll, "payment"),
    )
