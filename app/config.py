"""Load configuration from the project .env file."""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_env():
    env_path = BASE_DIR / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_env()

# --- Meta / Instagram ---
META_APP_ID = os.environ.get("META_APP_ID", "")
META_APP_SECRET = os.environ.get("META_APP_SECRET", "")
PAGE_ID = os.environ.get("PAGE_ID", "")
PAGE_ACCESS_TOKEN = os.environ.get("PAGE_ACCESS_TOKEN", "")
IG_BUSINESS_ACCOUNT_ID = os.environ.get("IG_BUSINESS_ACCOUNT_ID", "")

GRAPH_VERSION = "v23.0"
GRAPH_URL = f"https://graph.facebook.com/{GRAPH_VERSION}"

# --- Webhook verification handshake ---
VERIFY_TOKEN = os.environ.get("VERIFY_TOKEN", "nova-gifts-verify-2026")

# --- Portal login ---
PORTAL_USERNAME = os.environ.get("PORTAL_USERNAME", "sales")
PORTAL_PASSWORD = os.environ.get("PORTAL_PASSWORD", "novagifts-demo-2026")

# --- Email (Resend) ---
EMAIL_API_KEY = os.environ.get("EMAIL_API_KEY", "")
EMAIL_FROM = os.environ.get("EMAIL_FROM", "Nova Gifts <onboarding@resend.dev>")
EMAIL_TO = os.environ.get("EMAIL_TO", "")
