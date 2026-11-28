"""The Nova Gifts conversation flow (state machine).

Deterministic script, with Hermes used for classification and off-script
judgment. Lead state lives in SQLite, not in the agent's memory.
"""
import re

from . import agent, db, email

# Exact bot messages from the brief.
MESSAGES = {
    "greeting": "Hi, thanks for reaching out to Nova Gifts! How can we help you?",
    "quantity": "What's the quantity you are looking for?",
    "budget": "Do you have an approximate budget in mind?",
    "number": "What's the best number to reach you on? Please include the country code.",
    "done": "Thank you. Someone from our team will contact you shortly.",
}

HANDOFF_REPLY = "Thanks, someone from our team will take it from here."
NO_CATEGORY_REPLY = "Thanks for your message. Our team will get back to you shortly."
NEED_COUNTRY_CODE_REPLY = (
    "Could you please include the country code with that number? "
    "For example +961, +971, or +962."
)

HANDOFF_KEYWORDS = ("agent", "human")

CATEGORY_LABELS = {
    "wedding_gifts": "wedding gifts",
    "wedding_invitations": "wedding invitations",
    "baby_gifts": "baby gifts",
}


def _is_handoff(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in HANDOFF_KEYWORDS)


def _has_country_code(phone: str) -> bool:
    p = phone.strip()
    digits = "".join(ch for ch in p if ch.isdigit())
    if p.startswith("+") or p.startswith("00"):
        return True
    if len(digits) >= 10 and digits.startswith(("961", "971", "962")):
        return True
    return False


_PHONE_RE = re.compile(r"(?:\+|00)?\d[\d\s\-().]{6,}\d")


def _extract_phone(text: str) -> str:
    m = _PHONE_RE.search(text)
    return m.group(0).strip() if m else text.strip()


def _mark_mql(lead_id):
    db.set_status(lead_id, "MQL")
    lead = db.get_lead_by_id(lead_id)
    email.send_mql_email(lead)


def handle_incoming(ig_user_id: str, text: str, name=None, handle=None):
    """Process one incoming DM. Returns the list of bot replies to send."""
    lead = db.get_lead_by_ig_user(ig_user_id)
    if lead is None:
        lead = db.create_lead(ig_user_id, name=name, handle=handle)
    else:
        updates = {}
        if name and lead.get("name") != name:
            updates["name"] = name
        if handle and lead.get("handle") != handle:
            updates["handle"] = handle
        if updates:
            db.update_lead(lead["id"], **updates)

    conv = db.get_active_conversation(lead["id"])
    is_new_conv = conv is None
    if is_new_conv:
        conv_id = db.create_conversation(lead["id"])
        conv = db.get_conversation(conv_id)

    db.append_message(conv["id"], "user", text)

    # Handoff keyword is a fast deterministic check.
    if _is_handoff(text):
        db.set_flag(conv["id"], "handoff")
        db.halt_conversation(conv["id"])
        replies = [HANDOFF_REPLY]
    elif is_new_conv:
        replies = _handle_first_message(lead, conv, text)
    else:
        replies = _handle_step(lead, conv, text)

    for r in replies:
        db.append_message(conv["id"], "bot", r)
    return replies


def _handle_first_message(lead, conv, text):
    replies = [MESSAGES["greeting"]]
    result = agent.analyze_first_message(text)
    category = result.get("category")
    quantity = result.get("quantity")

    if not category:
        db.set_flag(conv["id"], "no_category_match")
        db.halt_conversation(conv["id"])
        replies.append(NO_CATEGORY_REPLY)
        return replies

    db.update_lead(lead["id"], category=category)
    if quantity:
        db.update_lead(lead["id"], quantity=str(quantity))
        db.set_step(conv["id"], "budget")
        replies.append(MESSAGES["budget"])
    else:
        db.set_step(conv["id"], "quantity")
        replies.append(MESSAGES["quantity"])
    return replies


def _handle_step(lead, conv, text):
    step = conv["step"]
    result = agent.analyze_reply(text, step)
    intent = result.get("intent", "answer")

    if intent == "handoff":
        db.set_flag(conv["id"], "handoff")
        db.halt_conversation(conv["id"])
        return [HANDOFF_REPLY]

    if intent == "offscript":
        db.set_flag(conv["id"], "offscript")
        reply = result.get("offscript_reply") or "Thanks, we'll get back to you on that."
        return [reply]  # stay on the current step, do not advance

    # intent == "answer"
    if step == "quantity":
        db.update_lead(lead["id"], quantity=text)
        db.set_step(conv["id"], "budget")
        return [MESSAGES["budget"]]

    if step == "budget":
        db.update_lead(lead["id"], budget=text)
        if lead.get("phone"):
            # Returning customer: never re-ask for the number.
            db.set_step(conv["id"], "done")
            _mark_mql(lead["id"])
            return [MESSAGES["done"]]
        db.set_step(conv["id"], "number")
        return [MESSAGES["number"]]

    if step == "number":
        if _has_country_code(text):
            db.update_lead(lead["id"], phone=_extract_phone(text))
            db.set_step(conv["id"], "done")
            _mark_mql(lead["id"])
            return [MESSAGES["done"]]
        # Missing country code: ask to confirm, stay on the number step.
        return [NEED_COUNTRY_CODE_REPLY]

    if step == "done":
        return []

    return []
