from django.urls import path

from . import views

app_name = "materials"

urlpatterns = [
    path("", views.MaterialListView.as_view(), name="material_list"),
    path("new/", views.MaterialCreateView.as_view(), name="material_create"),
    path("<int:pk>/edit/", views.MaterialUpdateView.as_view(), name="material_update"),
    path("categories/", views.CategoryListView.as_view(), name="category_list"),
    path("categories/new/", views.CategoryCreateView.as_view(), name="category_create"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category_update"),
]
