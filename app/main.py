"""FastAPI app: Meta webhook in, sales portal, email alert. No templating dependency."""
import csv
import html as _html
import io
import json
import threading

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from starlette.middleware.sessions import SessionMiddleware

from . import agent, config, db, flow, meta, sanitize

app = FastAPI(title="Nova Gifts")
app.add_middleware(
    SessionMiddleware,
    secret_key=config.META_APP_SECRET or "dev-secret-key",
    max_age=86400,
)

db.init_db()


_CSS = """
* { box-sizing: border-box; }
body {
  font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  background: #f7f8fa;
  color: #171a1f;
  margin: 0;
  font-size: 14px;
  line-height: 1.5;
}
a { color: #0b57d0; text-decoration: none; }
a:hover { text-decoration: underline; }
.wrap { max-width: 1080px; margin: 0 auto; padding: 24px 32px 48px; }
header { display: flex; align-items: center; justify-content: space-between; padding-bottom: 16px; border-bottom: 1px solid #e4e7ec; margin-bottom: 24px; }
h1 { font-size: 18px; font-weight: 650; margin: 0; letter-spacing: -0.01em; }
nav { display: flex; gap: 18px; align-items: center; }
nav a { font-size: 14px; }
.panel { background: #fff; border: 1px solid #e4e7ec; border-radius: 8px; overflow: hidden; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-size: 12px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: #667085; padding: 11px 16px; border-bottom: 1px solid #e4e7ec; background: #fafbfc; }
td { padding: 12px 16px; border-bottom: 1px solid #eef0f3; vertical-align: top; }
tr:last-child td { border-bottom: none; }
tbody tr:hover td { background: #fafbfc; }
.badge { display: inline-block; font-size: 12px; font-weight: 500; padding: 2px 8px; border-radius: 4px; }
.badge-New { background: #eef2f7; color: #475467; }
.badge-MQL { background: #fef4e6; color: #b54708; }
.badge-Sent { background: #ecfdf3; color: #067647; }
.empty { color: #667085; padding: 32px; text-align: center; }
button, .btn {
  display: inline-block; padding: 7px 14px; font-size: 14px; font-weight: 550;
  color: #fff; background: #171a1f; border: 1px solid #171a1f; border-radius: 6px; cursor: pointer;
}
button:hover { background: #2c313a; }
.btn-ghost { color: #475467; background: #fff; border-color: #d0d5dd; }
.btn-ghost:hover { background: #f7f8fa; }
input, textarea { width: 100%; padding: 9px 12px; font-size: 14px; border: 1px solid #d0d5dd; border-radius: 6px; margin-bottom: 12px; color: #171a1f; font-family: inherit; }
input:focus, textarea:focus { outline: none; border-color: #0b57d0; box-shadow: 0 0 0 3px rgba(11, 87, 208, 0.12); }
textarea { min-height: 70px; resize: vertical; }
label { display: block; font-size: 13px; font-weight: 550; margin-bottom: 4px; }
.login-wrap { display: flex; align-items: center; justify-content: center; min-height: 100vh; background: #f7f8fa; }
.login-card { background: #fff; border: 1px solid #e4e7ec; border-radius: 10px; padding: 32px; width: 340px; }
.login-card h1 { font-size: 17px; margin-bottom: 20px; }
.error { color: #b42318; font-size: 13px; margin-bottom: 12px; }
.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 12px; margin-bottom: 24px; }
.field { background: #fff; border: 1px solid #e4e7ec; border-radius: 8px; padding: 12px 14px; }
.field .k { font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.04em; color: #667085; }
.field .v { margin-top: 4px; font-size: 14px; }
.conv { background: #fff; border: 1px solid #e4e7ec; border-radius: 8px; padding: 16px; margin-bottom: 16px; }
.conv.flagged { border-color: #f2b8b5; }
.conv h3 { margin: 0 0 10px; font-size: 14px; }
.flag { color: #b42318; font-weight: 600; font-size: 12px; margin-left: 8px; }
.msg { margin: 6px 0; font-size: 14px; }
.role { font-weight: 600; color: #667085; }
.role.user { color: #0b57d0; }
.muted { color: #667085; }
"""


def _page(title, body):
    return (
        f'<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="UTF-8">\n'
        f'<meta name="viewport" content="width=device-width, initial-scale=1.0">\n'
        f'<title>{_html.escape(title)}</title>\n<style>{_CSS}</style>\n</head>\n<body>\n'
        f'{body}\n</body>\n</html>'
    )


def _e(s):
    return _html.escape(str(s if s is not None else ""))


def _nav():
    return (
        '<nav><a href="/leads">Leads</a>'
        '<a href="/catalog">Catalog</a>'
        '<a href="/knowledge">Knowledge</a>'
        '<a href="/export">Export</a>'
        '<a href="/logout">Log out</a></nav>'
    )


_PRODUCT_FIELDS = [
    ("name", "Name", "input"),
    ("description", "Description", "textarea"),
    ("price", "Price", "input"),
    ("category", "Category", "input"),
    ("images", "Image URLs (comma separated)", "input"),
    ("variants", "Variants (colors, sizes)", "input"),
    ("customization", "Customization options and limits", "textarea"),
    ("lead_time", "Lead time", "input"),
    ("stock", "Stock status", "input"),
]


def _form_fields(fields, values):
    out = []
    for name, label, kind in fields:
        val = values.get(name, "") if values else ""
        out.append(f'<label>{label}</label>')
        if kind == "textarea":
            out.append(f'<textarea name="{name}">{_e(val)}</textarea>')
        else:
            out.append(f'<input name="{name}" value="{_e(val)}">')
    return "".join(out)


def _render_login(error=None):
    err = f'<div class="error">{_e(error)}</div>' if error else ""
    body = (
        '<div class="login-wrap"><div class="login-card">'
        '<h1>Nova Gifts</h1>'
        f'{err}'
        '<form method="post" action="/login">'
        '<label>Username</label>'
        '<input name="username" autocomplete="username" required>'
        '<label>Password</label>'
        '<input name="password" type="password" autocomplete="current-password" required>'
        '<button type="submit" style="width:100%;">Log in</button>'
        '</form></div></div>'
    )
    return _page("Log in - Nova Gifts", body)


def _render_leads(leads):
    if not leads:
        body = f'<div class="wrap"><header><h1>Leads</h1>{_nav()}</header><div class="panel"><div class="empty">No leads yet.</div></div></div>'
        return _page("Leads - Nova Gifts", body)
    rows = []
    for l in leads:
        status = l.get("status") or ""
        cls = "Sent" if status == "Sent to sales" else status
        rows.append(
            f'<tr><td><a href="/leads/{l["id"]}">{_e(l.get("name"))}</a></td>'
            f'<td>{_e(l.get("handle"))}</td><td>{_e(l.get("category"))}</td>'
            f'<td>{_e(l.get("quantity"))}</td><td>{_e(l.get("budget"))}</td>'
            f'<td>{_e(l.get("phone"))}</td><td>{_e(l.get("created_at"))}</td>'
            f'<td><span class="badge badge-{cls}">{_e(status)}</span></td></tr>'
        )
    body = (
        f'<div class="wrap"><header><h1>Leads</h1>{_nav()}</header>'
        '<div class="panel"><table><thead><tr>'
        '<th>Name</th><th>Handle</th><th>Category</th><th>Quantity</th>'
        '<th>Budget</th><th>Phone</th><th>Date</th><th>Status</th>'
        '</tr></thead><tbody>'
        + "".join(rows)
        + '</tbody></table></div></div>'
    )
    return _page("Leads - Nova Gifts", body)


def _render_lead(lead, conversations):
    title = lead.get("name") or lead.get("handle") or f"Lead #{lead['id']}"
    fields = "".join(
        f'<div class="field"><div class="k">{k}</div><div class="v">{_e(lead.get(key))}</div></div>'
        for k, key in [
            ("Name", "name"), ("Handle", "handle"), ("Category", "category"),
            ("Quantity", "quantity"), ("Budget", "budget"), ("Phone", "phone"),
            ("Product", "product"), ("Status", "status"),
        ]
    )
    if lead.get("status") != "Sent to sales":
        action = (
            f'<form method="post" action="/leads/{lead["id"]}/status" style="display:inline;">'
            '<input type="hidden" name="status" value="Sent to sales">'
            '<button type="submit">Mark as sent to sales</button></form>'
        )
    else:
        action = '<span class="muted">Sent to sales</span>'

    photo_html = ""
    if lead.get("photo"):
        photo_html = (
            '<div class="panel" style="padding:16px;margin-bottom:16px;">'
            '<div style="font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:0.04em;color:#667085;margin-bottom:8px;">Product reference</div>'
            f'<img src="{_e(lead["photo"])}" alt="Product reference" style="max-width:320px;border-radius:6px;border:1px solid #e4e7ec;">'
            '</div>'
        )

    convs_html = []
    for c in conversations:
        flag = (
            f'<span class="flag">Flagged: {_e(c.get("flag_reason"))}</span>'
            if c.get("flagged") else ""
        )
        msgs = []
        for m in c.get("messages", []):
            role = m.get("role", "")
            role_cls = "user" if role == "user" else ""
            msgs.append(
                f'<div class="msg"><span class="role {role_cls}">{_e(role)}</span>: '
                f'{_e(m.get("text"))}</div>'
            )
        convs_html.append(
            f'<div class="conv {"flagged" if c.get("flagged") else ""}">'
            f'<h3>Conversation #{c["id"]}{flag}</h3>{"".join(msgs)}</div>'
        )

    body = (
        f'<div class="wrap"><header><h1>{_e(title)}</h1>'
        '<nav><a href="/leads">Back to leads</a></nav></header>'
        f'<div class="grid">{fields}</div>'
        f'{photo_html}'
        f'<div style="margin-bottom:24px;">{action}</div>'
        f'<h2 style="font-size:14px;font-weight:650;margin:0 0 12px;">Conversations</h2>'
        f'{"".join(convs_html)}</div>'
    )
    return _page(f"{title} - Nova Gifts", body)


def _render_catalog(products):
    if not products:
        table = '<div class="panel"><div class="empty">No products yet.</div></div>'
    else:
        rows = []
        for p in products:
            rows.append(
                f'<tr><td><a href="/catalog/{p["id"]}/edit">{_e(p.get("name"))}</a></td>'
                f'<td>{_e(p.get("category"))}</td><td>{_e(p.get("price"))}</td>'
                f'<td>{_e(p.get("lead_time"))}</td><td>{_e(p.get("stock"))}</td></tr>'
            )
        table = (
            '<div class="panel"><table><thead><tr>'
            '<th>Name</th><th>Category</th><th>Price</th><th>Lead time</th><th>Stock</th>'
            '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        )
    body = (
        f'<div class="wrap"><header><h1>Catalog</h1>{_nav()}</header>'
        f'<div style="margin-bottom:16px;"><a class="btn" href="/catalog/new">Add product</a></div>'
        f'{table}</div>'
    )
    return _page("Catalog - Nova Gifts", body)


def _render_catalog_form(product, error=None):
    p = product or {}
    err = f'<div class="error">{_e(error)}</div>' if error else ""
    pid = p.get("id")
    action = f'/catalog/{pid}/edit' if pid else '/catalog/new'
    title = "Edit product" if pid else "Add product"
    delete = ""
    if pid:
        delete = (
            f'<form method="post" action="/catalog/{pid}/delete" '
            'onsubmit="return confirm(\'Delete this product?\');" style="display:inline;">'
            '<button type="submit" class="btn-ghost" style="color:#b42318;border-color:#f2b8b5;">Delete</button></form>'
        )
    body = (
        f'<div class="wrap"><header><h1>{title}</h1>{_nav()}</header>'
        f'<div class="panel" style="padding:24px;">{err}<form method="post" action="{action}">'
        f'{_form_fields(_PRODUCT_FIELDS, p)}'
        '<button type="submit">Save</button> '
        '<a class="btn btn-ghost" href="/catalog">Cancel</a></form>'
        f'<div style="margin-top:16px;">{delete}</div></div></div>'
    )
    return _page(f"{title} - Nova Gifts", body)


def _render_knowledge(entries):
    if not entries:
        table = '<div class="panel"><div class="empty">No entries yet.</div></div>'
    else:
        rows = []
        for e in entries:
            rows.append(
                f'<tr><td><a href="/knowledge/{e["id"]}/edit">{_e(e.get("title"))}</a></td>'
                f'<td>{_e(e.get("tags"))}</td><td>{_e((e.get("body") or "")[:140])}</td></tr>'
            )
        table = (
            '<div class="panel"><table><thead><tr>'
            '<th>Title</th><th>Tags</th><th>Body</th>'
            '</tr></thead><tbody>' + "".join(rows) + '</tbody></table></div>'
        )
    body = (
        f'<div class="wrap"><header><h1>Knowledge base</h1>{_nav()}</header>'
        f'<div style="margin-bottom:16px;"><a class="btn" href="/knowledge/new">Add entry</a></div>'
        f'{table}</div>'
    )
    return _page("Knowledge base - Nova Gifts", body)


def _render_kb_form(entry, error=None):
    e = entry or {}
    err = f'<div class="error">{_e(error)}</div>' if error else ""
    eid = e.get("id")
    action = f'/knowledge/{eid}/edit' if eid else '/knowledge/new'
    title = "Edit entry" if eid else "Add entry"
    delete = ""
    if eid:
        delete = (
            f'<form method="post" action="/knowledge/{eid}/delete" '
            'onsubmit="return confirm(\'Delete this entry?\');" style="display:inline;">'
            '<button type="submit" class="btn-ghost" style="color:#b42318;border-color:#f2b8b5;">Delete</button></form>'
        )
    body = (
        f'<div class="wrap"><header><h1>{title}</h1>{_nav()}</header>'
        f'<div class="panel" style="padding:24px;">{err}<form method="post" action="{action}">'
        '<label>Title</label>'
        f'<input name="title" value="{_e(e.get("title", ""))}">'
        '<label>Body</label>'
        f'<textarea name="body" style="min-height:140px;">{_e(e.get("body", ""))}</textarea>'
        '<label>Tags (comma separated)</label>'
        f'<input name="tags" value="{_e(e.get("tags", ""))}">'
        '<button type="submit">Save</button> '
        '<a class="btn btn-ghost" href="/knowledge">Cancel</a></form>'
        f'<div style="margin-top:16px;">{delete}</div></div></div>'
    )
    return _page(f"{title} - Nova Gifts", body)


@app.get("/privacy", response_class=HTMLResponse)
def privacy_policy():
    body = (
        '<div class="wrap"><h1>Privacy Policy</h1>'
        '<p>This is a demo application. When you message Nova Gifts on Instagram, '
        'we store what you share (name, Instagram handle, order details such as quantity '
        'and budget, and phone number if you provide one) so our sales team can reply.</p>'
        '<p>Your information is used only to respond to your request. It is not sold or '
        'shared with third parties. To ask for deletion, message the account directly.</p>'
        '<p class="muted">Operated for testing and demonstration.</p></div>'
    )
    return HTMLResponse(_page("Privacy Policy - Nova Gifts", body))


@app.get("/webhook")
def webhook_verify(request: Request):
    params = request.query_params
    if params.get("hub.mode") == "subscribe" and params.get("hub.verify_token") == config.VERIFY_TOKEN:
        return PlainTextResponse(params.get("hub.challenge", ""))
    raise HTTPException(403, "verification failed")


@app.post("/webhook")
async def webhook_receive(request: Request):
    body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not meta.verify_signature(body, signature):
        raise HTTPException(403, "invalid signature")
    payload = json.loads(body or b"{}")
    threading.Thread(target=_process_webhook, args=(payload,), daemon=True).start()
    return {"status": "received"}


def _process_webhook(payload):
    for entry in payload.get("entry", []):
        for event in entry.get("messaging", []):
            sender = event.get("sender", {})
            message = event.get("message", {})
            ig_user_id = sender.get("id")
            text = message.get("text")
            if not ig_user_id or not text or message.get("is_echo"):
                continue
            text = sanitize.sanitize(text)
            if sanitize.injection_flagged(text):
                print(f"[suspicious input] {ig_user_id}: {text[:80]}")
            try:
                profile = meta.get_profile(ig_user_id)
            except Exception:
                profile = {}
            try:
                replies = flow.handle_incoming(
                    ig_user_id, text, name=profile.get("name"), handle=profile.get("username")
                )
                for r in replies:
                    try:
                        meta.send_message(ig_user_id, r)
                    except Exception as e:
                        print(f"[send error] {e}")
            except Exception as e:
                print(f"[flow error] {e}")


def _logged_in(request: Request) -> bool:
    return bool(request.session.get("user"))


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return RedirectResponse("/leads" if _logged_in(request) else "/login", status_code=303)


@app.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return HTMLResponse(_render_login())


@app.post("/login")
def login_submit(request: Request, username: str = Form(...), password: str = Form(...)):
    if username == config.PORTAL_USERNAME and password == config.PORTAL_PASSWORD:
        request.session["user"] = username
        return RedirectResponse("/leads", status_code=303)
    return HTMLResponse(_render_login("Invalid username or password."), status_code=401)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/login", status_code=303)


@app.get("/leads", response_class=HTMLResponse)
def leads_list(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(_render_leads(db.list_leads()))


@app.get("/leads/{lead_id}", response_class=HTMLResponse)
def lead_detail(request: Request, lead_id: int):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    lead = db.get_lead_by_id(lead_id)
    if not lead:
        raise HTTPException(404, "not found")
    convs = db.conversations_for_lead(lead_id)
    for c in convs:
        c["messages"] = db.get_transcript(c["id"])
    return HTMLResponse(_render_lead(lead, convs))


@app.post("/leads/{lead_id}/status")
def lead_status(request: Request, lead_id: int, status: str = Form(...)):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    if status in ("New", "MQL", "Sent to sales"):
        db.set_status(lead_id, status)
    return RedirectResponse(f"/leads/{lead_id}", status_code=303)


@app.get("/catalog", response_class=HTMLResponse)
def catalog_list(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(_render_catalog(db.list_products()))


@app.get("/catalog/new", response_class=HTMLResponse)
def catalog_new(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(_render_catalog_form(None))


@app.post("/catalog/new")
def catalog_create(
    request: Request,
    name: str = Form(...),
    description: str = Form(""),
    price: str = Form(""),
    category: str = Form(""),
    images: str = Form(""),
    variants: str = Form(""),
    customization: str = Form(""),
    lead_time: str = Form(""),
    stock: str = Form(""),
):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    fields = {
        "name": name, "description": description, "price": price,
        "category": category, "images": images, "variants": variants,
        "customization": customization, "lead_time": lead_time, "stock": stock,
    }
    fields = {k: sanitize.sanitize(v) for k, v in fields.items()}
    mod = agent.moderate_entry(" ".join(str(v) for v in fields.values()))
    if not mod["ok"]:
        return HTMLResponse(_render_catalog_form(fields, error=mod["reason"]), status_code=400)
    db.add_product(fields)
    return RedirectResponse("/catalog", status_code=303)


@app.get("/catalog/{pid}/edit", response_class=HTMLResponse)
def catalog_edit(request: Request, pid: int):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    product = db.get_product(pid)
    if not product:
        raise HTTPException(404, "not found")
    return HTMLResponse(_render_catalog_form(product))


@app.post("/catalog/{pid}/edit")
def catalog_update(
    request: Request,
    pid: int,
    name: str = Form(...),
    description: str = Form(""),
    price: str = Form(""),
    category: str = Form(""),
    images: str = Form(""),
    variants: str = Form(""),
    customization: str = Form(""),
    lead_time: str = Form(""),
    stock: str = Form(""),
):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    fields = {
        "name": name, "description": description, "price": price,
        "category": category, "images": images, "variants": variants,
        "customization": customization, "lead_time": lead_time, "stock": stock,
    }
    fields = {k: sanitize.sanitize(v) for k, v in fields.items()}
    mod = agent.moderate_entry(" ".join(str(v) for v in fields.values()))
    if not mod["ok"]:
        return HTMLResponse(_render_catalog_form({**fields, "id": pid}, error=mod["reason"]), status_code=400)
    db.update_product(pid, fields)
    return RedirectResponse("/catalog", status_code=303)


@app.post("/catalog/{pid}/delete")
def catalog_delete(request: Request, pid: int):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    db.delete_product(pid)
    return RedirectResponse("/catalog", status_code=303)


@app.get("/knowledge", response_class=HTMLResponse)
def knowledge_list(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(_render_knowledge(db.list_kb_entries()))


@app.get("/knowledge/new", response_class=HTMLResponse)
def knowledge_new(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    return HTMLResponse(_render_kb_form(None))


@app.post("/knowledge/new")
def knowledge_create(
    request: Request,
    title: str = Form(...),
    body: str = Form(""),
    tags: str = Form(""),
):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    fields = {"title": title, "body": body, "tags": tags}
    fields = {k: sanitize.sanitize(v) for k, v in fields.items()}
    mod = agent.moderate_entry(" ".join(str(v) for v in fields.values()))
    if not mod["ok"]:
        return HTMLResponse(_render_kb_form(fields, error=mod["reason"]), status_code=400)
    db.add_kb_entry(fields)
    return RedirectResponse("/knowledge", status_code=303)


@app.get("/knowledge/{eid}/edit", response_class=HTMLResponse)
def knowledge_edit(request: Request, eid: int):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    entry = db.get_kb_entry(eid)
    if not entry:
        raise HTTPException(404, "not found")
    return HTMLResponse(_render_kb_form(entry))


@app.post("/knowledge/{eid}/edit")
def knowledge_update(
    request: Request,
    eid: int,
    title: str = Form(...),
    body: str = Form(""),
    tags: str = Form(""),
):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    fields = {"title": title, "body": body, "tags": tags}
    fields = {k: sanitize.sanitize(v) for k, v in fields.items()}
    mod = agent.moderate_entry(" ".join(str(v) for v in fields.values()))
    if not mod["ok"]:
        return HTMLResponse(_render_kb_form({**fields, "id": eid}, error=mod["reason"]), status_code=400)
    db.update_kb_entry(eid, fields)
    return RedirectResponse("/knowledge", status_code=303)


@app.post("/knowledge/{eid}/delete")
def knowledge_delete(request: Request, eid: int):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    db.delete_kb_entry(eid)
    return RedirectResponse("/knowledge", status_code=303)


@app.get("/export")
def export_csv(request: Request):
    if not _logged_in(request):
        return RedirectResponse("/login", status_code=303)
    leads = db.list_leads()
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Name", "Handle", "Category", "Quantity", "Budget", "Phone", "Product", "Date", "Status"])
    for l in leads:
        writer.writerow(
            [
                l.get("name") or "",
                l.get("handle") or "",
                l.get("category") or "",
                l.get("quantity") or "",
                l.get("budget") or "",
                l.get("phone") or "",
                l.get("product") or "",
                l.get("created_at") or "",
                l.get("status") or "",
            ]
        )
    return Response(
        content=out.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=nova-gifts-leads.csv"},
    )
