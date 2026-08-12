from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlencode

import requests
from cryptography.fernet import Fernet, InvalidToken
import logging

logger = logging.getLogger("teacherat.google_meet")


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_CALENDAR_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GOOGLE_SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
GOOGLE_TIMEZONE = os.getenv("GOOGLE_CALENDAR_TIMEZONE", "Africa/Algiers")


class GoogleMeetError(RuntimeError):
    pass


def google_configured() -> bool:
    return bool(
        os.getenv("GOOGLE_CLIENT_ID")
        and os.getenv("GOOGLE_CLIENT_SECRET")
        and os.getenv("GOOGLE_REDIRECT_URI")
    )


def _require_config() -> tuple[str, str, str]:
    client_id = (os.getenv("GOOGLE_CLIENT_ID") or "").strip()
    client_secret = (os.getenv("GOOGLE_CLIENT_SECRET") or "").strip()
    redirect_uri = (os.getenv("GOOGLE_REDIRECT_URI") or "").strip()
    if not all([client_id, client_secret, redirect_uri]):
        raise GoogleMeetError("إعدادات Google OAuth غير مكتملة في Vercel.")
    return client_id, client_secret, redirect_uri


def build_google_authorization_url() -> tuple[str, str]:
    client_id, _, redirect_uri = _require_config()
    state = secrets.token_urlsafe(32)
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": GOOGLE_SCOPE,
        "access_type": "offline",
        "include_granted_scopes": "true",
        # Ensures a refresh token is issued when the teacher explicitly reconnects.
        "prompt": "consent",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}", state


def exchange_code_for_refresh_token(code: str) -> str:
    client_id, client_secret, redirect_uri = _require_config()
    response = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
        timeout=20,
    )
    if not response.ok:
        logger.error(
            "Google OAuth code exchange failed: status=%s body=%s",
            response.status_code,
            response.text[:2000],
        )
        raise GoogleMeetError(
            f"رفض Google إكمال عملية الربط (HTTP {response.status_code}). أعد المحاولة من لوحة الأستاذ."
        )
    data = response.json()
    refresh_token = data.get("refresh_token")
    if not refresh_token:
        raise GoogleMeetError("لم يرسل Google رمز التحديث. أعد ربط الحساب ووافق على الصلاحيات المطلوبة.")
    return refresh_token


def _fernet(secret_key: str) -> Fernet:
    digest = hashlib.sha256(secret_key.encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt_refresh_token(token: str, secret_key: str) -> str:
    return _fernet(secret_key).encrypt(token.encode("utf-8")).decode("utf-8")


def decrypt_refresh_token(token: str, secret_key: str) -> str:
    try:
        return _fernet(secret_key).decrypt(token.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise GoogleMeetError("تعذر قراءة ربط Google المحفوظ. أعد ربط حساب Google.") from exc


def _access_token(refresh_token: str) -> str:
    client_id, client_secret, _ = _require_config()
    response = requests.post(
        GOOGLE_TOKEN_URL,
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=20,
    )
    if not response.ok:
        logger.error(
            "Google access-token refresh failed: status=%s body=%s",
            response.status_code,
            response.text[:2000],
        )
        raise GoogleMeetError(
            f"تعذر تحديث صلاحية Google (HTTP {response.status_code}). أعد ربط حساب Google."
        )
    token = response.json().get("access_token")
    if not token:
        raise GoogleMeetError("لم يتمكن Google من إصدار رمز وصول جديد.")
    return token


def _meeting_url(event: dict) -> str | None:
    if event.get("hangoutLink"):
        return event["hangoutLink"]
    for entry in (event.get("conferenceData") or {}).get("entryPoints") or []:
        if entry.get("entryPointType") == "video" and entry.get("uri"):
            return entry["uri"]
    return None


def create_google_meet_event(*, refresh_token: str, topic: str, start_time: str, duration: int, description: str = "") -> dict:
    access_token = _access_token(refresh_token)
    try:
        start_dt = datetime.fromisoformat(start_time)
    except ValueError as exc:
        raise GoogleMeetError("وقت بداية الحصة غير صحيح.") from exc
    end_dt = start_dt + timedelta(minutes=duration)

    body = {
        "summary": topic,
        "description": description,
        "start": {"dateTime": start_dt.isoformat(timespec="minutes"), "timeZone": GOOGLE_TIMEZONE},
        "end": {"dateTime": end_dt.isoformat(timespec="minutes"), "timeZone": GOOGLE_TIMEZONE},
        "conferenceData": {
            "createRequest": {
                "requestId": uuid.uuid4().hex,
                "conferenceSolutionKey": {"type": "hangoutsMeet"},
            }
        },
    }
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    response = requests.post(
        GOOGLE_CALENDAR_EVENTS_URL,
        params={"conferenceDataVersion": 1},
        headers=headers,
        json=body,
        timeout=25,
    )
    if not response.ok:
        logger.error(
            "Google Calendar event creation failed: status=%s body=%s",
            response.status_code,
            response.text[:4000],
        )
        details = ""
        try:
            payload = response.json()
            err = payload.get("error") or {}
            message = err.get("message") or ""
            status = err.get("status") or ""
            reason = ""
            errors = err.get("errors") or []
            if errors and isinstance(errors, list):
                reason = errors[0].get("reason") or ""
            parts = [p for p in [status, reason, message] if p]
            details = " | ".join(parts)
        except Exception:
            details = response.text[:500]

        suffix = f" — {details}" if details else ""
        raise GoogleMeetError(
            f"تعذر إنشاء الحدث في Google Calendar (HTTP {response.status_code}){suffix}"
        )

    event = response.json()
    event_id = event.get("id")
    meet_url = _meeting_url(event)

    # Conference generation can be asynchronous. Briefly poll the event if needed.
    if event_id and not meet_url:
        event_url = f"{GOOGLE_CALENDAR_EVENTS_URL}/{event_id}"
        for _ in range(4):
            time.sleep(0.5)
            check = requests.get(event_url, headers={"Authorization": f"Bearer {access_token}"}, timeout=15)
            if not check.ok:
                break
            event = check.json()
            meet_url = _meeting_url(event)
            if meet_url:
                break

    if not event_id:
        raise GoogleMeetError("أنشأ Google استجابة غير مكتملة للحصة.")
    if not meet_url:
        raise GoogleMeetError("تم إنشاء الحدث، لكن رابط Google Meet لم يجهز بعد. افتح Google Calendar وتحقق من الحدث.")

    return {"event_id": event_id, "meet_url": meet_url, "calendar_url": event.get("htmlLink")}
