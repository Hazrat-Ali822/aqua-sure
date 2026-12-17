from django.urls import path

from . import views

app_name = "containers"

urlpatterns = [
    path("", views.HoldingListView.as_view(), name="holding_list"),
    path("pending/", views.PendingListView.as_view(), name="pending_list"),
    path("pending/<int:pk>/", views.ReceiveEmptiesView.as_view(), name="receive"),
    path("ledger/", views.TransactionListView.as_view(), name="transaction_list"),
    path("adjustments/new/", views.AdjustmentCreateView.as_view(), name="adjustment_create"),
]
