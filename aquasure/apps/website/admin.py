from django.contrib import admin

from .models import Enquiry


@admin.register(Enquiry)
class EnquiryAdmin(admin.ModelAdmin):
    list_display = ("created_at", "name", "phone", "enquiry_type", "area", "status")
    list_filter = ("status", "enquiry_type")
    search_fields = ("name", "phone", "email", "area")
    date_hierarchy = "created_at"
    readonly_fields = ("name", "phone", "email", "area", "enquiry_type", "message", "created_at")
    fields = ("status", "name", "phone", "email", "area", "enquiry_type", "message", "created_at")

    def has_add_permission(self, request):
        return False
