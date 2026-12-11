from django.urls import path

from . import views

app_name = "offline"

# The manifest, the two scripts, the offline page and the session answer are public on purpose: the
# browser fetches them without a session and none of them holds business data (the session answer
# is empty unless someone is signed in, and then it is about that person only).
urlpatterns = [
    path("manifest.webmanifest", views.manifest, name="manifest"),
    path("sw.js", views.service_worker, name="service_worker"),
    path("outbox.js", views.outbox_script, name="outbox_script"),
    path("offline/session/", views.session_info, name="session"),
    path("waiting/", views.WaitingView.as_view(), name="waiting"),
    path("offline/", views.OfflinePageView.as_view(), name="page"),
]
