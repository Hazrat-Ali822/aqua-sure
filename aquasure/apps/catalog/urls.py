from django.urls import path

from . import views

app_name = "catalog"

urlpatterns = [
    path("products/", views.ProductListView.as_view(), name="product_list"),
    path("products/new/", views.ProductCreateView.as_view(), name="product_create"),
    path("products/<int:pk>/edit/", views.ProductUpdateView.as_view(), name="product_update"),
    path("prices/", views.PriceListView.as_view(), name="price_list"),
    path("prices/new/", views.PriceCreateView.as_view(), name="price_create"),
    path("prices/<int:pk>/edit/", views.PriceUpdateView.as_view(), name="price_update"),
    path("categories/", views.CategoryListView.as_view(), name="category_list"),
    path("categories/new/", views.CategoryCreateView.as_view(), name="category_create"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category_update"),
    path("units/", views.UnitListView.as_view(), name="unit_list"),
    path("units/new/", views.UnitCreateView.as_view(), name="unit_create"),
    path("units/<int:pk>/edit/", views.UnitUpdateView.as_view(), name="unit_update"),
    path("unit-conversions/", views.ConversionListView.as_view(), name="conversion_list"),
    path("unit-conversions/new/", views.ConversionCreateView.as_view(), name="conversion_create"),
    path("unit-conversions/<int:pk>/edit/", views.ConversionUpdateView.as_view(), name="conversion_update"),
    path("container-types/", views.ContainerTypeListView.as_view(), name="container_type_list"),
    path("container-types/new/", views.ContainerTypeCreateView.as_view(), name="container_type_create"),
    path(
        "container-types/<int:pk>/edit/",
        views.ContainerTypeUpdateView.as_view(),
        name="container_type_update",
    ),
]
