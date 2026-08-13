from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
from urllib.parse import urlencode

import requests
from cryptography.fernet import Fernet, InvalidToken


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_MEET_SPACES_URL = "https://meet.googleapis.com/v2/spaces"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_SCOPE = "https://www.googleapis.com/auth/meetings.space.created"

logger = logging.getLogger("teacherat.google_meet")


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
        raise GoogleMeetError(
            "لم يرسل Google رمز التحديث. أعد ربط الحساب ووافق على صلاحية Google Meet المطلوبة."
        )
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


def create_google_meet_space(*, refresh_token: str) -> dict:
    """Create a Google Meet meeting space immediately using Meet REST API."""
    access_token = _access_token(refresh_token)
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

    response = requests.post(
        GOOGLE_MEET_SPACES_URL,
        headers=headers,
        json={},
        timeout=25,
    )

    if not response.ok:
        logger.error(
            "Google Meet space creation failed: status=%s body=%s",
            response.status_code,
            response.text[:4000],
        )
        details = ""
        try:
            payload = response.json()
            err = payload.get("error") or {}
            message = err.get("message") or ""
            status = err.get("status") or ""
            parts = [p for p in [status, message] if p]
            details = " | ".join(parts)
        except Exception:
            details = response.text[:500]

        suffix = f" — {details}" if details else ""
        raise GoogleMeetError(
            f"تعذر إنشاء مساحة Google Meet (HTTP {response.status_code}){suffix}"
        )

    space = response.json()
    meet_url = space.get("meetingUri")
    space_name = space.get("name")
    meeting_code = space.get("meetingCode")

    if not meet_url or not space_name:
        raise GoogleMeetError("أعاد Google استجابة غير مكتملة ولم يتم إنشاء رابط Meet.")

    return {
        "space_name": space_name,
        "meeting_code": meeting_code or "",
        "meet_url": meet_url,
    }


def revoke_google_token(refresh_token: str) -> bool:
    """Revoke the stored OAuth grant. Google returns HTTP 200 on success."""
    if not refresh_token:
        return True
    response = requests.post(
        GOOGLE_REVOKE_URL,
        params={"token": refresh_token},
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=20,
    )
    if response.status_code in (200, 400):
        # 400 commonly means the token was already invalid/revoked; clearing
        # the local encrypted copy is still the correct unlink behaviour.
        return True
    raise GoogleMeetError(
        f"تعذر إلغاء ربط Google حالياً (HTTP {response.status_code})."
    )
