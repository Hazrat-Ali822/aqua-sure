from django.urls import path

from . import views

app_name = "route_sales"

urlpatterns = [
    path("loads/", views.LoadListView.as_view(), name="load_list"),
    path("loads/new/", views.LoadCreateView.as_view(), name="load_create"),
    path("loads/<int:pk>/", views.LoadDetailView.as_view(), name="load_detail"),
    path("loads/<int:pk>/edit/", views.LoadUpdateView.as_view(), name="load_update"),
    path("loads/<int:pk>/issue/", views.IssueStockView.as_view(), name="load_issue"),
    path("loads/<int:pk>/accept/", views.AcceptLoadView.as_view(), name="load_accept"),
    path("loads/<int:pk>/cancel/", views.CancelLoadView.as_view(), name="load_cancel"),
    path("loads/<int:pk>/orders/add/", views.PlanOrderView.as_view(), name="load_plan_order"),
    path("orders/<int:pk>/put-on-load/", views.PutOrderOnLoadView.as_view(), name="order_put_on_load"),
    path("loads/<int:pk>/drops/new/", views.SpotDropView.as_view(), name="drop_create"),
    path("loads/<int:pk>/check-in/", views.CheckInView.as_view(), name="load_check_in"),
    path("loads/<int:pk>/end-of-day/", views.EndOfDayView.as_view(), name="end_of_day"),
    path("loads/<int:pk>/settle/", views.SettleCashView.as_view(), name="load_settle"),
    path("drops/", views.DropListView.as_view(), name="drop_list"),
    path("drops/<int:pk>/", views.DropDetailView.as_view(), name="drop_detail"),
    path("drops/<int:pk>/post/", views.PlannedDropView.as_view(), name="drop_post"),
    path("drops/<int:pk>/cancel/", views.CancelDropView.as_view(), name="drop_cancel"),
    path("shortages/", views.ShortageListView.as_view(), name="shortage_list"),
    path("shortages/<int:pk>/", views.ShortageDetailView.as_view(), name="shortage_detail"),
    path("shortages/<int:pk>/waive/", views.WaiveShortageView.as_view(), name="shortage_waive"),
]
