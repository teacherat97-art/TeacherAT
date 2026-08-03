import base64
import os
from typing import Dict, Any

import requests
from dotenv import load_dotenv

load_dotenv()

ZOOM_ACCOUNT_ID = os.getenv("ZOOM_ACCOUNT_ID")
ZOOM_CLIENT_ID = os.getenv("ZOOM_CLIENT_ID")
ZOOM_CLIENT_SECRET = os.getenv("ZOOM_CLIENT_SECRET")
ZOOM_HOST_USER_ID = (os.getenv("ZOOM_HOST_USER_ID") or "").strip()


def get_zoom_access_token() -> str:
    if not all([ZOOM_ACCOUNT_ID, ZOOM_CLIENT_ID, ZOOM_CLIENT_SECRET, ZOOM_HOST_USER_ID]):
        raise RuntimeError("Zoom Server-to-Server OAuth credentials or host user ID are missing")

    auth_text = f"{ZOOM_CLIENT_ID}:{ZOOM_CLIENT_SECRET}"
    auth_header = base64.b64encode(auth_text.encode("utf-8")).decode("utf-8")

    response = requests.post(
        "https://zoom.us/oauth/token",
        params={
            "grant_type": "account_credentials",
            "account_id": ZOOM_ACCOUNT_ID,
        },
        headers={"Authorization": f"Basic {auth_header}"},
        timeout=20,
    )

    if response.status_code >= 400:
        raise RuntimeError(f"Zoom token error: {response.status_code} - {response.text}")

    return response.json()["access_token"]


def create_zoom_meeting(topic: str, start_time: str, duration: int = 60) -> Dict[str, Any]:
    access_token = get_zoom_access_token()

    url = f"https://api.zoom.us/v2/users/{ZOOM_HOST_USER_ID}/meetings"

    payload = {
        "topic": topic,
        "type": 2,
        "start_time": start_time,
        "duration": duration,
        "timezone": "Africa/Algiers",
        "settings": {
            "join_before_host": False,
            "waiting_room": True,
            "approval_type": 2,
            "mute_upon_entry": True,
        },
    }

    response = requests.post(
        url,
        json=payload,
        headers={
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
        timeout=20,
    )

    if response.status_code >= 400:
        raise RuntimeError(f"Zoom create meeting error: {response.status_code} - {response.text}")

    return response.json()


def zoom_config_status() -> dict:
    missing = [
        name for name, value in {
            "ZOOM_ACCOUNT_ID": ZOOM_ACCOUNT_ID,
            "ZOOM_CLIENT_ID": ZOOM_CLIENT_ID,
            "ZOOM_CLIENT_SECRET": ZOOM_CLIENT_SECRET,
            "ZOOM_HOST_USER_ID": ZOOM_HOST_USER_ID,
        }.items() if not value
    ]
    return {
        "configured": not missing,
        "missing": missing,
        "host_user_configured": bool(ZOOM_HOST_USER_ID),
    }
