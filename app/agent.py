"""Call Hermes (the agent) for classification and judgment."""
import json
import re
import subprocess


def _call_hermes(prompt: str) -> str:
    cmd = ["hermes", "chat", "-q", prompt]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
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


def analyze_first_message(text: str) -> dict:
    """Classify the customer's first message: category + quantity."""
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
