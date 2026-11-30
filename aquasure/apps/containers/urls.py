from django.urls import path

from . import views

app_name = "containers"

urlpatterns = [
    path("", views.HoldingListView.as_view(), name="holding_list"),
    path("ledger/", views.TransactionListView.as_view(), name="transaction_list"),
    path("adjustments/new/", views.AdjustmentCreateView.as_view(), name="adjustment_create"),
]
