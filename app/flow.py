"""Nova Gifts conversation flow.

The agent writes every reply and extracts what the customer said. This module
only stores state and applies the agent's decisions.
"""
from . import agent, db, email, sanitize


def _has_country_code(phone):
    p = (phone or "").strip()
    if not p:
        return False
    digits = "".join(ch for ch in p if ch.isdigit())
    if p.startswith("+") or p.startswith("00"):
        return True
    return len(digits) >= 10 and digits.startswith(("961", "971", "962"))


def _mark_mql(lead_id):
    db.set_status(lead_id, "MQL")
    lead = db.get_lead_by_id(lead_id)
    email.send_mql_email(lead)


def handle_incoming(ig_user_id, text, name=None, handle=None):
    text = sanitize.sanitize(text)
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
    if conv is None:
        conv_id = db.create_conversation(lead["id"])
        conv = db.get_conversation(conv_id)

    db.append_message(conv["id"], "user", text)
    transcript = db.get_transcript(conv["id"])

    catalog_hits = db.search_catalog(text)
    policy_hits = db.lookup_policy(text)

    result = agent.respond(transcript, lead, catalog_hits, policy_hits)

    updates = {}
    if result.get("category"):
        updates["category"] = result["category"]
        hits = db.search_catalog(result["category"], limit=1)
        if hits:
            p = hits[0]
            photo = (p.get("images") or "").split(",")[0].strip()
            updates["product"] = p["name"]
            updates["photo"] = photo
    if result.get("quantity"):
        updates["quantity"] = result["quantity"]
    if result.get("budget"):
        updates["budget"] = result["budget"]
    if result.get("phone"):
        updates["phone"] = result["phone"]
    if updates:
        db.update_lead(lead["id"], **updates)
        lead = db.get_lead_by_id(lead["id"])

    if result.get("handoff"):
        db.set_flag(conv["id"], "handoff")
        db.halt_conversation(conv["id"])
    elif result.get("done") and _has_country_code(lead.get("phone")):
        db.set_step(conv["id"], "done")
        _mark_mql(lead["id"])

    reply = result.get("reply")
    db.append_message(conv["id"], "bot", reply)
    return [reply]
