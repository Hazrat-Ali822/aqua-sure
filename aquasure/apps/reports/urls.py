from django.urls import path

from . import profit_views, views

app_name = "reports"

urlpatterns = [
    path("", views.ReportIndexView.as_view(), name="index"),
    path("profit-and-production/", profit_views.ProfitProductionView.as_view(), name="profit_production"),
    path("sales/", views.SalesReportView.as_view(), name="sales"),
    path("receivables/", views.ReceivablesReportView.as_view(), name="receivables"),
    path("payables/", views.PayablesReportView.as_view(), name="payables"),
    path("routes/", views.RouteReportView.as_view(), name="route"),
    path("vehicle-stock/", views.VehicleStockReportView.as_view(), name="vehicle_stock"),
    path("production/", views.ProductionReportView.as_view(), name="production"),
    path("stock-movement/", views.StockMovementReportView.as_view(), name="stock_movement"),
    path("expenses/", views.ExpenseReportView.as_view(), name="expenses"),
    path("employee-cost/", views.EmployeeCostReportView.as_view(), name="employee_cost"),
]
