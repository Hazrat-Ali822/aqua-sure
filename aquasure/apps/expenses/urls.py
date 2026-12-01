from django.urls import path

from . import views

app_name = "expenses"

urlpatterns = [
    path("", views.ExpenseListView.as_view(), name="expense_list"),
    path("add/", views.ExpenseCreateView.as_view(), name="expense_create"),
    path("<int:pk>/", views.ExpenseDetailView.as_view(), name="expense_detail"),
    path("<int:pk>/edit/", views.ExpenseUpdateView.as_view(), name="expense_update"),
    path("<int:pk>/approve/", views.ExpenseApproveView.as_view(), name="expense_approve"),
    path("<int:pk>/cancel/", views.ExpenseCancelView.as_view(), name="expense_cancel"),
    path("<int:pk>/pay/", views.ExpensePayView.as_view(), name="expense_pay"),
    path("categories/", views.CategoryListView.as_view(), name="category_list"),
    path("categories/add/", views.CategoryCreateView.as_view(), name="category_create"),
    path("categories/<int:pk>/edit/", views.CategoryUpdateView.as_view(), name="category_update"),
]
