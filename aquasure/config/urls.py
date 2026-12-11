"""Root URL configuration: public website at /, ERP at /app/."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "AQUA SURE administration"
admin.site.site_title = "AQUA SURE admin"

urlpatterns = [
    path(settings.ADMIN_URL, admin.site.urls),
    path("app/", include("apps.accounts.urls")),
    path("app/", include("apps.dashboard.urls")),
    path("app/", include("apps.offline.urls")),
    path("app/audit/", include("apps.audit.urls")),
    path("app/enquiries/", include("apps.website.staff_urls")),
    path("app/catalog/", include("apps.catalog.urls")),
    path("app/materials/", include("apps.materials.urls")),
    path("app/suppliers/", include("apps.suppliers.urls")),
    path("app/customers/", include("apps.customers.urls")),
    path("app/employees/", include("apps.employees.urls")),
    path("app/delivery/", include("apps.delivery.urls")),
    path("app/inventory/", include("apps.inventory.urls")),
    path("app/purchasing/", include("apps.purchases.urls")),
    path("app/production/", include("apps.production.urls")),
    path("app/sales/", include("apps.sales.urls")),
    path("app/payments/", include("apps.payments.urls")),
    path("app/containers/", include("apps.containers.urls")),
    path("app/routes/", include("apps.route_sales.urls")),
    path("app/accounting/", include("apps.accounting.urls")),
    path("app/expenses/", include("apps.expenses.urls")),
    path("app/payroll/", include("apps.payroll.urls")),
    path("app/commission/", include("apps.commission.urls")),
    path("app/reports/", include("apps.reports.urls")),
    path("", include("apps.website.urls")),
]
