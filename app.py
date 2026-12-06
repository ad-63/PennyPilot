import os, re, secrets, time, pathlib, hashlib, csv, io
from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal
from flask import Flask, jsonify, request, send_from_directory, session, send_file, Response
from werkzeug.security import generate_password_hash, check_password_hash
from changelog import VERSION, RELEASES
from flask.json.provider import DefaultJSONProvider
import mysql.connector

CFG = dict(
    host=os.getenv("DB_HOST", "localhost"),
    user=os.getenv("DB_USER", "root"),
    password=os.getenv("DB_PASS", ""),
    database="pennypilot"
)

class P(DefaultJSONProvider):
    @staticmethod
    def default(o):
        if isinstance(o, Decimal): return float(o)
        if isinstance(o, (date, timedelta)): return str(o)
        return DefaultJSONProvider.default(o)

app = Flask(__name__, static_folder="static")
app.json = P(app)
KF = pathlib.Path(__file__).parent / ".secret_key"
if not KF.exists(): KF.write_text(secrets.token_hex(32))
app.config.update(SECRET_KEY=os.getenv("SECRET_KEY") or KF.read_text(), SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(days=30), MAX_CONTENT_LENGTH=3 * 1024 * 1024)
AV = pathlib.Path(__file__).parent / "uploads" / "avatars"
AV.mkdir(parents=True, exist_ok=True)
EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,120}\.[^@\s]{2,}$")
FAILS = {}
EXP = [("Food","#f97316","🍜"),("Rent","#6366f1","🏠"),("Transportation","#06b6d4","🚌"),("Medicine","#ef4444","💊"),("Gym and Fitness","#22c55e","🏋️"),("Education","#a855f7","📚"),("Shopping","#ec4899","🛍️"),("Entertainment","#eab308","🎬"),("Utilities","#14b8a6","💡"),("Internet","#3b82f6","🌐"),("Travel","#f43f5e","✈️"),("Miscellaneous","#64748b","📦")]
INC = [("Salary","#10b981","💼"),("Allowance","#84cc16","🎒"),("Freelance","#0ea5e9","💻"),("Business","#f59e0b","🏪"),("Investments","#8b5cf6","📈"),("Gifts","#ec4899","🎁"),("Other income","#64748b","💰")]

def uid(): return session["uid"]

def strong(p): return len(p) >= 8 and re.search(r"[A-Za-z]", p) and re.search(r"\d", p)

def notify(user, kind, title, body=None):
    q("INSERT INTO notifications(user_id,kind,title,body) VALUES(%s,%s,%s,%s)", [user, kind, title[:120], body[:300] if body else None], write=True)

def sh(t): return hashlib.sha256(t.encode()).hexdigest()

def device(ua):
    ua = ua or ""
    b = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "Browser")
    o = next((n for k, n in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iOS"), ("Mac OS", "macOS"), ("Linux", "Linux")) if k in ua), "Unknown OS")
    return f"{b} on {o}"

OPEN = ("/api/auth/me", "/api/auth/login", "/api/auth/register")

@app.before_request
def guard():
    if not request.path.startswith("/api/"): return
    session.setdefault("csrf", secrets.token_hex(16))
    if "uid" in session:
        s = q("SELECT id,TIMESTAMPDIFF(SECOND,last_seen,NOW()) age FROM user_sessions WHERE token_hash=%s AND user_id=%s AND revoked=0", [sh(session.get("sid", "")), session["uid"]], one=True)
        if not s:
            session.clear()
            session["csrf"] = secrets.token_hex(16)
        elif s["age"] > 60:
            q("UPDATE user_sessions SET last_seen=NOW() WHERE id=%s", [s["id"]], write=True)
    if request.path not in OPEN and "uid" not in session: return jsonify(error="Please sign in"), 401
    if request.method not in ("GET", "HEAD") and request.headers.get("X-CSRF-Token") != session["csrf"]:
        return jsonify(error="Session refreshed. Please try again.", csrf=session["csrf"]), 403

app.register_error_handler(413, lambda e: (jsonify(error="File is too large"), 413))

T = {"expenses": dict(t="expenses", cat="expense_categories", d="expense_date", tm=True),
     "income": dict(t="income", cat="income_categories", d="income_date", tm=False)}
CT = {"expense": ("expense_categories", "expenses"), "income": ("income_categories", "income")}

def q(sql, args=(), one=False, write=False):
    db = mysql.connector.connect(**CFG)
    try:
        cur = db.cursor(dictionary=True)
        cur.execute(sql, args)
        if write:
            db.commit()
            return cur.lastrowid
        rows = cur.fetchall()
        return (rows[0] if rows else None) if one else rows
    finally:
        db.close()

def proc(name, args):
    db = mysql.connector.connect(**CFG)
    try:
        cur = db.cursor(dictionary=True)
        cur.callproc(name, args)
        return [r for res in cur.stored_results() for r in res.fetchall()]
    finally:
        db.close()

for E in (ValueError, KeyError, TypeError):
    app.register_error_handler(E, lambda e: (jsonify(error=str(e) if isinstance(e, ValueError) else "Invalid input"), 400))
app.register_error_handler(mysql.connector.Error, lambda e: (jsonify(error=e.msg if e.sqlstate == "45000" else "Database error"), 400))

def month_arg():
    m = request.args.get("month") or date.today().strftime("%Y-%m")
    if not re.fullmatch(r"\d{4}-\d{2}", m): raise ValueError("Bad month")
    return m

def day_arg(k, default):
    v = request.args.get(k) or default
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v): raise ValueError("Bad date")
    return v

def clean(d):
    try:
        amt = Decimal(str(d.get("amount")))
        ok = amt.is_finite() and 0 < amt < 10**10
    except Exception:
        ok = False
    if not ok: raise ValueError("Amount must be a positive number")
    title = (d.get("title") or "").strip()
    if not title or len(title) > 120: raise ValueError("Title is required (max 120 chars)")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d.get("date") or ""): raise ValueError("Invalid date")
    return title, amt, int(d["category_id"]), d["date"], int(d["payment_method_id"]), (d.get("note") or "")[:500], d.get("time") or None

def owns(table, cid):
    if not q(f"SELECT 1 FROM {table} WHERE id=%s AND user_id=%s", [cid, uid()], one=True): raise ValueError("Invalid category")

@app.get("/")
def index(): return send_from_directory("static", "index.html")

@app.get("/api/meta")
def meta():
    cats = lambda t, r: q(f"SELECT c.id,c.name,c.color,c.icon,c.archived,(SELECT IFNULL(SUM(amount),0) FROM {r} x WHERE x.category_id=c.id) total"
                          + f" FROM {t} c WHERE c.user_id=%s ORDER BY c.name", [uid()])
    return jsonify(expense_categories=cats("expense_categories", "expenses"), income_categories=cats("income_categories", "income"),
                   payment_methods=q("SELECT id,name FROM payment_methods ORDER BY id"),
                   settings=q("SELECT currency,date_format,theme FROM settings WHERE user_id=%s", [uid()], one=True))

@app.put("/api/settings")
def settings():
    d = request.get_json()
    cur, fmt, th = (d["currency"] or "Rs.").strip()[:8], d["date_format"], d.get("theme", "dark")
    if fmt not in ("YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY") or th not in ("dark", "light"): raise ValueError("Invalid setting")
    q("UPDATE settings SET currency=%s,date_format=%s,theme=%s WHERE user_id=%s", [cur, fmt, th, uid()], write=True)
    return jsonify(ok=True)

@app.get("/api/<any(expenses,income):kind>")
def lst(kind):
    c, a = T[kind], request.args
    d = c["d"]
    w, p = ["r.user_id=%s"], [uid()]
    if a.get("q"): w.append("(r.title LIKE %s OR r.note LIKE %s)"); p += [f"%{a['q']}%"] * 2
    for k, col in (("cat", "r.category_id"), ("pm", "r.payment_method_id")):
        if a.get(k): w.append(f"{col}=%s"); p.append(int(a[k]))
    if a.get("from"): w.append(f"r.{d}>=%s"); p.append(day_arg("from", ""))
    if a.get("to"): w.append(f"r.{d}<=%s"); p.append(day_arg("to", ""))
    if a.get("min"): w.append("r.amount>=%s"); p.append(Decimal(a["min"]))
    if a.get("max"): w.append("r.amount<=%s"); p.append(Decimal(a["max"]))
    order = {"date_asc": f"r.{d},r.id", "amt_desc": "r.amount DESC", "amt_asc": "r.amount"}.get(a.get("sort"), f"r.{d} DESC,r.id DESC")
    tm = "LEFT(r.expense_time,5)" if c["tm"] else "NULL"
    return jsonify(q(f"SELECT r.id,r.title,r.amount,r.category_id,c.name category,c.color,r.{d} date,{tm} time,r.payment_method_id,p.name payment_method,r.note "
                     f"FROM {c['t']} r JOIN {c['cat']} c ON c.id=r.category_id JOIN payment_methods p ON p.id=r.payment_method_id "
                     f"WHERE {' AND '.join(w)} ORDER BY {order} LIMIT 500", p))

@app.post("/api/<any(expenses,income):kind>")
def add(kind):
    c = T[kind]
    title, amt, cat, dt, pm, note, tm = clean(request.get_json())
    owns(c["cat"], cat)
    cols, vals = f"user_id,title,amount,category_id,{c['d']},payment_method_id,note", [uid(), title, amt, cat, dt, pm, note]
    if c["tm"]: cols += ",expense_time"; vals.append(tm)
    rid = q(f"INSERT INTO {c['t']} ({cols}) VALUES ({','.join(['%s'] * len(vals))})", vals, write=True)
    notify(uid(), "activity", "Expense added" if kind == "expenses" else "Income added", f"{title}: {amt:,.2f}")
    return jsonify(id=rid), 201

@app.put("/api/<any(expenses,income):kind>/<int:rid>")
def upd(kind, rid):
    c = T[kind]
    title, amt, cat, dt, pm, note, tm = clean(request.get_json())
    owns(c["cat"], cat)
    sets, vals = f"title=%s,amount=%s,category_id=%s,{c['d']}=%s,payment_method_id=%s,note=%s", [title, amt, cat, dt, pm, note]
    if c["tm"]: sets += ",expense_time=%s"; vals.append(tm)
    q(f"UPDATE {c['t']} SET {sets} WHERE id=%s AND user_id=%s", vals + [rid, uid()], write=True)
    return jsonify(ok=True)

@app.delete("/api/<any(expenses,income):kind>/<int:rid>")
def rm(kind, rid):
    q(f"DELETE FROM {T[kind]['t']} WHERE id=%s AND user_id=%s", [rid, uid()], write=True)
    return jsonify(ok=True)

def cat_fields(d):
    name, color, icon = (d.get("name") or "").strip(), d.get("color") or "#6366f1", (d.get("icon") or "💸")[:8]
    if not name or len(name) > 60 or not re.fullmatch(r"#[0-9a-fA-F]{6}", color): raise ValueError("Invalid category")
    return name, color, icon

@app.post("/api/categories/<any(expense,income):k>")
def cadd(k):
    d = request.get_json()
    cid = q(f"INSERT INTO {CT[k][0]}(user_id,name,color,icon) VALUES(%s,%s,%s,%s)", [uid(), *cat_fields(d)], write=True)
    return jsonify(id=cid), 201

@app.put("/api/categories/<any(expense,income):k>/<int:cid>")
def cupd(k, cid):
    d = request.get_json()
    q(f"UPDATE {CT[k][0]} SET name=%s,color=%s,icon=%s WHERE id=%s AND user_id=%s", [*cat_fields(d), cid, uid()], write=True)
    return jsonify(ok=True)

@app.delete("/api/categories/<any(expense,income):k>/<int:cid>")
def cdel(k, cid):
    t, r = CT[k]
    used = q(f"SELECT COUNT(*) n FROM {r} WHERE category_id=%s AND user_id=%s", [cid, uid()], one=True)["n"]
    if used: q(f"UPDATE {t} SET archived=1 WHERE id=%s AND user_id=%s", [cid, uid()], write=True)
    else: q(f"DELETE FROM {t} WHERE id=%s AND user_id=%s", [cid, uid()], write=True)
    return jsonify(archived=bool(used))

def t12(t):
    if not t: return None
    h = int(t[:2])
    return f"{(h % 12) or 12}:{t[3:5]} {'AM' if h < 12 else 'PM'}"

def tfix(rows):
    for r in rows: r["time"] = t12(r["time"])
    return rows

def prev_month(m):
    y, mm = int(m[:4]), int(m[5:])
    return f"{y - 1}-12" if mm == 1 else f"{y}-{mm - 1:02d}"

def daily(mo):
    return q("SELECT d,SUM(inc) income,SUM(exp) expense FROM (SELECT CAST(income_date AS CHAR) d,amount inc,0 exp FROM income WHERE user_id=%s AND LEFT(income_date,7)=%s "
             "UNION ALL SELECT CAST(expense_date AS CHAR),0,amount FROM expenses WHERE user_id=%s AND LEFT(expense_date,7)=%s) t GROUP BY d ORDER BY d", [uid(), mo, uid(), mo])

@app.get("/api/dashboard")
def dashboard():
    m = month_arg()
    t = q("SELECT IFNULL(SUM(income),0) i, IFNULL(SUM(expense),0) e FROM v_monthly WHERE user_id=%s AND month=%s", [uid(), m], one=True)
    allt = q("SELECT IFNULL(SUM(income),0)-IFNULL(SUM(expense),0) s FROM v_monthly WHERE user_id=%s", [uid()], one=True)
    n = q("SELECT (SELECT COUNT(*) FROM expenses WHERE user_id=%s AND LEFT(expense_date,7)=%s)+"
          "(SELECT COUNT(*) FROM income WHERE user_id=%s AND LEFT(income_date,7)=%s) n", [uid(), m, uid(), m], one=True)["n"]
    return jsonify(income=t["i"], expense=t["e"], balance=float(t["i"]) - float(t["e"]), savings=allt["s"], count=n,
                   wallets=q("SELECT p.name,(SELECT IFNULL(SUM(amount),0) FROM income WHERE user_id=%s AND payment_method_id=p.id)-"
                             "(SELECT IFNULL(SUM(amount),0) FROM expenses WHERE user_id=%s AND payment_method_id=p.id) balance FROM payment_methods p ORDER BY p.id", [uid(), uid()]),
                   breakdown=q("SELECT c.name,c.color,SUM(e.amount) total FROM expenses e JOIN expense_categories c ON c.id=e.category_id "
                               "WHERE e.user_id=%s AND LEFT(e.expense_date,7)=%s GROUP BY c.id,c.name,c.color ORDER BY total DESC", [uid(), m]),
                   income_sources=q("SELECT c.name,c.color,SUM(i.amount) total FROM income i JOIN income_categories c ON c.id=i.category_id "
                                    "WHERE i.user_id=%s AND LEFT(i.income_date,7)=%s GROUP BY c.id,c.name,c.color ORDER BY total DESC", [uid(), m]),
                   trend=q("SELECT * FROM (SELECT month,income,expense FROM v_monthly WHERE user_id=%s AND month<=%s ORDER BY month DESC LIMIT 12) x ORDER BY month", [uid(), m]),
                   recent=tfix(q("SELECT * FROM (SELECT 'expense' type,title,amount,expense_date date,LEFT(expense_time,5) time,id FROM expenses WHERE user_id=%s "
                            "UNION ALL SELECT 'income',title,amount,income_date,NULL,id FROM income WHERE user_id=%s) u ORDER BY date DESC,id DESC LIMIT 5", [uid(), uid()])),
                   daily=daily(m), daily_prev=daily(prev_month(m)),
                   year=q("SELECT month,income,expense FROM v_monthly WHERE user_id=%s AND month LIKE %s ORDER BY month", [uid(), m[:4] + "-%"]),
                   opening=float(q("SELECT IFNULL(SUM(income),0)-IFNULL(SUM(expense),0) o FROM v_monthly WHERE user_id=%s AND month<%s", [uid(), m], one=True)["o"]))

@app.get("/api/calendar")
def calendar_data():
    m = month_arg()
    day_sql = "SELECT CAST({c} AS CHAR) d,SUM(amount) total,COUNT(*) n FROM {t} WHERE user_id=%s AND LEFT({c},7)=%s GROUP BY {c} ORDER BY {c}"
    rows = q(day_sql.format(c="expense_date", t="expenses"), [uid(), m])
    inc = q(day_sql.format(c="income_date", t="income"), [uid(), m])
    total = sum(float(r["total"]) for r in rows)
    y, mo = int(m[:4]), int(m[5:])
    dim = monthrange(y, mo)[1]
    now = date.today()
    elapsed = now.day if (now.year, now.month) == (y, mo) else dim
    top = lambda lst: sorted(lst, key=lambda r: -r["total"])[:3]
    best = lambda lst: max((float(r["total"]) for r in lst), default=0)
    return jsonify(month=m, days=rows, total=total, average=total / elapsed, max=best(rows), top=top(rows),
                   income_days=inc, income_total=sum(float(r["total"]) for r in inc), income_max=best(inc), top_income=top(inc))

@app.get("/api/reports")
def reports():
    f, t = day_arg("from", date.today().replace(day=1).isoformat()), day_arg("to", date.today().isoformat())
    a = [uid(), f, t]
    e = q("SELECT IFNULL(SUM(amount),0) total,COUNT(*) n,MAX(amount) hi,MIN(amount) lo FROM expenses WHERE user_id=%s AND expense_date BETWEEN %s AND %s", a, one=True)
    i = q("SELECT IFNULL(SUM(amount),0) total,COUNT(*) n FROM income WHERE user_id=%s AND income_date BETWEEN %s AND %s", a, one=True)
    days = (date.fromisoformat(t) - date.fromisoformat(f)).days + 1
    pick = lambda o: q(f"SELECT title,amount,expense_date date FROM expenses WHERE user_id=%s AND expense_date BETWEEN %s AND %s ORDER BY amount {o},id LIMIT 1", a, one=True)
    return jsonify(expense=e, income=i, days=max(days, 1), avg_daily=float(e["total"]) / max(days, 1), highest=pick("DESC"), lowest=pick("ASC"),
                   by_category=q("SELECT c.name,c.color,SUM(x.amount) total,COUNT(*) n FROM expenses x JOIN expense_categories c ON c.id=x.category_id "
                                 "WHERE x.user_id=%s AND x.expense_date BETWEEN %s AND %s GROUP BY c.id,c.name,c.color ORDER BY total DESC", a),
                   by_source=q("SELECT c.name,c.color,SUM(x.amount) total,COUNT(*) n FROM income x JOIN income_categories c ON c.id=x.category_id "
                               "WHERE x.user_id=%s AND x.income_date BETWEEN %s AND %s GROUP BY c.id,c.name,c.color ORDER BY total DESC", a),
                   monthly=q("SELECT month,income,expense,income-expense net FROM v_monthly WHERE user_id=%s AND month BETWEEN %s AND %s ORDER BY month", [uid(), f[:7], t[:7]]))

@app.get("/api/insights")
def insights():
    m = month_arg()
    t = q("SELECT IFNULL(SUM(income),0) i, IFNULL(SUM(expense),0) e FROM v_monthly WHERE user_id=%s AND month=%s", [uid(), m], one=True)
    i, e = float(t["i"]), float(t["e"])
    out = [f"This month: income {i:,.2f}, expenses {e:,.2f}, net {i - e:,.2f}."]
    if i > 0: out.append(f"Savings rate is {(i - e) / i * 100:.1f}% of income." + (" Spending is above income." if e > i else ""))
    hist = q("SELECT c.name,LEFT(e.expense_date,7) m,SUM(e.amount) s FROM expenses e JOIN expense_categories c ON c.id=e.category_id "
             "WHERE e.user_id=%s AND LEFT(e.expense_date,7) BETWEEN LEFT(DATE_SUB(%s,INTERVAL 3 MONTH),7) AND %s GROUP BY c.name,m",
             [uid(), m + "-01", m])
    by = {}
    for r in hist: by.setdefault(r["name"], {})[r["m"]] = float(r["s"])
    for n, v in by.items():
        prev = [x for k, x in v.items() if k != m]
        cur = v.get(m, 0)
        if prev and cur > 1.5 * (sum(prev) / len(prev)) > 0:
            out.append(f"Unusually high: {n} is {cur:,.2f}, versus a recent average of {sum(prev) / len(prev):,.2f}.")
    return jsonify(out)

@app.get("/api/auth/me")
def me():
    u = q("SELECT id,name,email,tour_done,last_version,(avatar IS NOT NULL) has_avatar FROM users WHERE id=%s", [session["uid"]], one=True) if "uid" in session else None
    if u and u["last_version"] != VERSION:
        notify(u["id"], "version", f"PennyPilot updated to v{VERSION}", RELEASES[0]["summary"])
        q("UPDATE users SET last_version=%s WHERE id=%s", [VERSION, u["id"]], write=True)
    return jsonify(user=u and {k: u[k] for k in ("id", "name", "email", "tour_done", "has_avatar")}, csrf=session["csrf"])

@app.post("/api/auth/register")
def register():
    d = request.get_json()
    name, email, pw = (d["name"] or "").strip(), (d["email"] or "").strip().lower(), d["password"] or ""
    if not 2 <= len(name) <= 80: raise ValueError("Enter your full name")
    if not EMAIL.match(email) or len(email) > 120: raise ValueError("Enter a valid email address")
    if not strong(pw): raise ValueError("Password needs 8+ characters with letters and numbers")
    if pw != d.get("confirm"): raise ValueError("Passwords do not match")
    if q("SELECT 1 FROM users WHERE email=%s", [email], one=True): raise ValueError("This email is already registered")
    db = mysql.connector.connect(**CFG)
    try:
        cur = db.cursor()
        cur.execute("INSERT INTO users(name,email,password_hash,tour_done,last_version) VALUES(%s,%s,%s,0,%s)", [name, email, generate_password_hash(pw), VERSION])
        n = cur.lastrowid
        cur.execute("INSERT INTO settings(user_id) VALUES(%s)", [n])
        cur.executemany("INSERT INTO expense_categories(user_id,name,color,icon) VALUES(%s,%s,%s,%s)", [(n, *c) for c in EXP])
        cur.executemany("INSERT INTO income_categories(user_id,name,color,icon) VALUES(%s,%s,%s,%s)", [(n, *c) for c in INC])
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return jsonify(ok=True), 201

@app.post("/api/auth/login")
def login():
    d = request.get_json()
    email, now = (d.get("email") or "").strip().lower(), time.time()
    key = (email, request.remote_addr)
    FAILS[key] = [t for t in FAILS.get(key, []) if now - t < 900]
    if len(FAILS[key]) >= 5: return jsonify(error="Too many failed attempts. Try again in 15 minutes."), 429
    u = q("SELECT id,password_hash FROM users WHERE email=%s", [email], one=True)
    if not u or not check_password_hash(u["password_hash"], d.get("password") or ""):
        FAILS[key].append(now)
        return jsonify(error="Incorrect email or password"), 401
    FAILS.pop(key, None)
    tok = secrets.token_urlsafe(32)
    session.clear()
    session.update(uid=u["id"], sid=tok, csrf=secrets.token_hex(16))
    session.permanent = bool(d.get("remember"))
    q("DELETE FROM user_sessions WHERE user_id=%s AND (revoked=1 OR last_seen < NOW() - INTERVAL 31 DAY)", [u["id"]], write=True)
    q("INSERT INTO user_sessions(user_id,token_hash,ip,user_agent) VALUES(%s,%s,%s,%s)", [u["id"], sh(tok), request.remote_addr, (request.user_agent.string or "")[:200]], write=True)
    q("UPDATE users SET last_login=NOW() WHERE id=%s", [u["id"]], write=True)
    return jsonify(ok=True, csrf=session["csrf"])

@app.post("/api/auth/logout")
def logout():
    q("UPDATE user_sessions SET revoked=1 WHERE token_hash=%s AND user_id=%s", [sh(session.get("sid", "")), uid()], write=True)
    session.clear()
    session["csrf"] = secrets.token_hex(16)
    return jsonify(ok=True, csrf=session["csrf"])

@app.put("/api/auth/password")
def change_password():
    d = request.get_json()
    u = q("SELECT password_hash FROM users WHERE id=%s", [uid()], one=True)
    if not check_password_hash(u["password_hash"], d["current"] or ""): raise ValueError("Current password is incorrect")
    if not strong(d["new"] or ""): raise ValueError("Password needs 8+ characters with letters and numbers")
    if d["new"] != d.get("confirm"): raise ValueError("Passwords do not match")
    q("UPDATE users SET password_hash=%s WHERE id=%s", [generate_password_hash(d["new"]), uid()], write=True)
    q("UPDATE user_sessions SET revoked=1 WHERE user_id=%s AND token_hash<>%s", [uid(), sh(session.get("sid", ""))], write=True)
    notify(uid(), "security", "Password changed", "Your other sessions were signed out.")
    return jsonify(ok=True)

@app.get("/api/profile")
def profile():
    return jsonify(q("SELECT u.name,u.email,u.created_at,(u.avatar IS NOT NULL) has_avatar,s.currency,s.date_format FROM users u JOIN settings s ON s.user_id=u.id WHERE u.id=%s", [uid()], one=True))

@app.put("/api/profile")
def profile_put():
    d = request.get_json()
    name, cur, fmt = (d["name"] or "").strip(), (d["currency"] or "Rs.").strip()[:8], d["date_format"]
    if not 2 <= len(name) <= 80: raise ValueError("Enter your full name")
    if fmt not in ("YYYY-MM-DD", "DD/MM/YYYY", "MM/DD/YYYY"): raise ValueError("Invalid date format")
    q("UPDATE users SET name=%s WHERE id=%s", [name, uid()], write=True)
    q("UPDATE settings SET currency=%s,date_format=%s WHERE user_id=%s", [cur, fmt, uid()], write=True)
    notify(uid(), "account", "Profile updated")
    return jsonify(ok=True)

@app.post("/api/profile/avatar")
def avatar_up():
    f = request.files.get("file")
    if not f: raise ValueError("Choose an image")
    b = f.read(2 * 1024 * 1024 + 1)
    if len(b) > 2 * 1024 * 1024: raise ValueError("Image must be under 2 MB")
    ext = "png" if b[:8] == b"\x89PNG\r\n\x1a\n" else "jpg" if b[:3] == b"\xff\xd8\xff" else "webp" if b[:4] == b"RIFF" and b[8:12] == b"WEBP" else None
    if not ext: raise ValueError("Only PNG, JPG or WEBP images are allowed")
    name = f"{uid()}_{secrets.token_hex(8)}.{ext}"
    (AV / name).write_bytes(b)
    old = q("SELECT avatar FROM users WHERE id=%s", [uid()], one=True)["avatar"]
    q("UPDATE users SET avatar=%s WHERE id=%s", [name, uid()], write=True)
    if old: (AV / old).unlink(missing_ok=True)
    return jsonify(ok=True)

@app.get("/api/profile/avatar")
def avatar_get():
    n = q("SELECT avatar FROM users WHERE id=%s", [uid()], one=True)["avatar"]
    if not n: return jsonify(error="No picture"), 404
    return send_file(AV / n)

@app.get("/api/changelog")
def changelog():
    return jsonify(version=VERSION, releases=RELEASES)

@app.get("/api/notifications")
def notes():
    return jsonify(items=q("SELECT id,kind,title,body,is_read,created_at FROM notifications WHERE user_id=%s ORDER BY id DESC LIMIT 100", [uid()]),
                   unread=q("SELECT COUNT(*) n FROM notifications WHERE user_id=%s AND is_read=0", [uid()], one=True)["n"])

@app.get("/api/notifications/count")
def notes_count():
    return jsonify(unread=q("SELECT COUNT(*) n FROM notifications WHERE user_id=%s AND is_read=0", [uid()], one=True)["n"])

@app.post("/api/notifications/read-all")
def notes_read_all():
    q("UPDATE notifications SET is_read=1 WHERE user_id=%s", [uid()], write=True)
    return jsonify(ok=True)

@app.post("/api/notifications/<int:nid>/read")
def notes_read(nid):
    q("UPDATE notifications SET is_read=1 WHERE id=%s AND user_id=%s", [nid, uid()], write=True)
    return jsonify(ok=True)

@app.delete("/api/notifications/<int:nid>")
def notes_del(nid):
    q("DELETE FROM notifications WHERE id=%s AND user_id=%s", [nid, uid()], write=True)
    return jsonify(ok=True)

@app.delete("/api/notifications")
def notes_clear():
    q("DELETE FROM notifications WHERE user_id=%s", [uid()], write=True)
    return jsonify(ok=True)

@app.get("/api/feedback")
def fb_get():
    return jsonify(q("SELECT rating,kind,message,created_at,updated_at FROM feedback WHERE user_id=%s", [uid()], one=True))

@app.put("/api/feedback")
def fb_put():
    d = request.get_json()
    rating, kind, msg = int(d["rating"]), d.get("kind") or "feedback", (d.get("message") or "").strip()[:1000]
    if not 1 <= rating <= 5: raise ValueError("Choose a rating from 1 to 5")
    if kind not in ("feedback", "feature", "bug"): raise ValueError("Invalid feedback type")
    existed = q("SELECT 1 FROM feedback WHERE user_id=%s", [uid()], one=True)
    q("INSERT INTO feedback(user_id,rating,kind,message) VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE rating=VALUES(rating),kind=VALUES(kind),message=VALUES(message)", [uid(), rating, kind, msg or None], write=True)
    return jsonify(ok=True, updated=bool(existed))

@app.post("/api/tour/done")
def tour_done():
    q("UPDATE users SET tour_done=1 WHERE id=%s", [uid()], write=True)
    return jsonify(ok=True)

@app.get("/api/sessions")
def sessions():
    rows = q("SELECT id,ip,user_agent,created_at,last_seen,(token_hash=%s) cur FROM user_sessions WHERE user_id=%s AND revoked=0 ORDER BY last_seen DESC", [sh(session.get("sid", "")), uid()])
    return jsonify([dict(id=r["id"], ip=r["ip"], created_at=r["created_at"], last_seen=r["last_seen"], device=device(r["user_agent"]), current=bool(r["cur"])) for r in rows])

@app.delete("/api/sessions/<int:sid>")
def session_revoke(sid):
    s = q("SELECT token_hash FROM user_sessions WHERE id=%s AND user_id=%s AND revoked=0", [sid, uid()], one=True)
    if not s: return jsonify(error="Session not found"), 404
    if s["token_hash"] == sh(session.get("sid", "")): raise ValueError("Use Log out to end this session")
    q("UPDATE user_sessions SET revoked=1 WHERE id=%s AND user_id=%s", [sid, uid()], write=True)
    notify(uid(), "security", "Session revoked", "A signed-in device was signed out.")
    return jsonify(ok=True)

@app.post("/api/sessions/revoke-others")
def session_revoke_others():
    q("UPDATE user_sessions SET revoked=1 WHERE user_id=%s AND token_hash<>%s AND revoked=0", [uid(), sh(session.get("sid", ""))], write=True)
    notify(uid(), "security", "Other sessions signed out")
    return jsonify(ok=True)

@app.delete("/api/account")
def account_delete():
    d = request.get_json()
    u = q("SELECT email,password_hash,avatar FROM users WHERE id=%s", [uid()], one=True)
    if (d["email"] or "").strip().lower() != u["email"] or not check_password_hash(u["password_hash"], d["password"] or ""):
        raise ValueError("Email or password is incorrect")
    db = mysql.connector.connect(**CFG)
    try:
        cur = db.cursor()
        for t in ("expenses", "income"): cur.execute(f"DELETE FROM {t} WHERE user_id=%s", [uid()])
        cur.execute("DELETE FROM users WHERE id=%s", [uid()])
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    if u["avatar"]: (AV / u["avatar"]).unlink(missing_ok=True)
    session.clear()
    session["csrf"] = secrets.token_hex(16)
    return jsonify(ok=True)

def span():
    f, t = request.args.get("from"), request.args.get("to")
    return (day_arg("from", "") if f else None), (day_arg("to", "") if t else None)

def safe(v):
    s = "" if v is None else str(v)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

def attach(body, mime, name):
    return Response(body, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})

def tx_rows(kind, f, t):
    c = T[kind]
    d = c["d"]
    w, p = ["r.user_id=%s"], [uid()]
    if f: w.append(f"r.{d}>=%s"); p.append(f)
    if t: w.append(f"r.{d}<=%s"); p.append(t)
    tm = "LEFT(r.expense_time,5)" if c["tm"] else "NULL"
    return q(f"SELECT r.id,r.title,r.amount,c.name category,r.{d} date,{tm} time,p.name payment_method,r.note FROM {c['t']} r "
             f"JOIN {c['cat']} c ON c.id=r.category_id JOIN payment_methods p ON p.id=r.payment_method_id WHERE {' AND '.join(w)} ORDER BY r.{d},r.id", p)

def dataset(f=None, t=None):
    cats = lambda tb: q(f"SELECT name,color,icon,archived FROM {tb} WHERE user_id=%s ORDER BY name", [uid()])
    return dict(user=q("SELECT name,email,created_at FROM users WHERE id=%s", [uid()], one=True),
                settings=q("SELECT currency,date_format FROM settings WHERE user_id=%s", [uid()], one=True),
                expense_categories=cats("expense_categories"), income_categories=cats("income_categories"),
                expenses=tx_rows("expenses", f, t), income=tx_rows("income", f, t))

@app.get("/api/export/<any(expenses,income,categories):what>.csv")
def export_csv(what):
    buf = io.StringIO()
    w = csv.writer(buf)
    if what == "categories":
        w.writerow(["type", "name", "color", "icon", "archived", "total"])
        for k, (tb, r) in CT.items():
            for c in q(f"SELECT c.name,c.color,c.icon,c.archived,(SELECT IFNULL(SUM(amount),0) FROM {r} x WHERE x.category_id=c.id) total FROM {tb} c WHERE c.user_id=%s ORDER BY c.name", [uid()]):
                w.writerow([k, safe(c["name"]), c["color"], c["icon"], c["archived"], c["total"]])
    else:
        f, t = span()
        w.writerow(["id", "title", "amount", "category", "date", "time", "payment_method", "note"])
        for r in tx_rows(what, f, t):
            w.writerow([r["id"], safe(r["title"]), r["amount"], safe(r["category"]), r["date"], r["time"] or "", r["payment_method"], safe(r["note"])])
    notify(uid(), "export", f"{what.capitalize()} CSV exported")
    return attach("\ufeff" + buf.getvalue(), "text/csv", f"pennypilot_{what}_{date.today()}.csv")

@app.get("/api/export/data.json")
def export_json():
    f, t = span()
    body = dict(exported_at=datetime.now().isoformat(timespec="seconds"), range=dict(**{"from": f}, to=t), **dataset(f, t))
    notify(uid(), "export", "Data exported as JSON")
    return attach(app.json.dumps(body, indent=1, ensure_ascii=False), "application/json", f"pennypilot_data_{date.today()}.json")

@app.get("/api/backup")
def backup():
    body = dict(app="PennyPilot", version=VERSION, type="backup", created_at=datetime.now().isoformat(timespec="seconds"), **dataset())
    data = app.json.dumps(body, indent=1, ensure_ascii=False)
    notify(uid(), "backup", "Backup created", f"{len(body['expenses'])} expenses and {len(body['income'])} income records")
    return attach(data, "application/json", f"pennypilot_backup_{date.today()}.json")

if __name__ == "__main__":
    app.run(debug=True)
