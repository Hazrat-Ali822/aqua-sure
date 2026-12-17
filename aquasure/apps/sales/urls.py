from django.urls import path

from . import views

app_name = "sales"

urlpatterns = [
    path("start/", views.SalesHomeView.as_view(), name="home"),
    path("orders/", views.OrderListView.as_view(), name="order_list"),
    path("orders/new/", views.OrderCreateView.as_view(), name="order_create"),
    path("orders/<int:pk>/", views.OrderDetailView.as_view(), name="order_detail"),
    path("orders/<int:pk>/edit/", views.OrderUpdateView.as_view(), name="order_update"),
    path("orders/<int:pk>/confirm/", views.ConfirmOrderView.as_view(), name="order_confirm"),
    path("orders/<int:pk>/cancel/", views.CancelOrderView.as_view(), name="order_cancel"),
    path("invoices/", views.InvoiceListView.as_view(), name="invoice_list"),
    path("invoices/new/", views.CounterSaleView.as_view(), name="invoice_create"),
    path("invoices/<int:pk>/", views.InvoiceDetailView.as_view(), name="invoice_detail"),
    path("invoices/<int:pk>/print/", views.InvoicePrintView.as_view(), name="invoice_print"),
    path("invoices/<int:pk>/return/", views.ReturnCreateView.as_view(), name="return_create"),
    path("returns/", views.ReturnListView.as_view(), name="return_list"),
    path("returns/<int:pk>/", views.ReturnDetailView.as_view(), name="return_detail"),
    path("returns/<int:pk>/print/", views.ReturnPrintView.as_view(), name="return_print"),
]
