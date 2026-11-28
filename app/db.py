"""SQLite storage for leads and conversations."""
import json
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
        CREATE INDEX IF NOT EXISTS idx_leads_phone ON leads(phone);
        """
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
