from django.urls import path

from . import views

app_name = "website"

urlpatterns = [
    path("", views.HomeView.as_view(), name="home"),
    path("products/", views.ProductsView.as_view(), name="products"),
    path("our-process/", views.ProcessView.as_view(), name="process"),
    path("delivery/", views.DeliveryView.as_view(), name="delivery"),
    path("contact/", views.contact, name="contact"),
]
