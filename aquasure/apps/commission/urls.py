from django.urls import path

from . import views

app_name = "commission"

urlpatterns = [
    path("", views.CalculationListView.as_view(), name="calculation_list"),
    path("calculate/", views.CalculateView.as_view(), name="calculation_create"),
    path("<int:pk>/", views.CalculationDetailView.as_view(), name="calculation_detail"),
    path("<int:pk>/recalculate/", views.RecalculateView.as_view(), name="calculation_recalculate"),
    path("<int:pk>/approve/", views.ApproveView.as_view(), name="calculation_approve"),
    path("plans/", views.PlanListView.as_view(), name="plan_list"),
    path("plans/add/", views.PlanCreateView.as_view(), name="plan_create"),
    path("plans/<int:pk>/edit/", views.PlanUpdateView.as_view(), name="plan_update"),
    path("assignments/", views.AssignmentListView.as_view(), name="assignment_list"),
    path("assignments/add/", views.AssignmentCreateView.as_view(), name="assignment_create"),
    path("assignments/<int:pk>/edit/", views.AssignmentUpdateView.as_view(), name="assignment_update"),
]
