import base64
import csv
import hashlib
import hmac
import io
import json
import mimetypes
import os
import secrets
import sqlite3
import threading
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlparse


ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.environ.get("DATABASE_PATH", ROOT / "reputation_mvp.db"))
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", ROOT / "uploads"))
SESSION_HOURS = 8
NO_SHOPS_SCOPE = "__none__"
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_IMAGE_BYTES = 5 * 1024 * 1024
LOGIN_FAILURE_LIMIT = 5
LOGIN_FAILURE_WINDOW = timedelta(minutes=10)
LOGIN_FAILURES = {}
LOGIN_FAILURE_LOCK = threading.Lock()


def now():
    return datetime.now()


def now_text():
    return now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def column_names(conn, table):
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def add_column(conn, table, definition):
    name = definition.split()[0]
    if name not in column_names(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")


def password_hash(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 180000).hex()
    return f"{salt}${digest}"


def password_ok(password, stored):
    try:
        salt, expected = stored.split("$", 1)
        actual = password_hash(password, salt).split("$", 1)[1]
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def init_db():
    UPLOAD_DIR.mkdir(exist_ok=True)
    with connect() as conn:
        add_column(conn, "users", "password_hash TEXT")
        add_column(conn, "users", "allowed_platforms TEXT DEFAULT 'all'")
        add_column(conn, "users", "allowed_shops TEXT DEFAULT 'all'")
        add_column(conn, "users", "status TEXT DEFAULT 'active'")
        add_column(conn, "users", "parent_user_id INTEGER")
        add_column(conn, "users", "created_by INTEGER")
        add_column(conn, "users", "distribution_batch_id INTEGER")
        add_column(conn, "users", "must_change_password INTEGER DEFAULT 0")
        add_column(conn, "users", "last_login_at TEXT")
        add_column(conn, "review_orders", "order_status TEXT DEFAULT '已完成'")
        add_column(conn, "review_orders", "refund_status TEXT DEFAULT '无退款'")
        add_column(conn, "review_orders", "review_url TEXT")
        add_column(conn, "review_orders", "campaign_id INTEGER")
        migrate_review_orders(conn)
        add_column(conn, "review_invitations", "expires_at TEXT")
        add_column(conn, "review_invitations", "provider_status TEXT DEFAULT '待发送'")
        add_column(conn, "review_invitations", "opened_at TEXT")
        add_column(conn, "customer_feedback", "authorization_scope TEXT")
        add_column(conn, "customer_feedback", "authorization_revoked_at TEXT")
        add_column(conn, "growth_tasks", "priority TEXT DEFAULT 'P2'")
        add_column(conn, "growth_tasks", "resolution_note TEXT")
        add_column(conn, "growth_tasks", "updated_at TEXT")
        add_column(conn, "reward_records", "coupon_code TEXT")
        add_column(conn, "reward_records", "issued_at TEXT")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_sessions (
              token TEXT PRIMARY KEY, user_id INTEGER NOT NULL, expires_at TEXT NOT NULL,
              created_at TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES users(id)
            );
            CREATE TABLE IF NOT EXISTS outreach_campaigns (
              id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, channel TEXT NOT NULL,
              status TEXT NOT NULL, delay_days INTEGER NOT NULL DEFAULT 7,
              expiry_days INTEGER NOT NULL DEFAULT 30, low_score_threshold INTEGER NOT NULL DEFAULT 2,
              media_reward_name TEXT, coupon_enabled INTEGER NOT NULL DEFAULT 1,
              created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS feedback_media (
              id INTEGER PRIMARY KEY AUTOINCREMENT, feedback_id INTEGER NOT NULL,
              original_name TEXT NOT NULL, file_name TEXT NOT NULL, mime_type TEXT NOT NULL,
              file_size INTEGER NOT NULL, authorization_scope TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT '已授权', created_at TEXT NOT NULL,
              FOREIGN KEY(feedback_id) REFERENCES customer_feedback(id)
            );
            CREATE TABLE IF NOT EXISTS task_logs (
              id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL,
              actor TEXT NOT NULL, action TEXT NOT NULL, note TEXT NOT NULL,
              created_at TEXT NOT NULL, FOREIGN KEY(task_id) REFERENCES growth_tasks(id)
            );
            CREATE TABLE IF NOT EXISTS review_link_settings (
              platform TEXT PRIMARY KEY, url_template TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
              updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS outreach_outbox (
              id INTEGER PRIMARY KEY AUTOINCREMENT, invitation_id INTEGER NOT NULL,
              channel TEXT NOT NULL, provider TEXT NOT NULL, recipient_mask TEXT NOT NULL,
              status TEXT NOT NULL, last_error TEXT, created_at TEXT NOT NULL,
              FOREIGN KEY(invitation_id) REFERENCES review_invitations(id)
            );
            """
        )
        add_column(conn, "outreach_outbox", "scheduled_at TEXT")
        seed_users(conn)
        seed_campaign(conn)
        seed_review_links(conn)
        conn.execute("UPDATE review_invitations SET expires_at = COALESCE(expires_at, datetime(created_at, '+30 days'))")
        conn.execute("UPDATE growth_tasks SET updated_at = COALESCE(updated_at, created_at)")
        conn.execute("UPDATE reward_records SET coupon_code=NULL, status='待对接', reward_name='待对接复购权益' WHERE status<>'已发放' AND (coupon_code LIKE 'UGC%' OR (coupon_code IS NULL AND reward_name='10元复购券'))")


def migrate_review_orders(conn):
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='review_orders'").fetchone()
    if not row or "platform_order_id TEXT NOT NULL UNIQUE" not in (row["sql"] or ""):
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_review_orders_scope ON review_orders(platform, shop_name, platform_order_id)")
        return
    conn.executescript(
        """
        CREATE TABLE review_orders_new (
          id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, shop_name TEXT NOT NULL,
          platform_order_id TEXT NOT NULL, buyer_mask TEXT NOT NULL, product_name TEXT NOT NULL,
          completed_at TEXT NOT NULL, invite_status TEXT NOT NULL DEFAULT '待触达', created_at TEXT NOT NULL,
          order_status TEXT DEFAULT '已完成', refund_status TEXT DEFAULT '无退款', review_url TEXT, campaign_id INTEGER
        );
        INSERT INTO review_orders_new(id, platform, shop_name, platform_order_id, buyer_mask, product_name, completed_at, invite_status, created_at, order_status, refund_status, review_url, campaign_id)
        SELECT id, platform, shop_name, platform_order_id, buyer_mask, product_name, completed_at, invite_status, created_at, order_status, refund_status, review_url, campaign_id FROM review_orders;
        DROP TABLE review_orders;
        ALTER TABLE review_orders_new RENAME TO review_orders;
        CREATE UNIQUE INDEX ux_review_orders_scope ON review_orders(platform, shop_name, platform_order_id);
        """
    )


def seed_users(conn):
    production = os.environ.get("APP_ENV") == "production"
    if production:
        bootstrap_password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD", "")
        if len(bootstrap_password) < 12:
            raise RuntimeError("生产环境必须配置至少12位的BOOTSTRAP_ADMIN_PASSWORD")
        users = [("admin", "技术经理", "admin", "all", "all", bootstrap_password)]
    else:
        users = [
            ("admin", "技术经理", "admin", "all", "all", "admin123"),
            ("ops", "运营主管", "supervisor", "all", "all", "ops123"),
            ("operator", "运营专员", "ops", "all", "all", "operator123"),
            ("service", "拼多多售后客服", "service", "拼多多", "PDD-日化旗舰店01", "service123"),
            ("viewer", "部门只读领导", "viewer", "all", "all", "viewer123"),
        ]
    for username, display, role, platforms, shops, password in users:
        must_change_password = 1 if production and username == "admin" else 0
        row = conn.execute("SELECT id, password_hash FROM users WHERE username = ?", (username,)).fetchone()
        if row:
            if not row["password_hash"]:
                conn.execute("UPDATE users SET password_hash=?, display_name=?, role=?, allowed_platforms=?, allowed_shops=?, status='active', must_change_password=? WHERE id=?", (password_hash(password), display, role, platforms, shops, must_change_password, row["id"]))
            else:
                conn.execute("UPDATE users SET display_name=?, role=?, allowed_platforms=?, allowed_shops=?, status='active' WHERE id=?", (display, role, platforms, shops, row["id"]))
        else:
            conn.execute("INSERT INTO users(username, display_name, role, password_hash, allowed_platforms, allowed_shops, status, must_change_password, created_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?)", (username, display, role, password_hash(password), platforms, shops, must_change_password, now_text()))
    ids = {row["username"]: row["id"] for row in conn.execute("SELECT id, username FROM users WHERE username IN ('admin','ops','operator','service','viewer')").fetchall()}
    if ids.get("admin") and ids.get("ops"):
        conn.execute("UPDATE users SET parent_user_id=?, created_by=? WHERE id=?", (ids["admin"], ids["admin"], ids["ops"]))
    for username in ["operator", "service", "viewer"]:
        if ids.get("ops") and ids.get(username):
            conn.execute("UPDATE users SET parent_user_id=?, created_by=? WHERE id=?", (ids["ops"], ids["ops"], ids[username]))


def seed_campaign(conn):
    if not conn.execute("SELECT id FROM outreach_campaigns LIMIT 1").fetchone():
        stamp = now_text()
        conn.execute("INSERT INTO outreach_campaigns(name, channel, status, delay_days, expiry_days, low_score_threshold, media_reward_name, coupon_enabled, created_by, created_at, updated_at) VALUES (?, ?, '启用', 7, 30, 2, ?, 0, 'system', ?, ?)", ("签收后真实体验计划", "待接入合规渠道", "待对接复购权益", stamp, stamp))


def seed_review_links(conn):
    stamp = now_text()
    for platform in ["淘宝", "拼多多", "京东", "抖店"]:
        conn.execute("INSERT OR IGNORE INTO review_link_settings(platform, url_template, enabled, updated_at) VALUES (?, ?, 1, ?)", (platform, "", stamp))


def json_response(handler, status, payload, extra_headers=None):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    for key, value in (extra_headers or {}).items():
        handler.send_header(key, value)
    handler.end_headers()
    handler.wfile.write(body)


def text_response(handler, status, content_type, body, filename=None):
    data = body.encode("utf-8-sig") if isinstance(body, str) else body
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(data)))
    if filename:
        handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    handler.end_headers()
    handler.wfile.write(data)


def read_json(handler):
    length = int(handler.headers.get("Content-Length", "0"))
    if length > 12 * 1024 * 1024:
        raise ValueError("请求体过大")
    return json.loads(handler.rfile.read(length).decode("utf-8") or "{}")


def cookie_token(handler):
    cookie = SimpleCookie(handler.headers.get("Cookie", ""))
    return cookie.get("pilot_session").value if cookie.get("pilot_session") else ""


def current_user(handler):
    token = cookie_token(handler)
    if not token:
        return None
    with connect() as conn:
        row = conn.execute("SELECT users.id, users.username, users.display_name, users.role, users.allowed_platforms, users.allowed_shops, users.parent_user_id, users.must_change_password, users.last_login_at, user_sessions.expires_at FROM user_sessions JOIN users ON users.id=user_sessions.user_id WHERE user_sessions.token=? AND users.status='active'", (token,)).fetchone()
        if not row or row["expires_at"] < now_text():
            return None
    return dict(row)


def user_can_write(user):
    return user and user["role"] in {"admin", "supervisor", "ops", "service"}


def user_is_admin(user):
    return user and user["role"] == "admin"


def allowed_platforms(user):
    value = user.get("allowed_platforms", "all") if user else ""
    return None if value == "all" else {item.strip() for item in value.split(",") if item.strip()}


def allowed_shops(user):
    value = user.get("allowed_shops", "all") if user else ""
    return None if value == "all" else {item.strip() for item in value.split(",") if item.strip()}


def audit(conn, user, action, target, detail):
    actor = user["display_name"] if user else "public"
    conn.execute("INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)", (actor, action, target, detail, now_text()))


def login_attempt_key(handler, username):
    forwarded = str(handler.headers.get("X-Forwarded-For") or "").split(",", 1)[0].strip()
    remote = forwarded or str(getattr(handler, "client_address", ("unknown",))[0])
    return remote, username.lower()


def login_retry_after(key):
    cutoff = now() - LOGIN_FAILURE_WINDOW
    with LOGIN_FAILURE_LOCK:
        failures = [stamp for stamp in LOGIN_FAILURES.get(key, []) if stamp > cutoff]
        if failures:
            LOGIN_FAILURES[key] = failures
        else:
            LOGIN_FAILURES.pop(key, None)
        if len(failures) < LOGIN_FAILURE_LIMIT:
            return 0
        return max(1, int((failures[0] + LOGIN_FAILURE_WINDOW - now()).total_seconds()))


def record_login_failure(key):
    cutoff = now() - LOGIN_FAILURE_WINDOW
    with LOGIN_FAILURE_LOCK:
        failures = [stamp for stamp in LOGIN_FAILURES.get(key, []) if stamp > cutoff]
        failures.append(now())
        LOGIN_FAILURES[key] = failures[-LOGIN_FAILURE_LIMIT:]


def clear_login_failures(key):
    with LOGIN_FAILURE_LOCK:
        LOGIN_FAILURES.pop(key, None)


def login(handler, payload):
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    attempt_key = login_attempt_key(handler, username)
    retry_after = login_retry_after(attempt_key)
    if retry_after:
        json_response(handler, 429, {"ok": False, "message": "登录失败次数过多，请稍后再试", "retry_after": retry_after}, {"Retry-After": str(retry_after)})
        return
    with connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE username=? AND status='active'", (username,)).fetchone()
        if not user or not password_ok(password, user["password_hash"] or ""):
            record_login_failure(attempt_key)
            json_response(handler, 401, {"ok": False, "message": "账号或密码错误"})
            return
        clear_login_failures(attempt_key)
        token = secrets.token_urlsafe(32)
        expires = (now() + timedelta(hours=SESSION_HOURS)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("DELETE FROM user_sessions WHERE expires_at < ?", (now_text(),))
        conn.execute("INSERT INTO user_sessions(token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)", (token, user["id"], expires, now_text()))
        conn.execute("UPDATE users SET last_login_at=? WHERE id=?", (now_text(), user["id"]))
        audit(conn, dict(user), "login", username, "管理端登录")
    secure = "; Secure" if os.environ.get("PUBLIC_BASE_URL", "").lower().startswith("https://") else ""
    json_response(handler, 200, {"ok": True, "user": {"id": user["id"], "username": username, "display_name": user["display_name"], "role": user["role"], "allowed_platforms": user["allowed_platforms"], "allowed_shops": user["allowed_shops"], "parent_user_id": user["parent_user_id"], "must_change_password": bool(user["must_change_password"])}}, {"Set-Cookie": f"pilot_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_HOURS * 3600}{secure}"})


def change_password(user, payload):
    old_password = str(payload.get("old_password") or "")
    new_password = str(payload.get("new_password") or "")
    if len(new_password) < 8:
        return 422, {"ok": False, "message": "新密码至少8位"}
    if new_password == old_password:
        return 422, {"ok": False, "message": "新密码不能与原密码相同"}
    with connect() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id=?", (user["id"],)).fetchone()
        if not row or not password_ok(old_password, row["password_hash"] or ""):
            return 401, {"ok": False, "message": "原密码不正确"}
        conn.execute("UPDATE users SET password_hash=?, must_change_password=0 WHERE id=?", (password_hash(new_password), user["id"]))
        audit(conn, user, "change_password", user["username"], "用户修改登录密码")
    return 200, {"ok": True, "message": "密码修改成功"}


def sign_token(raw):
    secret = os.environ.get("FEEDBACK_TOKEN_SECRET", "local-pilot-secret-change-before-production")
    signature = hmac.new(secret.encode(), raw.encode(), hashlib.sha256).hexdigest()[:24]
    return f"{raw}.{signature}"


def valid_signature(token):
    if token.startswith("demo-"):
        return True
    try:
        raw, signature = token.rsplit(".", 1)
        return hmac.compare_digest(sign_token(raw), token)
    except ValueError:
        return False


def scoped_clause(user, prefix="review_orders"):
    platforms = allowed_platforms(user)
    shops = allowed_shops(user)
    clauses, params = [], []
    if platforms:
        clauses.append(f"{prefix}.platform IN ({','.join('?' for _ in platforms)})")
        params.extend(sorted(platforms))
    if shops:
        clauses.append(f"{prefix}.shop_name IN ({','.join('?' for _ in shops)})")
        params.extend(sorted(shops))
    return (" WHERE " + " AND ".join(clauses), params) if clauses else ("", [])


def snapshot(user):
    clause, params = scoped_clause(user)
    with connect() as conn:
        orders = [dict(row) for row in conn.execute(f"SELECT * FROM review_orders{clause} ORDER BY completed_at DESC", params).fetchall()]
        feedback_sql = """SELECT customer_feedback.*, review_invitations.token, review_orders.platform, review_orders.shop_name, review_orders.platform_order_id, review_orders.buyer_mask, review_orders.product_name FROM customer_feedback JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id JOIN review_orders ON review_orders.id=review_invitations.order_id"""
        feedback = [dict(row) for row in conn.execute(feedback_sql + clause + " ORDER BY customer_feedback.id DESC", params).fetchall()]
        task_sql = """SELECT growth_tasks.*, customer_feedback.score, customer_feedback.risk_level, review_orders.platform, review_orders.shop_name, review_orders.platform_order_id, review_orders.buyer_mask, review_orders.product_name, review_orders.review_url FROM growth_tasks JOIN customer_feedback ON customer_feedback.id=growth_tasks.feedback_id JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id JOIN review_orders ON review_orders.id=review_invitations.order_id"""
        tasks = [dict(row) for row in conn.execute(task_sql + clause + " ORDER BY growth_tasks.id DESC", params).fetchall()]
        reward_sql = """SELECT reward_records.*, review_orders.platform, review_orders.buyer_mask, review_orders.product_name FROM reward_records JOIN customer_feedback ON customer_feedback.id=reward_records.feedback_id JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id JOIN review_orders ON review_orders.id=review_invitations.order_id"""
        rewards = [dict(row) for row in conn.execute(reward_sql + clause + " ORDER BY reward_records.id DESC", params).fetchall()]
        media_sql = """SELECT feedback_media.*, customer_feedback.content, review_orders.platform, review_orders.shop_name, review_orders.buyer_mask, review_orders.product_name FROM feedback_media JOIN customer_feedback ON customer_feedback.id=feedback_media.feedback_id JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id JOIN review_orders ON review_orders.id=review_invitations.order_id"""
        media = [dict(row) for row in conn.execute(media_sql + clause + " ORDER BY feedback_media.id DESC", params).fetchall()]
        campaigns = [dict(row) for row in conn.execute("SELECT * FROM outreach_campaigns ORDER BY id DESC").fetchall()]
        outbox_sql = """SELECT outreach_outbox.*, review_invitations.token, review_orders.platform, review_orders.shop_name, review_orders.product_name, review_orders.platform_order_id FROM outreach_outbox JOIN review_invitations ON review_invitations.id=outreach_outbox.invitation_id JOIN review_orders ON review_orders.id=review_invitations.order_id"""
        outbox = [dict(row) for row in conn.execute(outbox_sql + clause + " ORDER BY outreach_outbox.id DESC LIMIT 100", params).fetchall()]
        settings = [dict(row) for row in conn.execute("SELECT * FROM review_link_settings ORDER BY platform").fetchall()]
    setting_map = {item["platform"]: item for item in settings}
    for task in tasks:
        if not task.get("review_url"):
            setting = setting_map.get(task["platform"])
            template = setting["url_template"] if setting and setting["enabled"] else ""
            if template:
                task["review_url"] = template.replace("{order_id}", task["platform_order_id"]).replace("{platform}", task["platform"])
    current = now_text()
    metrics = {
        "completed_orders": len(orders), "eligible_orders": sum(o["order_status"] == "已完成" and o["refund_status"] == "无退款" for o in orders),
        "invited": sum(o["invite_status"] != "待触达" for o in orders), "feedback": len(feedback),
        "risk": sum(f["risk_level"] == "高风险" for f in feedback), "ugc": len({m["feedback_id"] for m in media if m["status"] == "已授权"}),
        "platform_review": sum(t["task_type"] == "回平台评价" and t["status"] == "已完成" for t in tasks),
        "overdue": sum(bool(t.get("due_at") and t["due_at"] < current and t["status"] != "已完成") for t in tasks),
    }
    return {"metrics": metrics, "orders": orders, "feedback": feedback, "tasks": tasks, "rewards": rewards, "media": media, "campaigns": campaigns, "outbox": outbox, "review_settings": settings, "insights": issue_insights(feedback)}


def issue_insights(feedback):
    taxonomy = {"气味/刺激": ["味道", "气味", "刺激", "过敏"], "尺码": ["尺码", "偏大", "偏小"], "物流": ["物流", "快递", "包装", "破损"], "质量": ["质量", "漏", "坏", "假货"], "说明/安装": ["安装", "说明", "不会用"]}
    counts = Counter()
    samples = {}
    for item in feedback:
        for label, words in taxonomy.items():
            if any(word in item["content"] for word in words):
                counts[label] += 1
                samples.setdefault(label, item["content"])
    return [{"issue": label, "count": count, "sample": samples[label], "priority": "P1" if count >= 3 else "P2"} for label, count in counts.most_common()]


def import_orders(user, payload):
    text = str(payload.get("csv") or "").strip()
    if not text:
        return 422, {"ok": False, "message": "请粘贴 CSV 内容"}
    reader = csv.DictReader(io.StringIO(text))
    required = {"platform", "shop_name", "platform_order_id", "buyer_mask", "product_name", "completed_at"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        return 422, {"ok": False, "message": f"缺少字段：{', '.join(sorted(required - set(reader.fieldnames or [])))}"}
    allowed = allowed_platforms(user)
    success, skipped, errors = 0, 0, []
    with connect() as conn:
        for line_no, row in enumerate(reader, 2):
            try:
                platform = row["platform"].strip()
                if platform not in {"淘宝", "拼多多", "京东", "抖店"}:
                    raise ValueError("平台不支持")
                if allowed and platform not in allowed:
                    raise ValueError("无该平台数据权限")
                order_no = row["platform_order_id"].strip()
                shop_name = row["shop_name"].strip()
                shops = allowed_shops(user)
                if shops and shop_name not in shops:
                    raise ValueError("无该店铺数据权限")
                datetime.strptime(row["completed_at"].strip(), "%Y-%m-%d %H:%M:%S")
                if conn.execute("SELECT id FROM review_orders WHERE platform=? AND shop_name=? AND platform_order_id=?", (platform, shop_name, order_no)).fetchone():
                    skipped += 1
                    continue
                status = (row.get("order_status") or "已完成").strip()
                refund = (row.get("refund_status") or "无退款").strip()
                conn.execute("INSERT INTO review_orders(platform, shop_name, platform_order_id, buyer_mask, product_name, completed_at, invite_status, order_status, refund_status, review_url, created_at) VALUES (?, ?, ?, ?, ?, ?, '待触达', ?, ?, ?, ?)", (platform, shop_name, order_no, row["buyer_mask"].strip(), row["product_name"].strip(), row["completed_at"].strip(), status, refund, (row.get("review_url") or "").strip(), now_text()))
                success += 1
            except Exception as error:
                errors.append({"line": line_no, "message": str(error)})
        audit(conn, user, "import_orders", "review_orders", f"成功{success}，跳过{skipped}，失败{len(errors)}")
    return 200, {"ok": True, "success": success, "skipped": skipped, "errors": errors}


def create_campaign(user, payload):
    name = str(payload.get("name") or "").strip()
    if not name:
        return 422, {"ok": False, "message": "活动名称不能为空"}
    stamp = now_text()
    with connect() as conn:
        conn.execute("INSERT INTO outreach_campaigns(name, channel, status, delay_days, expiry_days, low_score_threshold, media_reward_name, coupon_enabled, created_by, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (name, payload.get("channel") or "待接入合规渠道", payload.get("status") or "启用", int(payload.get("delay_days") or 0), int(payload.get("expiry_days") or 30), int(payload.get("low_score_threshold") or 2), payload.get("media_reward_name") or "待对接复购权益", 1 if payload.get("coupon_enabled", False) else 0, user["display_name"], stamp, stamp))
        campaign_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        audit(conn, user, "create_campaign", str(campaign_id), name)
    return 201, {"ok": True, "campaign_id": campaign_id, "message": "触达活动已创建"}


def create_invitation(user, payload):
    order_id = int(payload.get("order_id") or 0)
    campaign_id = int(payload.get("campaign_id") or 0)
    with connect() as conn:
        order = conn.execute("SELECT * FROM review_orders WHERE id=?", (order_id,)).fetchone()
        campaign = conn.execute("SELECT * FROM outreach_campaigns WHERE id=? AND status='启用'", (campaign_id,)).fetchone() if campaign_id else conn.execute("SELECT * FROM outreach_campaigns WHERE status='启用' ORDER BY id DESC LIMIT 1").fetchone()
        if not order or not campaign:
            return 404, {"ok": False, "message": "订单或活动不存在"}
        allowed = allowed_platforms(user)
        if allowed and order["platform"] not in allowed:
            return 403, {"ok": False, "message": "无该平台数据权限"}
        shops = allowed_shops(user)
        if shops and order["shop_name"] not in shops:
            return 403, {"ok": False, "message": "无该店铺数据权限"}
        if order["order_status"] != "已完成" or order["refund_status"] != "无退款":
            return 409, {"ok": False, "message": "只有已完成且无退款订单可以触达"}
        existing = conn.execute("SELECT token FROM review_invitations WHERE order_id=?", (order_id,)).fetchone()
        if existing:
            return 200, {"ok": True, "token": existing["token"], "url": f"/feedback.html?token={existing['token']}", "message": "该订单已有反馈链接"}
        token = sign_token(secrets.token_urlsafe(18))
        created = now_text()
        expires = (now() + timedelta(days=campaign["expiry_days"])).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO review_invitations(order_id, channel, token, status, sent_at, created_at, expires_at, provider_status) VALUES (?, ?, ?, '已生成', ?, ?, ?, '待发送')", (order_id, campaign["channel"], token, created, created, expires))
        invitation_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        try:
            completed = datetime.strptime(order["completed_at"], "%Y-%m-%d %H:%M:%S")
        except ValueError:
            completed = now()
        scheduled = max(now(), completed + timedelta(days=campaign["delay_days"])).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO outreach_outbox(invitation_id, channel, provider, recipient_mask, status, created_at, scheduled_at) VALUES (?, ?, '待配置', ?, '待发送', ?, ?)", (invitation_id, campaign["channel"], order["buyer_mask"], created, scheduled))
        conn.execute("UPDATE review_orders SET invite_status='已生成', campaign_id=? WHERE id=?", (campaign["id"], order_id))
        audit(conn, user, "create_invitation", order["platform_order_id"], campaign["name"])
    return 201, {"ok": True, "token": token, "url": f"/feedback.html?token={token}", "message": "反馈链接已生成并进入触达发件箱"}


def invitation_detail(token, mark_open=False):
    if not valid_signature(token):
        return None, "反馈链接签名无效"
    with connect() as conn:
        row = conn.execute("SELECT review_invitations.*, review_orders.platform, review_orders.shop_name, review_orders.platform_order_id, review_orders.buyer_mask, review_orders.product_name, review_orders.review_url, review_orders.campaign_id FROM review_invitations JOIN review_orders ON review_orders.id=review_invitations.order_id WHERE review_invitations.token=?", (token,)).fetchone()
        if not row:
            return None, "反馈链接不存在"
        if row["expires_at"] and row["expires_at"] < now_text():
            return None, "反馈链接已过期"
        if mark_open and not row["opened_at"]:
            conn.execute("UPDATE review_invitations SET opened_at=?, status=CASE WHEN status='已生成' THEN '已打开' ELSE status END WHERE id=?", (now_text(), row["id"]))
    return dict(row), ""


def save_media(feedback_id, media, scope):
    saved = []
    for item in (media or [])[:3]:
        mime = str(item.get("type") or "")
        if mime not in ALLOWED_IMAGE_TYPES:
            raise ValueError("仅支持 JPG、PNG、WebP 图片")
        raw = str(item.get("data") or "")
        if "," in raw:
            raw = raw.split(",", 1)[1]
        data = base64.b64decode(raw, validate=True)
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("单张图片不能超过 5MB")
        file_name = f"{secrets.token_hex(16)}{ALLOWED_IMAGE_TYPES[mime]}"
        (UPLOAD_DIR / file_name).write_bytes(data)
        saved.append((feedback_id, str(item.get("name") or file_name)[:120], file_name, mime, len(data), scope, now_text()))
    return saved


def submit_feedback(payload):
    token = str(payload.get("token") or "")
    invitation, error = invitation_detail(token)
    if not invitation:
        return 404, {"ok": False, "message": error}
    score = int(payload.get("score") or 0)
    content = str(payload.get("content") or "").strip()
    if score not in range(1, 6) or len(content) < 3:
        return 422, {"ok": False, "message": "请填写 1～5 星评分和至少 3 个字的反馈"}
    authorized = bool(payload.get("media_authorized"))
    scope = str(payload.get("authorization_scope") or "自有官网与私域展示") if authorized else "未授权"
    media = payload.get("media") or []
    with connect() as conn:
        if conn.execute("SELECT id FROM customer_feedback WHERE invitation_id=?", (invitation["id"],)).fetchone():
            return 409, {"ok": False, "message": "该订单已经提交过反馈"}
        saved_media = save_media(-1, media, scope) if media and authorized else []
        campaign = conn.execute("SELECT * FROM outreach_campaigns WHERE id=?", (invitation["campaign_id"],)).fetchone()
        threshold = campaign["low_score_threshold"] if campaign else 2
        risk_words = ["差评", "投诉", "退款", "退货", "举报", "12315", "假货", "过敏", "破损"]
        risk = "高风险" if score <= threshold or any(word in content for word in risk_words) else "中风险" if score == 3 else "低风险"
        route = "售后处置" if risk == "高风险" else "人工回访" if risk == "中风险" else "评价增长"
        status = "待处理" if risk != "低风险" else "待引导"
        stamp = now_text()
        conn.execute("INSERT INTO customer_feedback(invitation_id, score, content, media_count, media_authorized, risk_level, route, status, authorization_scope, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (invitation["id"], score, content, len(saved_media), 1 if saved_media else 0, risk, route, status, scope, stamp))
        feedback_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        if saved_media:
            conn.executemany("INSERT INTO feedback_media(feedback_id, original_name, file_name, mime_type, file_size, authorization_scope, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", [(feedback_id, *entry[1:]) for entry in saved_media])
        if risk == "高风险":
            task_type, owner, priority, hours = "差评预警", "售后主管", "P1", 2
        elif risk == "中风险":
            task_type, owner, priority, hours = "满意度回访", "售后客服", "P2", 24
        else:
            task_type, owner, priority, hours = "回平台评价", "口碑运营", "P3", 72
        due = (now() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute("INSERT INTO growth_tasks(feedback_id, task_type, status, owner, due_at, priority, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (feedback_id, task_type, status, owner, due, priority, stamp, stamp))
        task_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        conn.execute("INSERT INTO task_logs(task_id, actor, action, note, created_at) VALUES (?, 'system', '自动分流', ?, ?)", (task_id, f"{risk} → {route}", stamp))
        if saved_media and campaign and campaign["coupon_enabled"]:
            conn.execute("INSERT INTO reward_records(feedback_id, reward_type, reward_name, status, coupon_code, created_at) VALUES (?, '买家秀激励', ?, '待对接', NULL, ?)", (feedback_id, campaign["media_reward_name"] or "待对接复购权益", stamp))
        conn.execute("UPDATE review_invitations SET status='已提交', submitted_at=? WHERE id=?", (stamp, invitation["id"]))
        conn.execute("UPDATE review_orders SET invite_status='已反馈' WHERE id=?", (invitation["order_id"],))
        audit(conn, None, "submit_feedback", str(feedback_id), f"score={score}; route={route}")
    review_url = invitation.get("review_url") or ""
    if not review_url:
        with connect() as conn:
            setting = conn.execute("SELECT * FROM review_link_settings WHERE platform=? AND enabled=1", (invitation["platform"],)).fetchone()
        if setting and setting["url_template"]:
            review_url = setting["url_template"].replace("{order_id}", invitation["platform_order_id"]).replace("{platform}", invitation["platform"])
    message = "我们已创建优先售后任务，不会要求您公开好评。" if risk == "高风险" else "反馈已收到，客服将进一步回访。" if risk == "中风险" else "感谢真实反馈，您可以自愿返回原平台评价。"
    return 201, {"ok": True, "feedback_id": feedback_id, "route": route, "risk_level": risk, "review_url": review_url, "message": message}


def update_task(user, task_id, payload):
    status = str(payload.get("status") or "").strip()
    note = str(payload.get("note") or "").strip()
    owner = str(payload.get("owner") or "").strip()
    if status not in {"待处理", "处理中", "待引导", "待主管确认", "已完成"}:
        return 422, {"ok": False, "message": "任务状态不正确"}
    if status == "已完成" and len(note) < 2:
        return 422, {"ok": False, "message": "完成任务时必须填写处理结果"}
    with connect() as conn:
        task = conn.execute("SELECT growth_tasks.*, review_orders.platform, review_orders.shop_name FROM growth_tasks JOIN customer_feedback ON customer_feedback.id=growth_tasks.feedback_id JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id JOIN review_orders ON review_orders.id=review_invitations.order_id WHERE growth_tasks.id=?", (task_id,)).fetchone()
        if not task:
            return 404, {"ok": False, "message": "任务不存在"}
        allowed = allowed_platforms(user)
        if allowed and task["platform"] not in allowed:
            return 403, {"ok": False, "message": "无该平台数据权限"}
        shops = allowed_shops(user)
        if shops and task["shop_name"] not in shops:
            return 403, {"ok": False, "message": "无该店铺数据权限"}
        conn.execute("UPDATE growth_tasks SET status=?, owner=COALESCE(NULLIF(?,''),owner), resolution_note=?, updated_at=? WHERE id=?", (status, owner, note, now_text(), task_id))
        conn.execute("UPDATE customer_feedback SET status=? WHERE id=?", (status, task["feedback_id"]))
        conn.execute("INSERT INTO task_logs(task_id, actor, action, note, created_at) VALUES (?, ?, ?, ?, ?)", (task_id, user["display_name"], status, note or "状态推进", now_text()))
        audit(conn, user, "update_task", str(task_id), f"status={status}; {note}")
    return 200, {"ok": True, "message": "任务已更新"}


def issue_reward(user, reward_id):
    with connect() as conn:
        reward = conn.execute(
            """SELECT reward_records.*, review_orders.platform, review_orders.shop_name
               FROM reward_records
               JOIN customer_feedback ON customer_feedback.id=reward_records.feedback_id
               JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id
               JOIN review_orders ON review_orders.id=review_invitations.order_id
               WHERE reward_records.id=?""",
            (reward_id,),
        ).fetchone()
        if not reward:
            return 404, {"ok": False, "message": "奖励不存在"}
        platforms, shops = allowed_platforms(user), allowed_shops(user)
        if (platforms and reward["platform"] not in platforms) or (shops and reward["shop_name"] not in shops):
            return 403, {"ok": False, "message": "无权操作该店铺权益"}
        if not reward["coupon_code"] or str(reward["coupon_code"]).startswith("UGC"):
            return 409, {"ok": False, "message": "尚未接入真实优惠券系统，不能标记发放"}
        conn.execute("UPDATE reward_records SET status='已发放', issued_at=? WHERE id=?", (now_text(), reward_id))
        audit(conn, user, "issue_reward", str(reward_id), reward["reward_name"])
    return 200, {"ok": True, "message": "优惠券已标记发放"}


def revoke_media(user, feedback_id):
    with connect() as conn:
        feedback = conn.execute(
            """SELECT review_orders.platform, review_orders.shop_name
               FROM customer_feedback
               JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id
               JOIN review_orders ON review_orders.id=review_invitations.order_id
               WHERE customer_feedback.id=?""",
            (feedback_id,),
        ).fetchone()
        if not feedback:
            return 404, {"ok": False, "message": "反馈不存在"}
        platforms, shops = allowed_platforms(user), allowed_shops(user)
        if (platforms and feedback["platform"] not in platforms) or (shops and feedback["shop_name"] not in shops):
            return 403, {"ok": False, "message": "无权撤回该店铺素材"}
        conn.execute("UPDATE feedback_media SET status='已撤回' WHERE feedback_id=?", (feedback_id,))
        conn.execute("UPDATE customer_feedback SET media_authorized=0, authorization_revoked_at=? WHERE id=?", (now_text(), feedback_id))
        audit(conn, user, "revoke_media", str(feedback_id), "撤回买家秀展示授权")
    return 200, {"ok": True, "message": "素材授权已撤回"}


def save_review_settings(user, payload):
    settings = payload.get("settings") or []
    with connect() as conn:
        for item in settings:
            platform = item.get("platform")
            if platform in {"淘宝", "拼多多", "京东", "抖店"}:
                conn.execute("UPDATE review_link_settings SET url_template=?, enabled=?, updated_at=? WHERE platform=?", (str(item.get("url_template") or ""), 1 if item.get("enabled", True) else 0, now_text(), platform))
        audit(conn, user, "save_review_settings", "review_link_settings", f"更新{len(settings)}个平台")
    return 200, {"ok": True, "message": "平台评价链接设置已保存"}


def audit_logs(user):
    if not user_is_admin(user):
        return []
    with connect() as conn:
        return [dict(row) for row in conn.execute("SELECT * FROM operation_logs ORDER BY id DESC LIMIT 200").fetchall()]


def export_csv(user):
    data = snapshot(user)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["平台", "店铺", "订单号", "买家", "商品", "评分", "风险", "分流", "反馈内容", "状态", "提交时间"])
    for item in data["feedback"]:
        writer.writerow([item["platform"], item["shop_name"], item["platform_order_id"], item["buyer_mask"], item["product_name"], item["score"], item["risk_level"], item["route"], item["content"], item["status"], item["created_at"]])
    return output.getvalue()


PUBLIC_GET = {"/api/auth/me", "/api/public/invitation"}
PUBLIC_POST = {"/api/auth/login", "/api/auth/logout", "/api/public/feedback"}


def dispatch(handler):
    parsed = urlparse(handler.path)
    path = parsed.path
    if not path.startswith("/api/auth/") and not path.startswith("/api/public/") and not path.startswith("/api/pilot/"):
        return False
    user = current_user(handler)
    if handler.command == "GET":
        if path == "/api/auth/me":
            json_response(handler, 200 if user else 401, {"ok": bool(user), "user": user, "message": "" if user else "未登录"})
            return True
        if path == "/api/public/invitation":
            token = (parse_qs(parsed.query).get("token") or [""])[0]
            invitation, error = invitation_detail(token, mark_open=True)
            json_response(handler, 200 if invitation else 404, {"ok": bool(invitation), "invitation": invitation, "message": error})
            return True
        if not user:
            json_response(handler, 401, {"ok": False, "message": "请先登录"})
            return True
        if user.get("must_change_password"):
            json_response(handler, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"})
            return True
        if path == "/api/pilot/snapshot":
            json_response(handler, 200, {"ok": True, **snapshot(user)})
        elif path == "/api/pilot/audit":
            if not user_is_admin(user): json_response(handler, 403, {"ok": False, "message": "仅管理员可查看审计日志"})
            else: json_response(handler, 200, {"ok": True, "logs": audit_logs(user)})
        elif path == "/api/pilot/export.csv":
            text_response(handler, 200, "text/csv; charset=utf-8", export_csv(user), "feedback-export.csv")
        else:
            json_response(handler, 404, {"ok": False, "message": "接口不存在"})
        return True
    if handler.command == "POST":
        try:
            payload = read_json(handler)
            if path == "/api/auth/login":
                login(handler, payload); return True
            if path == "/api/auth/logout":
                token = cookie_token(handler)
                with connect() as conn: conn.execute("DELETE FROM user_sessions WHERE token=?", (token,))
                secure = "; Secure" if os.environ.get("PUBLIC_BASE_URL", "").lower().startswith("https://") else ""
                json_response(handler, 200, {"ok": True}, {"Set-Cookie": f"pilot_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0{secure}"}); return True
            if path == "/api/auth/change-password":
                if not user:
                    json_response(handler, 401, {"ok": False, "message": "请先登录"}); return True
                code, result = change_password(user, payload)
                json_response(handler, code, result); return True
            if path == "/api/public/feedback":
                code, result = submit_feedback(payload); json_response(handler, code, result); return True
            if not user:
                json_response(handler, 401, {"ok": False, "message": "请先登录"}); return True
            if user.get("must_change_password"):
                json_response(handler, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"}); return True
            role = user["role"]
            if role == "viewer":
                code, result = 403, {"ok": False, "message": "当前账号为只读权限"}
            elif path == "/api/pilot/orders/import" and role in {"admin", "supervisor", "ops"}: code, result = import_orders(user, payload)
            elif path == "/api/pilot/campaigns" and role in {"admin", "supervisor", "ops"}: code, result = create_campaign(user, payload)
            elif path == "/api/pilot/invitations" and role in {"admin", "supervisor", "ops"}: code, result = create_invitation(user, payload)
            elif path.startswith("/api/pilot/tasks/") and role in {"admin", "supervisor", "ops", "service"}: code, result = update_task(user, int(path.rsplit("/", 1)[1]), payload)
            elif path.startswith("/api/pilot/rewards/") and role in {"admin", "supervisor", "ops"}: code, result = issue_reward(user, int(path.rsplit("/", 1)[1]))
            elif path.startswith("/api/pilot/media/") and path.endswith("/revoke") and role in {"admin", "supervisor", "ops"}: code, result = revoke_media(user, int(path.split("/")[-2]))
            elif path == "/api/pilot/review-settings" and role == "admin": code, result = save_review_settings(user, payload)
            elif path.startswith("/api/pilot/"): code, result = 403, {"ok": False, "message": "当前岗位无权执行此操作"}
            else: code, result = 404, {"ok": False, "message": "接口不存在"}
            json_response(handler, code, result)
        except Exception as error:
            json_response(handler, 500, {"ok": False, "message": str(error)})
        return True
    return False
