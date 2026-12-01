from django.urls import path

from . import views

app_name = "payroll"

urlpatterns = [
    path("", views.PeriodListView.as_view(), name="period_list"),
    path("periods/add/", views.PeriodCreateView.as_view(), name="period_create"),
    path("periods/<int:pk>/", views.PeriodDetailView.as_view(), name="period_detail"),
    path("periods/<int:pk>/prepare/", views.PeriodPrepareView.as_view(), name="period_prepare"),
    path("payrolls/", views.PayrollListView.as_view(), name="payroll_list"),
    path("payrolls/<int:pk>/", views.PayrollDetailView.as_view(), name="payroll_detail"),
    path("payrolls/<int:pk>/edit/", views.PayrollEditView.as_view(), name="payroll_edit"),
    path("payrolls/<int:pk>/refresh/", views.PayrollRebuildView.as_view(), name="payroll_rebuild"),
    path("payrolls/<int:pk>/approve/", views.PayrollApproveView.as_view(), name="payroll_approve"),
    path("payrolls/<int:pk>/pay/", views.PayrollPayView.as_view(), name="payroll_pay"),
    path("advances/", views.AdvanceListView.as_view(), name="advance_list"),
    path("advances/add/", views.AdvanceCreateView.as_view(), name="advance_create"),
    path("advances/<int:pk>/", views.AdvanceDetailView.as_view(), name="advance_detail"),
    path("salary/", views.StructureListView.as_view(), name="structure_list"),
    path("salary/add/", views.StructureCreateView.as_view(), name="structure_create"),
    path("salary/<int:pk>/edit/", views.StructureUpdateView.as_view(), name="structure_update"),
    path("components/", views.ComponentListView.as_view(), name="component_list"),
    path("components/add/", views.ComponentCreateView.as_view(), name="component_create"),
    path("components/<int:pk>/edit/", views.ComponentUpdateView.as_view(), name="component_update"),
]
