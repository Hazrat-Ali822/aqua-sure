"""Form helpers shared across apps."""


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
