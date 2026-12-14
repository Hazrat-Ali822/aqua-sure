"""The label, box and note of a form field, which the field layout in app.css relies on."""

from django import forms
from django.template.loader import render_to_string
from django.test import TestCase


class FormFieldLayoutTests(TestCase):
    """A field is label, box and note in that order, and the star stays with the last word."""

    def render(self, field):
        return render_to_string("app/_form_field.html", {"field": field})

    def test_label_box_and_note_come_in_that_order(self):
        class Demo(forms.Form):
            price = forms.DecimalField(label="Price per unit (PKR)", help_text="Per piece.")

        form = Demo(data={})
        form.is_valid()
        html = self.render(form["price"])
        self.assertLess(html.index("<label"), html.index("<input"))
        self.assertLess(html.index("<input"), html.index('class="field-note"'))
        self.assertIn("(PKR)&nbsp;*", html)
        self.assertIn('class="field-help"', html)
        self.assertIn('class="field-error"', html)

    def test_a_tick_box_keeps_its_label_beside_it_and_its_note_below(self):
        class Demo(forms.Form):
            active = forms.BooleanField(required=False, label="Active")

        html = self.render(Demo()["active"])
        self.assertIn('class="field field-checkbox"', html)
        self.assertLess(html.index('class="field-check"'), html.index('class="field-note"'))
