from django import forms
from django.core.validators import RegexValidator

from apps.core.forms import AccessibleErrorsMixin

from .models import Enquiry

phone_validator = RegexValidator(
    regex=r"^\+?[0-9][0-9 \-]{6,18}$",
    message="Enter a valid phone number, for example 0300 1234567 or +92 300 1234567.",
)


class EnquiryForm(AccessibleErrorsMixin, forms.ModelForm):
    # Honeypot: hidden from people, filled in by many bots. Submissions that fill it are dropped.
    website = forms.CharField(
        required=False,
        label="Leave this field empty",
        widget=forms.TextInput(attrs={"autocomplete": "off", "tabindex": "-1"}),
    )

    class Meta:
        model = Enquiry
        fields = ["name", "phone", "email", "area", "enquiry_type", "message"]
        labels = {
            "name": "Full name",
            "phone": "Phone number",
            "email": "Email (optional)",
            "area": "Area or city",
            "enquiry_type": "I am interested in",
            "message": "Message (optional)",
        }
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "phone": forms.TextInput(attrs={"autocomplete": "tel", "inputmode": "tel"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "area": forms.TextInput(attrs={"autocomplete": "address-level2"}),
            "message": forms.Textarea(attrs={"rows": 4, "maxlength": 2000}),
        }

    def clean_name(self) -> str:
        name = " ".join(self.cleaned_data["name"].split())
        if len(name) < 2:
            raise forms.ValidationError("Please enter your name.")
        return name

    def clean_phone(self) -> str:
        phone = self.cleaned_data["phone"].strip()
        phone_validator(phone)
        return phone

    def is_spam(self) -> bool:
        return bool(self.data.get("website"))
