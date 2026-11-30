"""Call Hermes (the agent) for classification and judgment.

Fast deterministic paths handle the common cases so the bot replies
instantly; Hermes is only asked when a message is ambiguous or a reply
looks like an off-script question.
"""
import json
import re
import subprocess


def _call_hermes(prompt: str) -> str:
    # --reasoning minimal keeps the call fast (no long thinking phase).
    cmd = ["hermes", "chat", "-q", prompt, "--reasoning", "minimal"]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return ""
    return proc.stdout or ""


def _extract_json(text: str) -> dict:
    # `hermes chat -q` echoes the prompt (which itself contains a JSON example),
    # so only look at the actual reply after the "☤ Hermes" marker.
    marker = "☤ Hermes"
    if marker in text:
        text = text.split(marker, 1)[1]
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {}


# Keywords for the fast classifier, most specific first.
_CATEGORY_KEYWORDS = [
    ("wedding_invitations", ("wedding invitation", "invitation", "invitations", "invite")),
    ("wedding_gifts", ("wedding gift", "wedding")),
    ("baby_gifts", ("baby shower", "baby gift", "baby")),
]
_QUANTITY_RE = re.compile(r"\b\d{1,4}\b")
_QUESTION_START_RE = re.compile(
    r"^\s*(how|why|what|who|when|where|can|could|would|do|does|did|is|are|will|should)\b"
)


def _fast_classify(text: str):
    """Classify obvious messages from keywords. Returns None when unsure."""
    t = text.lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(k in t for k in keywords):
            m = _QUANTITY_RE.search(text)
            return {"category": category, "quantity": m.group(0) if m else None}
    return None


def _fast_reply_intent(text: str):
    """Return 'answer' for a plain answer, None to defer to the LLM."""
    t = text.strip()
    if "?" in t or _QUESTION_START_RE.match(t.lower()):
        return None
    return {"intent": "answer"}


def analyze_first_message(text: str) -> dict:
    """Classify the customer's first message: category + quantity."""
    fast = _fast_classify(text)
    if fast:
        return fast
    prompt = (
        "You are the sales intake classifier for Nova Gifts, a shop selling "
        "wedding gifts, wedding invitations, and baby gifts. "
        "Classify the customer's first message.\n\n"
        f'Customer message: "{text}"\n\n'
        "Respond with ONLY a JSON object and nothing else, exactly in this shape:\n"
        '{"category": "wedding_gifts" | "wedding_invitations" | "baby_gifts" | null, '
        '"quantity": "<number found, or null>"}\n\n'
        "category is null if the message does not clearly indicate one of the three "
        "categories. quantity is the quantity the customer mentions (for example 200), "
        "or null if none is given."
    )
    return _extract_json(_call_hermes(prompt))


def analyze_reply(text: str, step: str) -> dict:
    """Judge whether a reply answers the current question or is off-script."""
    fast = _fast_reply_intent(text)
    if fast:
        return fast
    prompt = (
        "You are checking a reply in a lead-capture conversation for Nova Gifts, a gift shop. "
        f"The bot is currently asking the customer for their {step}.\n\n"
        f'Customer message: "{text}"\n\n'
        "Decide whether this message is an answer to the current question, or an off-script "
        "question about something else, or a request to talk to a human.\n\n"
        "Respond with ONLY a JSON object and nothing else, exactly in this shape:\n"
        '{"intent": "answer" | "offscript" | "handoff", '
        '"offscript_reply": "<short holding reply, only include if intent is offscript>"}'
    )
    return _extract_json(_call_hermes(prompt))
