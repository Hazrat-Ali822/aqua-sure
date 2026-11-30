"""Form helpers shared across apps."""

from django import forms
from django.db.models import Q


class AccessibleErrorsMixin:
    """After validation, link each invalid field to its error message for screen readers.

    Templates render the message in an element with id ``<field auto_id>-error``.
    """

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name not in self.fields:
                continue
            bound = self[name]
            self.fields[name].widget.attrs.update(
                {"aria-invalid": "true", "aria-describedby": f"{bound.auto_id}-error"}
            )


class MasterDataForm(AccessibleErrorsMixin, forms.ModelForm):
    """Base form for master-data records: native date pickers and active-only choice lists."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            if isinstance(field, forms.DateField):
                field.widget = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")

    def limit_choices(self, field_name: str, condition: Q) -> None:
        """Offer only records matching ``condition``, plus the value already saved on this record."""
        field = self.fields[field_name]
        current = getattr(self.instance, f"{field_name}_id", None)
        if current is not None:
            condition |= Q(pk=current)
        field.queryset = field.queryset.filter(condition)

    def limit_to_active(self, *field_names: str) -> None:
        for name in field_names:
            self.limit_choices(name, Q(active=True))
