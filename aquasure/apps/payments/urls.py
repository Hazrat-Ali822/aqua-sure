from django.urls import path

from . import views

app_name = "payments"

urlpatterns = [
    path("receipts/", views.PaymentListView.as_view(), name="payment_list"),
    path("receipts/new/", views.PaymentCreateView.as_view(), name="payment_create"),
    path("receipts/<int:pk>/", views.PaymentDetailView.as_view(), name="payment_detail"),
    path("receipts/<int:pk>/print/", views.PaymentPrintView.as_view(), name="payment_print"),
    path("receipts/<int:pk>/apply/", views.ApplyPaymentView.as_view(), name="payment_apply"),
    path("return-credits/<int:pk>/apply/", views.ApplyReturnCreditView.as_view(), name="return_credit_apply"),
    path("accounts/", views.AccountListView.as_view(), name="account_list"),
    path("accounts/<int:pk>/", views.AccountDetailView.as_view(), name="account_detail"),
    path("supplier-payments/", views.SupplierPaymentListView.as_view(), name="supplier_payment_list"),
    path("supplier-payments/new/", views.SupplierPaymentCreateView.as_view(), name="supplier_payment_create"),
    path(
        "supplier-payments/<int:pk>/",
        views.SupplierPaymentDetailView.as_view(),
        name="supplier_payment_detail",
    ),
    path(
        "supplier-payments/<int:pk>/print/",
        views.SupplierPaymentPrintView.as_view(),
        name="supplier_payment_print",
    ),
    path("supplier-balances/", views.SupplierBalanceListView.as_view(), name="supplier_balances"),
]
