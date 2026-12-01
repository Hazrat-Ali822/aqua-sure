from django import forms
from django.db.models import Q
from django.forms import BaseInlineFormSet, inlineformset_factory

from apps.core.forms import AccessibleErrorsMixin, MasterDataForm
from apps.employees.models import WORKING_STATUSES
from apps.payroll.models import PayrollPeriod

from .models import CommissionAssignment, CommissionPlan, CommissionRule


class PlanForm(MasterDataForm):
    class Meta:
        model = CommissionPlan
        fields = ["code", "name", "basis", "description", "active"]

    note = (
        "A changed rule applies to transactions not yet commissioned; lines already calculated keep "
        "the rule and rate they were calculated with. To change a salesman's terms from a date, "
        "assign a new plan from that date."
    )


class RuleForm(MasterDataForm):
    class Meta:
        model = CommissionRule
        fields = ["product_variant", "rule_type", "rate", "min_basis", "max_basis", "priority", "active"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_to_active("product_variant")


class BaseRuleFormSet(BaseInlineFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        has_rule = any(form.instance.pk or (form.has_changed() and form.cleaned_data) for form in self.forms)
        if not has_rule:
            raise forms.ValidationError("Add at least one rule for the plan.")


RuleFormSet = inlineformset_factory(
    CommissionPlan, CommissionRule, form=RuleForm, formset=BaseRuleFormSet, extra=1, can_delete=False
)


class AssignmentForm(MasterDataForm):
    class Meta:
        model = CommissionAssignment
        fields = ["employee", "plan", "effective_from", "effective_to"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.limit_choices("employee", Q(employment_status__in=WORKING_STATUSES))
        self.limit_to_active("plan")


class CalculateForm(AccessibleErrorsMixin, forms.Form):
    period = forms.ModelChoiceField(
        label="Payroll period", queryset=PayrollPeriod.objects.order_by("-start_date"), empty_label=None
    )

    def header_fields(self):
        return [self["period"]]

    def tables(self):
        return []
