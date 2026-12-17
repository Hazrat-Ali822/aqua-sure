from django.urls import path

from . import views

app_name = "purchases"

urlpatterns = [
    path("orders/", views.PurchaseListView.as_view(), name="purchase_list"),
    path("history/", views.PurchaseHistoryView.as_view(), name="purchase_history"),
    path("orders/new/", views.PurchaseCreateView.as_view(), name="purchase_create"),
    path("orders/<int:pk>/", views.PurchaseDetailView.as_view(), name="purchase_detail"),
    path("orders/<int:pk>/edit/", views.PurchaseUpdateView.as_view(), name="purchase_update"),
    path("orders/<int:pk>/print/", views.PurchasePrintView.as_view(), name="purchase_print"),
    path("orders/<int:pk>/approve/", views.ApprovePurchaseView.as_view(), name="purchase_approve"),
    path("orders/<int:pk>/cancel/", views.CancelPurchaseView.as_view(), name="purchase_cancel"),
    path("orders/<int:pk>/close/", views.ClosePurchaseView.as_view(), name="purchase_close"),
    path("orders/<int:pk>/receive/", views.ReceiveGoodsView.as_view(), name="receipt_create"),
    path("receipts/", views.ReceiptListView.as_view(), name="receipt_list"),
    path("receipts/<int:pk>/", views.ReceiptDetailView.as_view(), name="receipt_detail"),
]
