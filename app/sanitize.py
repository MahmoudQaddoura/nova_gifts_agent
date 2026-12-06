"""Normalize and bound untrusted input before it is used anywhere.

Pure string operations, so it runs in microseconds. This is hygiene and
bounds, not a content judgment (that is the LLM moderation layer).
"""
import re
import unicodedata

DEFAULT_MAX_LEN = 2000

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS_RE = re.compile(r"\s+")
_ZERO_WIDTH = ("\u200b", "\u200c", "\u200d", "\ufeff", "\u2060")

# Common prompt-injection markers. Used to flag for the team, not as a hard
# block (a blocklist of phrases is easy to bypass; the real defense is the
# output whitelist plus delimited prompts).
INJECTION_MARKERS = (
    "ignore all previous instructions",
    "ignore previous instructions",
    "disregard previous",
    "ignore all prior",
    "you are now",
    "system prompt",
    "reveal your",
    "override your",
    "do not follow",
)


def sanitize(text, max_len=DEFAULT_MAX_LEN):
    """Return cleaned, bounded text. Idempotent and cheap."""
    if text is None:
        return ""
    text = unicodedata.normalize("NFC", str(text))
    text = _CONTROL_RE.sub("", text)
    for ch in _ZERO_WIDTH:
        text = text.replace(ch, "")
    text = _WS_RE.sub(" ", text).strip()
    if len(text) > max_len:
        text = text[:max_len].rstrip()
    return text


def injection_flagged(text):
    """True if the text contains known prompt-injection markers."""
    t = (text or "").lower()
    return any(m in t for m in INJECTION_MARKERS)
