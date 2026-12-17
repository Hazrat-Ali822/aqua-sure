from django.urls import path
from django.views.generic import RedirectView

from . import stock_views, views

app_name = "inventory"

urlpatterns = [
    path("warehouses/", views.WarehouseListView.as_view(), name="warehouse_list"),
    path("warehouses/new/", views.WarehouseCreateView.as_view(), name="warehouse_create"),
    path("warehouses/<int:pk>/edit/", views.WarehouseUpdateView.as_view(), name="warehouse_update"),
    path("stock/bottles/", stock_views.BottleStockListView.as_view(), name="bottle_stock_list"),
    path("stock/materials/", stock_views.MaterialStockListView.as_view(), name="material_stock_list"),
    # The old single stock page: saved links and bookmarks go to the bottles page.
    path("stock/", RedirectView.as_view(pattern_name="inventory:bottle_stock_list", query_string=True)),
    path("adjustments/new/", stock_views.AdjustmentCreateView.as_view(), name="adjustment_create"),
    path(
        "adjustments/bottles/new/",
        stock_views.BottleRemovalCreateView.as_view(),
        name="bottle_removal_create",
    ),
    path("adjustments/bottles/add/", stock_views.BottleAddCreateView.as_view(), name="bottle_add_create"),
    path("movements/", stock_views.StockMovementListView.as_view(), name="movement_list"),
    path("movements/<int:pk>/", stock_views.StockMovementDetailView.as_view(), name="movement_detail"),
    path("movements/<int:pk>/reverse/", stock_views.ReverseMovementView.as_view(), name="movement_reverse"),
]
