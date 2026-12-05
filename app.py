"""Web app (WSGI).

Local run:  set LF_SIGNUP_CODE, then  python app.py  and open http://127.0.0.1:8000
Hosting:    see README.md
"""
import hmac
import os
from html import escape
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, urlencode, urlsplit
from wsgiref.simple_server import make_server

from auth import SESSION_SECONDS, Auth
from matching import find_matches
from storage import CATEGORIES, LOCATIONS, STATUSES, Store, today

CSS = """
:root{--ink:#17153b;--violet:#5b3df5;--coral:#ff5c6c;--sun:#ffc93c;--mint:#12b886;--paper:#fff8ec}
*{box-sizing:border-box}
body{margin:0;font-family:'Trebuchet MS',system-ui,sans-serif;color:var(--ink);background:var(--paper) radial-gradient(#e9dcc3 1px,transparent 1px) 0 0/20px 20px}
header{background:linear-gradient(120deg,var(--violet),#a03df0 55%,var(--coral));color:#fff;padding:22px 16px;border-bottom:4px solid var(--ink)}
header>div,main{max-width:920px;margin:auto}main{padding:20px 16px}
h1{margin:0;font-size:clamp(1.8rem,6vw,2.8rem);letter-spacing:-1px;text-shadow:3px 3px 0 var(--ink)}
header p{margin:6px 0 14px;font-size:1.05rem}
nav{display:flex;flex-wrap:wrap;gap:8px;align-items:center}nav a,nav button{margin:0;padding:8px 15px;border:2px solid var(--ink);border-radius:30px;background:#fff;color:var(--ink);font:700 .9rem inherit;font-family:inherit;text-decoration:none;box-shadow:3px 3px 0 var(--ink)}
h2{font-size:1.5rem}
.card{background:#fff;border:2px solid var(--ink);border-radius:16px;padding:16px;margin-bottom:18px;box-shadow:5px 5px 0 var(--ink);overflow-wrap:anywhere}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:18px}.grid .card{margin:0}
.item{position:relative;transition:transform .15s}.item:hover{transform:translateY(-4px) rotate(-.5deg)}
.icon{font-size:2rem;display:inline-block;background:var(--paper);border:2px dashed var(--ink);border-radius:50%;width:60px;height:60px;line-height:56px;text-align:center}
.item h3{margin:10px 0 4px}
label{display:block;font-weight:700;margin:12px 0 4px}
input,select,textarea{width:100%;padding:10px;font:inherit;border:2px solid var(--ink);border-radius:10px;background:#fff}
:focus-visible{outline:3px solid var(--sun);outline-offset:2px}
main button{padding:11px 20px;margin-top:14px;background:var(--violet);color:#fff;border:2px solid var(--ink);border-radius:30px;font:inherit;font-weight:700;cursor:pointer;box-shadow:3px 3px 0 var(--ink)}
button:active{transform:translate(2px,2px)}
.row{display:flex;gap:10px;flex-wrap:wrap;align-items:end}.row>*{flex:1;min-width:130px}
.narrow{max-width:520px}.pair>.card{min-width:230px}
.stats{display:flex;gap:12px;margin-bottom:20px}.stat{flex:1;text-align:center;margin:0;padding:10px}.stat b{display:block;font-size:2rem}
.tag{float:right;padding:4px 12px;border:2px solid var(--ink);border-radius:6px;font-size:.75rem;font-weight:800;text-transform:uppercase;transform:rotate(5deg)}
.Lost{background:var(--coral);color:var(--ink)}.Found{background:var(--sun)}.Returned{background:#8ce9c4}
.msg{background:#c9f7e3}.err{background:#ffd5d9}small{color:#55527a}
meter{width:100%;height:20px}
"""

ICONS = {"ID Card": "🪪", "Books": "📚", "Water Bottle": "🧴", "Keys": "🔑",
         "Electronics": "🎧", "Bag": "🎒", "Clothing": "🧥", "Other": "📦"}


def options(values, selected="", blank=None):
    out = f'<option value="">{blank}</option>' if blank else ""
    for v in values:
        mark = " selected" if v == selected else ""
        out += f'<option value="{escape(v)}"{mark}>{escape(v.title() if v.islower() else v)}</option>'
    return out


def nav(user):
    if not user:
        return '<a href="/login">Log in</a><a href="/register">Register</a>'
    export = '<a href="/export.csv">Export CSV</a>' if user["is_admin"] else ""
    return ('<a href="/">Search</a><a href="/report">Report item</a>'
            f'<a href="/matches">Matches</a>{export}'
            f'<form method="post" action="/logout" style="display:inline">{token(user)}'
            f'<button>Log out ({escape(user["username"])})</button></form>')


def token(user):
    return f'<input type="hidden" name="csrf" value="{user["csrf"]}">'


def can_edit(user, item):
    """Admins edit anything. Owners edit their own report until it is linked."""
    return bool(user["is_admin"]) or (item["owner_id"] == user["id"] and not item["matched_id"])


def page(title, body, msg="", err="", user=None):
    note = f'<div class="card msg">{escape(msg)}</div>' if msg else ""
    note += f'<div class="card err">{escape(err)}</div>' if err else ""
    return (f'<!doctype html><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{title}</title>'
            f'<style>{CSS}</style><header><div><h1>🔎 Campus Lost &amp; Found</h1>'
            '<p>Lost something? Found something? Let&#39;s get it home.</p>'
            f'<nav>{nav(user)}</nav></div></header><main>{note}<h2>{title}</h2>{body}</main>')


def describe(item):
    return (f'<span class="tag {item["status"]}">{item["status"]}</span>'
            f'<span class="icon" aria-hidden="true">{ICONS.get(item["category"], "📦")}</span>'
            f'<h3>{escape(item["name"])}</h3>'
            f'<small>#{item["id"]} · {item["report_type"].title()} report · {escape(item["category"])}<br>'
            f'📍 {escape(item["location"])} · 📅 {item["event_date"]}</small>'
            f'<p>{escape(item["description"])}</p>✉️ {escape(item["contact"])}')


def search_page(store, user, q, msg="", err=""):
    f = {k: q.get(k, "") for k in ("text", "category", "location", "status", "report_type")}
    form = (
        '<form class="card row">'
        f'<div><label>Keyword</label><input name="text" value="{escape(f["text"])}"></div>'
        f'<div><label>Category</label><select name="category">{options(CATEGORIES, f["category"], "All")}</select></div>'
        f'<div><label>Location</label><select name="location">{options(LOCATIONS, f["location"], "All")}</select></div>'
        f'<div><label>Status</label><select name="status">{options(STATUSES, f["status"], "All")}</select></div>'
        f'<div><label>Report type</label><select name="report_type">{options(["lost", "found"], f["report_type"], "All")}</select></div>'
        '<button>Search</button></form>')
    items = store.search(**f)
    cards = ""
    for i in items:
        update = ""
        if can_edit(user, i):
            update = (f'<form method="post" action="/status" class="row">{token(user)}'
                      f'<input type="hidden" name="id" value="{i["id"]}">'
                      f'<select name="status" aria-label="New status">{options(STATUSES, i["status"])}</select>'
                      '<button>Update status</button></form>')
        cards += f'<div class="card item">{describe(i)}{update}</div>'
    everything = store.search()
    stats = "".join(
        f'<div class="card stat {name}"><b>{sum(i["status"] == name for i in everything)}</b>{name}</div>'
        for name in STATUSES)
    empty = '<div class="card">🕵️ Nothing here yet. Try other filters or report an item.</div>'
    results = f'<div class="grid">{cards}</div>' if cards else empty
    return page("Search reports", f'<div class="stats">{stats}</div>' + form
                + f"<p>{len(items)} result(s)</p>" + results, msg, err, user)


def report_page(user, values=None, err=""):
    v = values or {}
    get = lambda k, d="": escape(v.get(k, d))
    now = today().isoformat()
    body = (
        f'<form class="card narrow" method="post" action="/report">{token(user)}'
        f'<label>I have…</label><select name="report_type">'
        f'<option value="lost">Lost an item</option>'
        f'<option value="found"{" selected" if v.get("report_type") == "found" else ""}>Found an item</option></select>'
        f'<label>Item name</label><input name="name" required maxlength="80" value="{get("name")}">'
        f'<label>Category</label><select name="category">{options(CATEGORIES, v.get("category", ""))}</select>'
        '<label>Description (colour, brand, marks; no ID numbers)</label>'
        f'<textarea name="description" required maxlength="500" rows="3">{get("description")}</textarea>'
        f'<label>Location</label><select name="location">{options(LOCATIONS, v.get("location", ""))}</select>'
        f'<label>Date lost / found</label><input type="date" name="event_date" required max="{now}" value="{get("event_date", now)}">'
        f'<label>Your contact (email or phone)</label><input name="contact" required maxlength="100" value="{get("contact")}">'
        '<button>Submit report</button></form>')
    return page("Report an item", body, err=err, user=user)


def return_form(user, lost, found):
    return ('<form method="post" action="/return" onsubmit="return confirm(\'Has the owner received this item?\')">'
            f'{token(user)}<input type="hidden" name="lost_id" value="{lost["id"]}">'
            f'<input type="hidden" name="found_id" value="{found["id"]}">'
            '<button>Confirm returned to owner</button></form>')


def matches_page(store, user, msg="", err=""):
    cards = ""
    for points, reasons, lost, found in find_matches(store):
        cards += (
            f'<div class="card"><b>🎯 Match score {points}/100</b><br>'
            f'<meter max="100" value="{points}">{points}%</meter><br><small>{escape("; ".join(reasons))}</small>'
            f'<div class="row pair" style="align-items:start"><div class="card">{describe(lost)}</div>'
            f'<div class="card">{describe(found)}</div></div>'
            + (return_form(user, lost, found) if user["is_admin"] or lost["owner_id"] == user["id"] else "")
            + '</div>')
    return page("Possible matches", cards or "<p>No possible matches yet.</p>", msg, err, user)


def account_page(kind, msg="", err=""):
    register = kind == "register"
    extra = ('<label>Campus signup code</label><input name="code" type="password" required>'
             if register else "")
    title = "Register" if register else "Log in"
    body = (f'<form class="card narrow" method="post" action="/{kind}">'
            '<label>Username</label><input name="username" required maxlength="30" autocomplete="username">'
            '<label>Password</label><input name="password" type="password" required maxlength="128">'
            f'{extra}<button>{title}</button></form>')
    return page(title, body, msg, err)


def make_app(store, signup_code="", secure_cookie=False):
    auth = Auth(store)

    def application(environ, start_response):
        def send(body, status="200 OK", kind="text/html", extra=()):
            data = body.encode()
            start_response(status, [
                ("Content-Type", f"{kind}; charset=utf-8"),
                ("Content-Length", str(len(data))),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("X-Frame-Options", "DENY"), *extra])
            return [data]

        def redirect(path, msg="", cookie=None):
            headers = [("Location", path + ("?" + urlencode({"msg": msg}) if msg else ""))]
            if cookie is not None:
                value, age = cookie
                flags = "; Secure" if secure_cookie else ""
                headers.append(("Set-Cookie", f"session={value}; Max-Age={age}; Path=/;"
                                              f" HttpOnly; SameSite=Lax{flags}"))
            start_response("303 See Other", headers + [("Content-Length", "0")])
            return [b""]

        def denied():
            return send(page("Not allowed", "", user=user), "403 Forbidden")

        path, method = environ.get("PATH_INFO", "/"), environ["REQUEST_METHOD"]
        try:
            session = SimpleCookie(environ.get("HTTP_COOKIE", "")).get("session")
        except CookieError:
            session = None
        session = session.value if session else ""
        user = auth.user_for(session) if session else None
        query = {k: v[0] for k, v in parse_qs(environ.get("QUERY_STRING", "")).items()}
        form = {}

        try:
            if method == "POST":
                origin = environ.get("HTTP_ORIGIN")
                if origin and urlsplit(origin).netloc != environ.get("HTTP_HOST"):
                    return denied()
                length = int(environ.get("CONTENT_LENGTH") or 0)
                if not 0 <= length <= 20_000:
                    raise ValueError("Request is too large.")
                raw = environ["wsgi.input"].read(length).decode()
                form = {k: v[0] for k, v in parse_qs(raw).items()}

                if path == "/register":
                    if not signup_code:
                        raise ValueError("Registration is closed: no signup code is set.")
                    if not hmac.compare_digest(form.get("code", "").encode(), signup_code.encode()):
                        raise ValueError("Wrong signup code.")
                    auth.register(form.get("username", ""), form.get("password", ""))
                    return redirect("/login", "Account created. Log in.")
                if path == "/login":
                    new = auth.login(form.get("username", ""), form.get("password", ""))
                    return redirect("/", cookie=(new, SESSION_SECONDS))

            if path in ("/login", "/register") and method == "GET":
                return send(account_page(path[1:], query.get("msg", "")))
            if not user:
                return redirect("/login")

            msg = query.get("msg", "")
            if method == "GET":
                if path == "/":
                    return send(search_page(store, user, query, msg))
                if path == "/report":
                    return send(report_page(user))
                if path == "/matches":
                    return send(matches_page(store, user, msg))
                if path == "/export.csv":
                    if not user["is_admin"]:
                        return denied()
                    return send(store.to_csv(), kind="text/csv", extra=[
                        ("Content-Disposition", 'attachment; filename="lost_and_found.csv"')])
            elif method == "POST":
                if not hmac.compare_digest(form.get("csrf", "").encode(), user["csrf"].encode()):
                    return denied()
                if path == "/logout":
                    auth.logout(session)
                    return redirect("/login", cookie=("", 0))
                if path == "/report":
                    keys = ("report_type", "name", "category", "description",
                            "location", "event_date", "contact")
                    new_id = store.add(**{k: form.get(k, "") for k in keys}, owner_id=user["id"])
                    return redirect("/matches", f"Report #{new_id} saved. Check below for matches.")
                if path == "/status":
                    item = store.get(int(form.get("id", "")))
                    if not item:
                        raise ValueError("Item not found.")
                    if not can_edit(user, item):
                        return denied()
                    store.set_status(item["id"], form.get("status", ""))
                    return redirect("/", "Status updated.")
                if path == "/return":
                    lost = store.get(int(form.get("lost_id", "")))
                    if not user["is_admin"] and (not lost or lost["owner_id"] != user["id"]):
                        return denied()
                    store.confirm_return(lost["id"] if lost else 0, int(form.get("found_id", "")))
                    return redirect("/matches", "Marked as returned.")
            return send(page("Page not found", "", user=user), "404 Not Found")
        except ValueError as error:
            bad = "400 Bad Request"
            if path in ("/login", "/register"):
                return send(account_page(path[1:], err=str(error)), bad)
            if not user:
                return send(page("Bad request", "", err=str(error)), bad)
            if path == "/report":
                return send(report_page(user, form, str(error)), bad)
            return send(search_page(store, user, {}, err=str(error)), bad)

    return application


if __name__ == "__main__":
    app = make_app(Store(), os.environ.get("LF_SIGNUP_CODE", ""))
    print("Running at http://127.0.0.1:8000  (Ctrl+C to stop)")
    with make_server("127.0.0.1", 8000, app) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
