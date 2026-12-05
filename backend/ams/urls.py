from django.urls import include, path

from core import adms, views

urlpatterns = [
    path("iclock/cdata", adms.cdata),
    path("iclock/getrequest", adms.getrequest),
    path("health/", views.health),
    path("api/", include("core.urls")),
]
