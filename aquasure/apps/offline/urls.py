from django.urls import path

from . import views

app_name = "offline"

# All three are public on purpose: the browser fetches the manifest and the service worker
# without a session, and none of them holds business data.
urlpatterns = [
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("offline/", views.OfflinePageView.as_view(), name="page"),
]
