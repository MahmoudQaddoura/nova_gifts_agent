"""The Nova Gifts conversation flow (state machine).

Deterministic script, with Hermes used for classification, off-script judgment,
grounded answers, and product recommendations. Lead state lives in SQLite, not
in the agent's memory.
"""
import re

from . import agent, db, email

MESSAGES = {
    "greeting": "Hey, thanks for the message. What are you looking for?",
    "quantity": "How many do you need?",
    "budget": "Do you have a budget in mind?",
    "number": "What's a good number to reach you on? Please add the country code.",
    "done": "Thanks, someone from the team will be in touch soon.",
}

HANDOFF_REPLY = "Thanks, one of us will take it from here."
SORRY_REPLY = "Ah sorry, we don't really offer that. We stick to wedding gifts, invitations, and baby gifts."
CLARIFY_REPLY = (
    "What did you have in mind? We mostly do wedding and baby gifts, but tell me "
    "more and we'll see what we can do."
)
NEED_COUNTRY_CODE_REPLY = "Can you add the country code please? Like +961 or +971."
FALLBACK_REPLY = "Let me check with the team and get back to you."

HANDOFF_KEYWORDS = ("agent", "human")
FRUSTRATION_KEYWORDS = (
    "shut up", "useless", "stupid", "ridiculous", "waste of time", "frustrated",
    "angry", "this is bad", "terrible", "awful", "horrible", "done with this",
)

CATEGORY_LABELS = {
    "wedding_gifts": "wedding gifts",
    "wedding_invitations": "wedding invitations",
    "baby_gifts": "baby gifts",
}


def _is_handoff(text):
    t = text.lower()
    return any(k in t for k in HANDOFF_KEYWORDS)


def _is_frustrated(text):
    t = text.lower()
    return any(k in t for k in FRUSTRATION_KEYWORDS)


def _has_country_code(phone):
    p = phone.strip()
    digits = "".join(ch for ch in p if ch.isdigit())
    if p.startswith("+") or p.startswith("00"):
        return True
    if len(digits) >= 10 and digits.startswith(("961", "971", "962")):
        return True
    return False


_PHONE_RE = re.compile(r"(?:\+|00)?\d[\d\s\-().]{6,}\d")


def _extract_phone(text):
    m = _PHONE_RE.search(text)
    return m.group(0).strip() if m else text.strip()


def _mark_mql(lead_id):
    db.set_status(lead_id, "MQL")
    lead = db.get_lead_by_id(lead_id)
    email.send_mql_email(lead)


def _product_line(p):
    name = p.get("name") or ""
    price = p.get("price") or ""
    lead = p.get("lead_time") or ""
    bits = []
    if price:
        bits.append(f"We have {name} at {price}")
    else:
        bits.append(f"We have {name}")
    if lead:
        bits.append(f"takes about {lead}")
    return ", ".join(bits) + "."


def _grounded_answer(question):
    catalog_hits = db.search_catalog(question)
    policy_hits = db.lookup_policy(question)
    answer = agent.answer_question(question, catalog_hits, policy_hits)
    return answer or FALLBACK_REPLY


def _handle_recognized(lead, conv, category, quantity, greeting=False):
    """Record a recognized category, associate a product, and continue."""
    replies = [MESSAGES["greeting"]] if greeting else []
    db.update_lead(lead["id"], category=category)
    if quantity:
        db.update_lead(lead["id"], quantity=str(quantity))
    hits = db.search_catalog(category, limit=1)
    if hits:
        p = hits[0]
        photo = (p.get("images") or "").split(",")[0].strip()
        db.update_lead(lead["id"], product=p["name"], photo=photo)
        replies.append(_product_line(p))
    if quantity:
        db.set_step(conv["id"], "budget")
        replies.append(MESSAGES["budget"])
    else:
        db.set_step(conv["id"], "quantity")
        replies.append(MESSAGES["quantity"])
    return replies


def handle_incoming(ig_user_id, text, name=None, handle=None):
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

    if _is_handoff(text):
        db.set_flag(conv["id"], "handoff")
        db.halt_conversation(conv["id"])
        replies = [HANDOFF_REPLY]
    elif _is_frustrated(text):
        db.set_flag(conv["id"], "frustrated")
        db.halt_conversation(conv["id"])
        replies = [FALLBACK_REPLY]
    elif is_new_conv:
        replies = _handle_first_message(lead, conv, text)
    else:
        replies = _handle_step(lead, conv, text)

    for r in replies:
        db.append_message(conv["id"], "bot", r)
    return replies


def _handle_first_message(lead, conv, text):
    result = agent.analyze_first_message(text)
    category = result.get("category")
    quantity = result.get("quantity")

    if not category:
        # No recognized category: acknowledge and ask what they have in mind,
        # and keep the conversation alive instead of dead-ending.
        db.set_flag(conv["id"], "no_category_match")
        db.set_step(conv["id"], "clarify")
        reply = agent.compose_clarification(text) or CLARIFY_REPLY
        return [reply]

    return _handle_recognized(lead, conv, category, quantity, greeting=True)


def _handle_step(lead, conv, text):
    step = conv["step"]

    if step == "clarify":
        # The customer clarified their request. Try to classify again.
        result = agent.analyze_first_message(text)
        category = result.get("category")
        if not category:
            db.halt_conversation(conv["id"])
            return [SORRY_REPLY]
        quantity = result.get("quantity")
        return _handle_recognized(lead, conv, category, quantity)

    # A question is off-script by definition: answer it from our data.
    if agent.is_question(text):
        db.set_flag(conv["id"], "offscript")
        return [_grounded_answer(text)]

    result = agent.analyze_reply(text, step)
    intent = result.get("intent", "answer")

    if intent == "handoff":
        db.set_flag(conv["id"], "handoff")
        db.halt_conversation(conv["id"])
        return [HANDOFF_REPLY]

    if intent == "offscript":
        db.set_flag(conv["id"], "offscript")
        return [_grounded_answer(text)]

    # intent == "answer"
    if step == "quantity":
        db.update_lead(lead["id"], quantity=text)
        db.set_step(conv["id"], "budget")
        return [MESSAGES["budget"]]

    if step == "budget":
        db.update_lead(lead["id"], budget=text)
        if lead.get("phone"):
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
        return [NEED_COUNTRY_CODE_REPLY]

    if step == "done":
        return []

    return []
