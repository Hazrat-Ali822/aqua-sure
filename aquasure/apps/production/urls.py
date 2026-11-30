from django.urls import path

from . import views

app_name = "production"

urlpatterns = [
    path("batches/", views.BatchListView.as_view(), name="batch_list"),
    path("batches/new/", views.BatchCreateView.as_view(), name="batch_create"),
    path("batches/<int:pk>/", views.BatchDetailView.as_view(), name="batch_detail"),
    path("batches/<int:pk>/complete/", views.CompleteBatchView.as_view(), name="batch_complete"),
    path("batches/<int:pk>/cancel/", views.CancelBatchView.as_view(), name="batch_cancel"),
    path("recipes/", views.RecipeListView.as_view(), name="recipe_list"),
    path("recipes/new/", views.RecipeCreateView.as_view(), name="recipe_create"),
    path("recipes/<int:pk>/", views.RecipeDetailView.as_view(), name="recipe_detail"),
    path("recipes/<int:pk>/edit/", views.RecipeUpdateView.as_view(), name="recipe_update"),
    path("recipes/<int:pk>/approve/", views.ApproveRecipeView.as_view(), name="recipe_approve"),
    path("recipes/<int:pk>/new-version/", views.NewRecipeVersionView.as_view(), name="recipe_new_version"),
    path("quality-parameters/", views.ParameterListView.as_view(), name="parameter_list"),
    path("quality-parameters/new/", views.ParameterCreateView.as_view(), name="parameter_create"),
    path("quality-parameters/<int:pk>/edit/", views.ParameterUpdateView.as_view(), name="parameter_update"),
]
