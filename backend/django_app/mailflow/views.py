from __future__ import annotations

import os
from typing import Any

import requests
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST
from google_auth_oauthlib.flow import Flow

from .crypto import encrypt_token
from .celery_client import get_celery
from .models import GoogleCredential, UserProfile


def _flow(request: HttpRequest) -> Flow:
    client_config: dict[str, Any] = {
        "web": {
            "client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
            "client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
    }
    flow = Flow.from_client_config(client_config, scopes=settings.GOOGLE_OAUTH_SCOPES)
    flow.redirect_uri = settings.GOOGLE_OAUTH_REDIRECT_URI
    return flow


@require_GET
@login_required
def google_login(request: HttpRequest) -> HttpResponse:
    if not settings.GOOGLE_OAUTH_CLIENT_ID or not settings.GOOGLE_OAUTH_CLIENT_SECRET:
        return JsonResponse({"error": "GOOGLE_OAUTH_CLIENT_ID/SECRET가 설정되지 않았다"}, status=500)

    flow = _flow(request)
    authorization_url, state = flow.authorization_url(
        access_type="offline",
        include_granted_scopes="true",
        prompt="consent",
    )
    request.session["google_oauth_state"] = state
    return redirect(authorization_url)


@require_GET
@login_required
def google_callback(request: HttpRequest) -> HttpResponse:
    state = request.session.get("google_oauth_state", "")
    flow = _flow(request)
    flow.fetch_token(authorization_response=request.build_absolute_uri(), state=state)

    creds = flow.credentials
    if not creds.refresh_token:
        return JsonResponse({"error": "refresh_token이 반환되지 않았다. prompt=consent 및 offline access 설정을 확인해야 한다"}, status=400)

    google_email = ""
    try:
        r = requests.get(
            "https://www.googleapis.com/oauth2/v2/userinfo",
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=10,
        )
        if r.ok:
            google_email = (r.json() or {}).get("email", "") or ""
    except Exception:
        google_email = ""

    encrypted = encrypt_token(creds.refresh_token)
    GoogleCredential.objects.update_or_create(
        user=request.user,
        defaults={
            "google_email": google_email,
            "scopes": list(creds.scopes or []),
            "refresh_token_encrypted": encrypted,
            "token_uri": creds.token_uri or "https://oauth2.googleapis.com/token",
        },
    )
    if google_email:
        celery = get_celery()
        celery.send_task(
            "mailflow.init_gmail_account",
            kwargs={"user_key": str(request.user.username or request.user.id), "google_email": google_email},
            queue="bulk",
        )
    return JsonResponse({"status": "ok", "google_email": google_email})


@require_POST
@login_required
def set_profile(request: HttpRequest) -> HttpResponse:
    business_domain = request.POST.get("business_domain", "").strip()
    UserProfile.objects.update_or_create(user=request.user, defaults={"business_domain": business_domain})
    return JsonResponse({"status": "ok", "business_domain": business_domain})

