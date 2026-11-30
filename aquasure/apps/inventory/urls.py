from django.urls import path

from . import stock_views, views

app_name = "inventory"

urlpatterns = [
    path("warehouses/", views.WarehouseListView.as_view(), name="warehouse_list"),
    path("warehouses/new/", views.WarehouseCreateView.as_view(), name="warehouse_create"),
    path("warehouses/<int:pk>/edit/", views.WarehouseUpdateView.as_view(), name="warehouse_update"),
    path("stock/", stock_views.StockBalanceListView.as_view(), name="balance_list"),
    path("adjustments/new/", stock_views.AdjustmentCreateView.as_view(), name="adjustment_create"),
    path("movements/", stock_views.StockMovementListView.as_view(), name="movement_list"),
    path("movements/<int:pk>/", stock_views.StockMovementDetailView.as_view(), name="movement_detail"),
    path("movements/<int:pk>/reverse/", stock_views.ReverseMovementView.as_view(), name="movement_reverse"),
]
