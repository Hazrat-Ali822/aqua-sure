"""Form helpers shared across apps."""

from django import forms
from django.db.models import Q

DASHES = "---------"


def choose_label(label: str) -> str:
    """ "Choose a customer", "Choose an employee": the first, empty option of a dropdown."""
    name = label.lower()
    # "a unit", "a user": these start with a "you" sound.
    vowel_sound = name[:1] in "aeio" or (name[:1] == "u" and not name.startswith(("uni", "use", "usu")))
    article = "an" if vowel_sound else "a"
    return f"Choose {article} {name}"


class AccessibleErrorsMixin:
    """After validation, link each invalid field to its error message for screen readers.

    Templates render the message in an element with id ``<field auto_id>-error``.

    It also replaces the dashes that start a dropdown with words, for example "Choose a customer".
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            label = choose_label(str(field.label or name.replace("_", " ")))
            if isinstance(field, forms.DecimalField) and isinstance(field.widget, forms.NumberInput):
                # The arrows move by whole numbers; any amount can still be typed.
                field.widget.attrs["step"] = "any"
                if field.decimal_places == 0:
                    field.error_messages["max_decimal_places"] = "Enter a whole number, without decimals."
            if getattr(field, "empty_label", None) == DASHES:
                field.empty_label = label
            elif isinstance(field, forms.ChoiceField) and not isinstance(field, forms.ModelChoiceField):
                choices = list(field.choices)
                if choices and choices[0] == ("", DASHES):
                    field.choices = [("", label), *choices[1:]]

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
