from django.contrib import admin
from django.http import JsonResponse
from django.urls import path

from mailflow import views as mailflow_views


def health(_: object) -> JsonResponse:
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health),
    path("auth/google/login", mailflow_views.google_login),
    path("auth/google/callback", mailflow_views.google_callback),
    path("profile", mailflow_views.set_profile),
]

