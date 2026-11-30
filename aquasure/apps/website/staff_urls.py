"""ERP (staff) routes owned by the website app, mounted under /app/enquiries/."""

from django.urls import path

from . import views

app_name = "website_staff"

urlpatterns = [
    path("", views.EnquiryListView.as_view(), name="enquiry_list"),
]
