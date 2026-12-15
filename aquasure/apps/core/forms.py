"""Form helpers shared across apps."""

from dataclasses import dataclass

from django import forms
from django.db.models import Model, Q

from apps.core.suggestions import suggest_from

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


@dataclass(frozen=True)
class NewChoice:
    """A dropdown of simple records (a name and an active flag) that also takes a new one typed beside it."""

    field: str  # the dropdown, for example "category"
    model: type[Model]  # what the dropdown lists; it needs ``name`` and ``active``
    noun: str  # "category": used in the box label and the messages

    @property
    def box(self) -> str:
        return f"new_{self.field}"

    @property
    def permission(self) -> str:
        opts = self.model._meta
        return f"{opts.app_label}.add_{opts.model_name}"


class NewChoiceMixin:
    """Choose from the list, or type one that is not there yet.

    Leave the dropdown empty and type a name in the box that follows it. A name that is new is added when
    the form is saved (in the same transaction); a name that is already there, in any letter case, is used;
    one that is switched off is refused. The view tells the form which choices the person may add
    (``can_add_new``, field names; None means all), and writes the activity log entry and the message.
    """

    new_choices: tuple[NewChoice, ...] = ()

    def __init__(self, *args, can_add_new=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.created_choices: dict[str, Model] = {}
        self.typed_choices: list[NewChoice] = []
        self.required_choices = {nc.field: self.fields[nc.field].required for nc in self.new_choices}
        for nc in self.new_choices:
            if can_add_new is not None and nc.field not in can_add_new:
                continue
            self.typed_choices.append(nc)
            dropdown = self.fields[nc.field]
            dropdown.required = False
            dropdown.help_text = f"Choose one, or type a new {nc.noun} in the next box."
            self.fields[nc.box] = forms.CharField(
                label=f"Or type a new {nc.noun}",
                max_length=nc.model._meta.get_field("name").max_length,
                required=False,
                help_text=f"For a {nc.noun} that is not in the list.",
            )
            names = [name for name in self.fields if name != nc.box]
            names.insert(names.index(nc.field) + 1, nc.box)
            self.order_fields(names)

    def clean(self):
        cleaned = super().clean()
        for nc in self.typed_choices:
            typed = " ".join((cleaned.get(nc.box) or "").split())
            cleaned[nc.box] = typed
            chosen = cleaned.get(nc.field)
            if chosen and typed:
                self.add_error(nc.box, f"Choose a {nc.noun} from the list or type a new one, not both.")
            elif not chosen and not typed:
                if self.required_choices[nc.field] and nc.field not in self.errors:
                    self.add_error(nc.field, f"Choose a {nc.noun}, or type a new one.")
            elif typed:
                same = nc.model.objects.filter(name__iexact=typed).first()
                if same is not None and not same.active:
                    self.add_error(nc.box, f"“{same}” is switched off. Type another name.")
                elif same is not None:
                    cleaned[nc.field] = same
        return cleaned

    def save(self, commit=True):
        if commit:
            for nc in self.typed_choices:
                typed = self.cleaned_data.get(nc.box, "")
                if typed and not self.cleaned_data.get(nc.field):
                    made = nc.model.objects.create(name=typed)
                    setattr(self.instance, nc.field, made)
                    self.created_choices[nc.field] = made
        return super().save(commit=commit)


class OpenListMixin:
    """A text box that takes any name and offers the usual ones.

    ``open_lists`` maps a field to ``(list id, the usual names)``. The page offers the names already used
    and the usual ones; whatever else is typed is kept. A name that differs from one already in use only
    by letter case or spacing is saved the way the earlier one is spelled, so the same kind is not
    written two ways.
    """

    open_lists: dict[str, tuple[str, tuple[str, ...]]] = {}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, (list_id, _) in self.open_lists.items():
            suggest_from(self.fields[name], list_id)
            self.fields[name].help_text = "Pick one, or type your own. Clear the box to see the whole list."

    def clean(self):
        cleaned = super().clean()
        for name, (_, usual) in self.open_lists.items():
            value = " ".join(str(cleaned.get(name) or "").split())
            if not value:
                continue
            same = next((known for known in usual if known.casefold() == value.casefold()), None)
            if same is None:
                model = self._meta.model
                same = model.objects.filter(**{f"{name}__iexact": value}).values_list(name, flat=True).first()
            cleaned[name] = same or value
        return cleaned
