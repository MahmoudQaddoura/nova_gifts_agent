"""Meta Graph API and Instagram Messaging helpers."""
import hashlib
import hmac

import requests

from . import config


def verify_signature(body: bytes, signature_header: str) -> bool:
    """Verify the X-Hub-Signature-256 header against the raw request body."""
    if not signature_header or "=" not in signature_header:
        return False
    algo, _, expected = signature_header.partition("=")
    if algo.strip() != "sha256":
        return False
    digest = hmac.new(
        config.META_APP_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(digest, expected.strip())


def send_message(ig_user_id: str, text: str):
    url = f"{config.GRAPH_URL}/{config.IG_BUSINESS_ACCOUNT_ID}/messages"
    payload = {"recipient": {"id": ig_user_id}, "message": {"text": text}}
    r = requests.post(
        url,
        params={"access_token": config.PAGE_ACCESS_TOKEN},
        json=payload,
        timeout=20,
    )
    r.raise_for_status()
    return r.json()


def get_profile(ig_user_id: str):
    url = f"{config.GRAPH_URL}/{ig_user_id}"
    r = requests.get(
        url,
        params={"access_token": config.PAGE_ACCESS_TOKEN, "fields": "name,username"},
        timeout=20,
    )
    r.raise_for_status()
    return r.json()
