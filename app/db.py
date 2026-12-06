"""SQLite storage for leads, conversations, the product catalog, and the knowledge base."""
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "nova.db"


def _now():
    return datetime.now(timezone.utc).isoformat()


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS leads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ig_user_id TEXT NOT NULL UNIQUE,
            handle TEXT,
            name TEXT,
            category TEXT,
            quantity TEXT,
            budget TEXT,
            phone TEXT,
            status TEXT DEFAULT 'New',
            product TEXT,
            photo TEXT,
            created_at TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS conversations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            lead_id INTEGER NOT NULL,
            step TEXT DEFAULT 'quantity',
            flagged INTEGER DEFAULT 0,
            flag_reason TEXT,
            halted INTEGER DEFAULT 0,
            transcript TEXT DEFAULT '[]',
            created_at TEXT,
            updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS products (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT DEFAULT '',
            price TEXT DEFAULT '',
            category TEXT DEFAULT '',
            images TEXT DEFAULT '',
            variants TEXT DEFAULT '',
            customization TEXT DEFAULT '',
            lead_time TEXT DEFAULT '',
            stock TEXT DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS kb_entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            body TEXT DEFAULT '',
            tags TEXT DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_leads_phone ON leads(phone);
        """
    )
    conn.commit()
    conn.close()
    _migrate()
    _seed()


def _migrate():
    """Add columns that older databases might be missing."""
    conn = get_conn()
    cols = [r["name"] for r in conn.execute("PRAGMA table_info(leads)").fetchall()]
    if "product" not in cols:
        conn.execute("ALTER TABLE leads ADD COLUMN product TEXT")
    if "photo" not in cols:
        conn.execute("ALTER TABLE leads ADD COLUMN photo TEXT")
    conn.commit()
    conn.close()


def _seed():
    """Seed the catalog and knowledge base once, so the agent has real data to sell from."""
    conn = get_conn()
    if conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO products (name, description, price, category, images, variants, customization, lead_time, stock) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    "Wedding Invitation Suite",
                    "Custom printed invitation sets with envelopes and RSVP cards.",
                    "from $4.50",
                    "wedding_invitations",
                    "",
                    "A5, A6",
                    "Names, date, and colors. Up to 3 design revisions.",
                    "2 weeks",
                    "in stock",
                ),
                (
                    "Custom Wedding Gift Box",
                    "Curated gift box for the couple, contents chosen by you.",
                    "$35",
                    "wedding_gifts",
                    "",
                    "",
                    "Contents and wrapping. 5 box sizes.",
                    "5 days",
                    "in stock",
                ),
                (
                    "Baby Shower Gift Bags",
                    "Filled gift bags for baby shower guests.",
                    "$12",
                    "baby_gifts",
                    "",
                    "",
                    "Colors and tag text.",
                    "3 days",
                    "out of stock (restock Friday)",
                ),
            ],
        )
    if conn.execute("SELECT COUNT(*) FROM kb_entries").fetchone()[0] == 0:
        conn.executemany(
            "INSERT INTO kb_entries (title, body, tags) VALUES (?, ?, ?)",
            [
                (
                    "Shipping",
                    "We ship across Lebanon, Jordan, and the UAE. Delivery is 2-5 business days after production.",
                    "shipping,delivery",
                ),
                (
                    "Customization",
                    "Customization covers names, dates, and colors. Up to 3 design revisions are included. Changes after approval add 3 days.",
                    "customization,revisions",
                ),
                (
                    "Restock",
                    "Out of stock items restock weekly on Fridays. We can hold your order until the item is back.",
                    "restock,stock",
                ),
                (
                    "Returns",
                    "Unused, unopened items can be returned within 14 days of delivery.",
                    "returns,refund",
                ),
            ],
        )
    conn.commit()
    conn.close()


# ---------- Leads ----------

def get_lead_by_ig_user(ig_user_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM leads WHERE ig_user_id = ?", (ig_user_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_lead_by_id(lead_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM leads WHERE id = ?", (lead_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def create_lead(ig_user_id, name=None, handle=None):
    conn = get_conn()
    now = _now()
    cur = conn.execute(
        "INSERT INTO leads (ig_user_id, name, handle, status, created_at, updated_at) "
        "VALUES (?, ?, ?, 'New', ?, ?)",
        (ig_user_id, name, handle, now, now),
    )
    conn.commit()
    lead_id = cur.lastrowid
    conn.close()
    return get_lead_by_id(lead_id)


def update_lead(lead_id, **fields):
    if not fields:
        return
    fields["updated_at"] = _now()
    keys = ", ".join(f"{k} = ?" for k in fields)
    values = list(fields.values()) + [lead_id]
    conn = get_conn()
    conn.execute(f"UPDATE leads SET {keys} WHERE id = ?", values)
    conn.commit()
    conn.close()


def set_status(lead_id, status):
    update_lead(lead_id, status=status)


def list_leads():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM leads ORDER BY updated_at DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ---------- Conversations ----------

def create_conversation(lead_id):
    conn = get_conn()
    now = _now()
    cur = conn.execute(
        "INSERT INTO conversations (lead_id, step, created_at, updated_at) "
        "VALUES (?, 'quantity', ?, ?)",
        (lead_id, now, now),
    )
    conn.commit()
    conv_id = cur.lastrowid
    conn.close()
    return conv_id


def get_conversation(conv_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_active_conversation(lead_id):
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM conversations WHERE lead_id = ? AND halted = 0 "
        "ORDER BY id DESC LIMIT 1",
        (lead_id,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def conversations_for_lead(lead_id):
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM conversations WHERE lead_id = ? ORDER BY id DESC", (lead_id,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def set_step(conv_id, step):
    conn = get_conn()
    conn.execute(
        "UPDATE conversations SET step = ?, updated_at = ? WHERE id = ?",
        (step, _now(), conv_id),
    )
    conn.commit()
    conn.close()


def set_flag(conv_id, reason):
    conn = get_conn()
    conn.execute(
        "UPDATE conversations SET flagged = 1, flag_reason = ?, updated_at = ? WHERE id = ?",
        (reason, _now(), conv_id),
    )
    conn.commit()
    conn.close()


def halt_conversation(conv_id):
    conn = get_conn()
    conn.execute(
        "UPDATE conversations SET halted = 1, updated_at = ? WHERE id = ?",
        (_now(), conv_id),
    )
    conn.commit()
    conn.close()


def append_message(conv_id, role, text):
    conn = get_conn()
    row = conn.execute("SELECT transcript FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    transcript = json.loads(row["transcript"] if row and row["transcript"] else "[]")
    transcript.append({"role": role, "text": text, "ts": _now()})
    conn.execute(
        "UPDATE conversations SET transcript = ?, updated_at = ? WHERE id = ?",
        (json.dumps(transcript), _now(), conv_id),
    )
    conn.commit()
    conn.close()


def get_transcript(conv_id):
    conn = get_conn()
    row = conn.execute("SELECT transcript FROM conversations WHERE id = ?", (conv_id,)).fetchone()
    conn.close()
    return json.loads(row["transcript"] if row and row["transcript"] else "[]")


# ---------- Catalog (products) ----------

def list_products():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM products ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_product(pid):
    conn = get_conn()
    row = conn.execute("SELECT * FROM products WHERE id = ?", (pid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def add_product(fields):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO products (name, description, price, category, images, variants, customization, lead_time, stock) "
        "VALUES (:name, :description, :price, :category, :images, :variants, :customization, :lead_time, :stock)",
        fields,
    )
    conn.commit()
    pid = cur.lastrowid
    conn.close()
    return pid


def update_product(pid, fields):
    keys = ", ".join(f"{k} = :{k}" for k in fields)
    conn = get_conn()
    conn.execute(f"UPDATE products SET {keys} WHERE id = :id", {**fields, "id": pid})
    conn.commit()
    conn.close()


def delete_product(pid):
    conn = get_conn()
    conn.execute("DELETE FROM products WHERE id = ?", (pid,))
    conn.commit()
    conn.close()


_STOPWORDS = {
    "the", "a", "an", "do", "does", "did", "you", "your", "is", "are", "was", "were",
    "to", "of", "for", "can", "could", "would", "should", "i", "we", "me", "my",
    "how", "what", "when", "where", "who", "why", "will", "and", "or", "have", "has",
    "it", "its", "that", "this", "in", "on", "at", "with", "by", "from", "about",
}


def _search_terms(query):
    words = re.findall(r"[a-zA-Z]+", (query or "").lower())
    return [w for w in words if len(w) >= 3 and w not in _STOPWORDS]


def search_catalog(query, limit=5):
    """Word-based search over products. Returns matching product dicts."""
    terms = _search_terms(query)
    if not terms:
        return []
    conn = get_conn()
    results = []
    seen = set()
    for t in terms:
        q = f"%{t}%"
        rows = conn.execute(
            "SELECT * FROM products WHERE name LIKE ? OR description LIKE ? OR category LIKE ? "
            "OR customization LIKE ?",
            (q, q, q, q),
        ).fetchall()
        for r in rows:
            d = dict(r)
            if d["id"] not in seen:
                seen.add(d["id"])
                results.append(d)
                if len(results) >= limit:
                    conn.close()
                    return results
    conn.close()
    return results


# ---------- Knowledge base ----------

def list_kb_entries():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM kb_entries ORDER BY id").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_kb_entry(eid):
    conn = get_conn()
    row = conn.execute("SELECT * FROM kb_entries WHERE id = ?", (eid,)).fetchone()
    conn.close()
    return dict(row) if row else None


def add_kb_entry(fields):
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO kb_entries (title, body, tags) VALUES (:title, :body, :tags)", fields
    )
    conn.commit()
    eid = cur.lastrowid
    conn.close()
    return eid


def update_kb_entry(eid, fields):
    keys = ", ".join(f"{k} = :{k}" for k in fields)
    conn = get_conn()
    conn.execute(f"UPDATE kb_entries SET {keys} WHERE id = :id", {**fields, "id": eid})
    conn.commit()
    conn.close()


def delete_kb_entry(eid):
    conn = get_conn()
    conn.execute("DELETE FROM kb_entries WHERE id = ?", (eid,))
    conn.commit()
    conn.close()


def lookup_policy(query, limit=5):
    """Word-based search over the knowledge base. Returns matching entry dicts."""
    terms = _search_terms(query)
    if not terms:
        return []
    conn = get_conn()
    results = []
    seen = set()
    for t in terms:
        q = f"%{t}%"
        rows = conn.execute(
            "SELECT * FROM kb_entries WHERE title LIKE ? OR body LIKE ? OR tags LIKE ?",
            (q, q, q),
        ).fetchall()
        for r in rows:
            d = dict(r)
            if d["id"] not in seen:
                seen.add(d["id"])
                results.append(d)
                if len(results) >= limit:
                    conn.close()
                    return results
    conn.close()
    return results
