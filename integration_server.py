import base64
import csv
import hashlib
import hmac
import html
import io
import json
import mimetypes
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, unquote, urlencode, urlparse
from urllib.request import Request, urlopen

from cryptography.fernet import Fernet, InvalidToken

ROOT = Path(__file__).resolve().parent


def load_local_env(path):
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key.replace("_", "").isalnum() or key[0].isdigit():
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
            value = value[1:-1]
        os.environ.setdefault(key, value)


def save_local_env_values(path, updates):
    """Persist allowlisted non-token configuration without ever returning secrets."""
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    written = set()
    for index, raw_line in enumerate(lines):
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key = stripped.split("=", 1)[0].strip()
        if key in updates and updates[key] != "":
            lines[index] = f"{key}={updates[key]}"
            written.add(key)
    for key, value in updates.items():
        if value and key not in written:
            lines.append(f"{key}={value}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)
    for key, value in updates.items():
        if value:
            os.environ[key] = value


def ensure_token_encryption_secret(path):
    current = os.environ.get("FEEDBACK_TOKEN_SECRET", "")
    weak = len(current) < 32 or any(marker in current for marker in ["请替换", "change-this", "local-pilot"])
    if not weak:
        return
    database_path = Path(os.environ.get("DATABASE_PATH", ROOT / "reputation_mvp.db"))
    if database_path.exists():
        with sqlite3.connect(database_path) as conn:
            table = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='platform_auth'").fetchone()
            columns = {row[1] for row in conn.execute("PRAGMA table_info(platform_auth)")} if table else set()
            if "access_token_ciphertext" in columns and conn.execute("SELECT 1 FROM platform_auth WHERE access_token_ciphertext IS NOT NULL AND access_token_ciphertext<>'' LIMIT 1").fetchone():
                raise RuntimeError("FEEDBACK_TOKEN_SECRET过弱且数据库已有加密Token，请由技术经理先完成密钥迁移")
    generated = secrets.token_urlsafe(48)
    lines = path.read_text(encoding="utf-8-sig").splitlines() if path.exists() else []
    replaced = False
    for index, line in enumerate(lines):
        if line.strip().startswith("FEEDBACK_TOKEN_SECRET="):
            lines[index] = f"FEEDBACK_TOKEN_SECRET={generated}"
            replaced = True
            break
    if not replaced:
        lines.append(f"FEEDBACK_TOKEN_SECRET={generated}")
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.replace(path)
    os.environ["FEEDBACK_TOKEN_SECRET"] = generated


load_local_env(ROOT / ".env")
ensure_token_encryption_secret(ROOT / ".env")

import pilot_api
import voc_api


DB_PATH = Path(os.environ.get("DATABASE_PATH", ROOT / "reputation_mvp.db"))
DEEPSEEK_ENDPOINT = os.environ.get("DEEPSEEK_ENDPOINT", "https://api.deepseek.com/chat/completions")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
RUNTIME_AI_CONFIG = {
    "api_key": "",
    "model": "",
    "endpoint": "",
    "temperature": None,
    "max_tokens": None,
}

SAMPLE_MESSAGES = [
    {
        "platform": "拼多多",
        "store": "PDD-日化旗舰店01",
        "buyer": "A***7",
        "product": "清透防晒乳 SPF50",
        "message": "味道太冲了，我想退货，不处理我就差评。",
    },
    {
        "platform": "淘宝",
        "store": "淘宝-家居百货店12",
        "buyer": "林女士",
        "product": "可折叠收纳置物架",
        "message": "物流两天没更新，麻烦帮我看下什么时候能到。",
    },
    {
        "platform": "抖店",
        "store": "抖店-户外直播店03",
        "buyer": "直播间新客",
        "product": "速干防晒冲锋衣",
        "message": "我身高168体重58，应该买什么尺码？",
    },
    {
        "platform": "京东",
        "store": "京东-小家电自营02",
        "buyer": "JD_4271",
        "product": "智能恒温电热水壶",
        "message": "发票可以开公司抬头吗？多久能开好？",
    },
]

KNOWLEDGE_BASE = [
    {"title": "退货退款规则", "content": "七天无理由范围内可引导用户按平台流程申请退货退款；涉及过敏、破损、错发需优先转人工核实。"},
    {"title": "物流异常规则", "content": "物流超过48小时未更新，先查询物流节点并安抚用户；不可承诺具体到达时间，只能说明会持续跟进。"},
    {"title": "评价合规边界", "content": "不得承诺好评返现、不得要求删除差评、不得代写评价、不得引导用户离开平台私下交易。"},
    {"title": "发票规则", "content": "支持企业抬头发票，按平台订单规则提交开票信息，通常1到3个工作日完成。"},
]

RISK_WORDS = ["差评", "投诉", "退款", "退货", "赔偿", "举报", "平台介入", "12315", "假货", "过敏", "破损"]
FORBIDDEN_REPLY_WORDS = ["好评返现", "删差评", "加微信", "私下转账", "保证退款", "保证当天到"]


PLATFORMS = {
    "taobao": {
        "name": "淘宝",
        "env": ["TAOBAO_APP_KEY", "TAOBAO_APP_SECRET", "TAOBAO_SESSION"],
        "docs": [
            "https://developer.alibaba.com/docs/api.htm?apiId=45011",
            "https://developer.alibaba.com/docs/api.htm?apiId=54",
        ],
        "default_endpoint": "https://eco.taobao.com/router/rest",
    },
    "pdd": {
        "name": "拼多多",
        "env": ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET", "PDD_ACCESS_TOKEN"],
        "docs": [
            "https://open.pinduoduo.com/application/document/api?id=pdd.order.number.list.increment.get",
            "https://open.pinduoduo.com/application/document/api?id=pdd.order.information.get",
        ],
        "default_endpoint": "https://gw-api.pinduoduo.com/api/router",
    },
    "douyin": {
        "name": "抖店",
        "env": ["DOUDIAN_APP_KEY", "DOUDIAN_APP_SECRET", "DOUDIAN_ACCESS_TOKEN"],
        "docs": [
            "https://op.jinritemai.com/docs/api-docs/15/1342",
            "https://op.jinritemai.com/docs/api-docs/15/1343",
        ],
        "default_endpoint": "https://openapi-fxg.jinritemai.com",
    },
    "jd": {
        "name": "京东",
        "env": ["JD_APP_KEY", "JD_APP_SECRET", "JD_ACCESS_TOKEN"],
        "docs": [
            "https://jos.jd.com/apilist?apiGroupId=600&apiGroupName=%E8%AE%A2%E5%8D%95%E7%AE%A1%E7%90%86%E5%9F%BA%E7%A1%80%E5%8C%85",
        ],
        "default_endpoint": "https://api.jd.com/routerjson",
    },
}

PLATFORM_AUTH = {
    "taobao": {
        "app_key_env": "TAOBAO_APP_KEY",
        "secret_env": "TAOBAO_APP_SECRET",
        "token_env": "TAOBAO_SESSION",
        "auth_base": os.environ.get("TAOBAO_AUTH_URL", "https://oauth.taobao.com/authorize"),
        "token_url": os.environ.get("TAOBAO_TOKEN_URL", "https://oauth.taobao.com/token"),
        "token_format": os.environ.get("TAOBAO_TOKEN_FORMAT", "form"),
        "client_param": "client_id",
        "secret_param": "client_secret",
        "scopes": "订单/退款/评价/客服消息",
    },
    "pdd": {
        "app_key_env": "PDD_CLIENT_ID",
        "secret_env": "PDD_CLIENT_SECRET",
        "token_env": "PDD_ACCESS_TOKEN",
        "auth_base": os.environ.get("PDD_AUTH_URL", "https://mms.pinduoduo.com/open.html"),
        "token_url": os.environ.get("PDD_TOKEN_URL", "https://open-api.pinduoduo.com/oauth/token"),
        "token_format": os.environ.get("PDD_TOKEN_FORMAT", "json"),
        "client_param": "client_id",
        "secret_param": "client_secret",
        "scopes": "订单/售后/评价/客服消息",
    },
    "douyin": {
        "app_key_env": "DOUDIAN_APP_KEY",
        "secret_env": "DOUDIAN_APP_SECRET",
        "token_env": "DOUDIAN_ACCESS_TOKEN",
        "auth_base": os.environ.get("DOUDIAN_AUTH_URL", "https://op.jinritemai.com/oauth2/authorize"),
        "token_url": os.environ.get("DOUDIAN_TOKEN_URL", "https://open-api.jinritemai.com/oauth2/access_token"),
        "token_format": os.environ.get("DOUDIAN_TOKEN_FORMAT", "json"),
        "client_param": "app_id",
        "secret_param": "app_secret",
        "scopes": "订单/售后/评价/飞鸽消息",
    },
    "jd": {
        "app_key_env": "JD_APP_KEY",
        "secret_env": "JD_APP_SECRET",
        "token_env": "JD_ACCESS_TOKEN",
        "auth_base": os.environ.get("JD_AUTH_URL", "https://open-oauth.jd.com/oauth2/to_login"),
        "token_url": os.environ.get("JD_TOKEN_URL", "https://open-oauth.jd.com/oauth2/access_token"),
        "token_format": os.environ.get("JD_TOKEN_FORMAT", "form"),
        "client_param": "app_key",
        "secret_param": "app_secret",
        "scopes": "订单/售后/评价/咚咚消息",
    },
}

PLATFORM_NAME_TO_KEY = {value["name"]: key for key, value in PLATFORMS.items()}
PUBLIC_STATIC_PATHS = {
    "/", "/index.html", "/app.js", "/styles.css", "/voc.css", "/admin.css",
    "/feedback.html", "/application.html", "/privacy.html", "/terms.html",
    "/public.css", "/oauth-connecting.html",
}
APP_PATH_PREFIX = "/pingliantong"
OPERATING_ROLES = {"admin", "supervisor", "ops", "service"}
SYNC_ROLES = {"admin", "supervisor", "ops"}


def redirect_public_entry(handler, raw_path):
    """Keep one public UI entry while leaving API routes at the root."""
    if raw_path not in PUBLIC_STATIC_PATHS:
        return False
    target_path = "/" if raw_path in {"/", "/index.html"} else raw_path
    handler.send_response(308)
    handler.send_header("Location", APP_PATH_PREFIX + target_path)
    handler.send_header("Content-Length", "0")
    handler.end_headers()
    return True


def strip_app_path_prefix(raw_path):
    parsed = urlparse(raw_path)
    if not parsed.path.startswith(APP_PATH_PREFIX + "/"):
        return raw_path
    stripped = parsed.path[len(APP_PATH_PREFIX):] or "/"
    return stripped + (f"?{parsed.query}" if parsed.query else "")


def load_dotenv():
    env_path = ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


@contextmanager
def db_connect():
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


def init_db():
    with db_connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS teams (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              name TEXT NOT NULL UNIQUE,
              supervisor TEXT NOT NULL,
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              username TEXT NOT NULL UNIQUE,
              display_name TEXT NOT NULL,
              role TEXT NOT NULL,
              team_id INTEGER,
              created_at TEXT NOT NULL,
              FOREIGN KEY(team_id) REFERENCES teams(id)
            );

            CREATE TABLE IF NOT EXISTS shops (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              shop_name TEXT NOT NULL UNIQUE,
              platform_key TEXT NOT NULL,
              platform_name TEXT NOT NULL,
              owner TEXT NOT NULL,
              supervisor TEXT NOT NULL,
              team TEXT NOT NULL,
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS platform_auth (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              shop_id INTEGER NOT NULL,
              platform_key TEXT NOT NULL,
              status TEXT NOT NULL,
              scopes TEXT NOT NULL,
              expires_at TEXT,
              access_token_preview TEXT,
              refresh_token_preview TEXT,
              issue TEXT NOT NULL,
              last_checked_at TEXT,
              updated_at TEXT NOT NULL,
              FOREIGN KEY(shop_id) REFERENCES shops(id)
            );

            CREATE TABLE IF NOT EXISTS sync_jobs (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              platform_key TEXT NOT NULL,
              shop_id INTEGER,
              job_type TEXT NOT NULL,
              status TEXT NOT NULL,
              total INTEGER NOT NULL DEFAULT 0,
              success INTEGER NOT NULL DEFAULT 0,
              failed INTEGER NOT NULL DEFAULT 0,
              message TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY(shop_id) REFERENCES shops(id)
            );

            CREATE TABLE IF NOT EXISTS platform_auth_attempts (
              state TEXT PRIMARY KEY,
              shop_id INTEGER NOT NULL,
              platform_key TEXT NOT NULL,
              redirect_uri TEXT NOT NULL,
              expires_at TEXT NOT NULL,
              used_at TEXT,
              created_by TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY(shop_id) REFERENCES shops(id)
            );

            CREATE TABLE IF NOT EXISTS account_auth_attempts (
              state TEXT PRIMARY KEY,
              platform_key TEXT NOT NULL,
              redirect_uri TEXT NOT NULL,
              requested_by_user_id INTEGER NOT NULL,
              requested_by TEXT NOT NULL,
              expires_at TEXT NOT NULL,
              used_at TEXT,
              status TEXT NOT NULL DEFAULT 'created',
              last_error TEXT,
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS operation_logs (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              actor TEXT NOT NULL,
              action TEXT NOT NULL,
              target TEXT NOT NULL,
              detail TEXT NOT NULL,
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS review_orders (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              platform TEXT NOT NULL,
              shop_name TEXT NOT NULL,
              platform_order_id TEXT NOT NULL UNIQUE,
              buyer_mask TEXT NOT NULL,
              product_name TEXT NOT NULL,
              completed_at TEXT NOT NULL,
              invite_status TEXT NOT NULL DEFAULT '待触达',
              created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS review_invitations (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              order_id INTEGER NOT NULL,
              channel TEXT NOT NULL,
              token TEXT NOT NULL UNIQUE,
              status TEXT NOT NULL,
              sent_at TEXT,
              submitted_at TEXT,
              created_at TEXT NOT NULL,
              FOREIGN KEY(order_id) REFERENCES review_orders(id)
            );

            CREATE TABLE IF NOT EXISTS customer_feedback (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              invitation_id INTEGER NOT NULL UNIQUE,
              score INTEGER NOT NULL,
              content TEXT NOT NULL,
              media_count INTEGER NOT NULL DEFAULT 0,
              media_authorized INTEGER NOT NULL DEFAULT 0,
              risk_level TEXT NOT NULL,
              route TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY(invitation_id) REFERENCES review_invitations(id)
            );

            CREATE TABLE IF NOT EXISTS growth_tasks (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              feedback_id INTEGER NOT NULL,
              task_type TEXT NOT NULL,
              status TEXT NOT NULL,
              owner TEXT NOT NULL,
              due_at TEXT,
              created_at TEXT NOT NULL,
              FOREIGN KEY(feedback_id) REFERENCES customer_feedback(id)
            );

            CREATE TABLE IF NOT EXISTS reward_records (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              feedback_id INTEGER NOT NULL,
              reward_type TEXT NOT NULL,
              reward_name TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY(feedback_id) REFERENCES customer_feedback(id)
            );
            """
        )
        add_column(conn, "platform_auth", "access_token_ciphertext TEXT")
        add_column(conn, "platform_auth", "refresh_token_ciphertext TEXT")
        add_column(conn, "platform_auth", "refresh_expires_at TEXT")
        add_column(conn, "platform_auth", "authorized_at TEXT")
        add_column(conn, "platform_auth", "last_refreshed_at TEXT")
        add_column(conn, "platform_auth", "refresh_failures INTEGER DEFAULT 0")
        add_column(conn, "platform_auth", "auth_source TEXT")
        add_column(conn, "platform_auth", "last_error TEXT")
        add_column(conn, "shops", "platform_account_id TEXT")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_shops_platform_account ON shops(platform_key, platform_account_id) WHERE platform_account_id IS NOT NULL AND platform_account_id<>''")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS ux_platform_auth_shop ON platform_auth(shop_id)")
        row = conn.execute("SELECT COUNT(*) AS total FROM shops").fetchone()
        seed_growth_data(conn)
        if row["total"]:
            return

        created_at = now_text()
        teams = [
            ("华东日化组", "王主管"),
            ("户外直播组", "李主管"),
            ("家居百货组", "陈主管"),
            ("家电自营组", "周主管"),
        ]
        conn.executemany("INSERT INTO teams(name, supervisor, created_at) VALUES (?, ?, ?)", [(name, owner, created_at) for name, owner in teams])
        seed_shops = [
            ("PDD-日化旗舰店01", "pdd", "拼多多", "运营-小王", "王主管", "华东日化组", "待授权", "订单/售后/客服消息", "需要店铺主账号或有授权权限的子账号完成官方授权"),
            ("抖店-户外直播店03", "douyin", "抖店", "运营-小李", "李主管", "户外直播组", "待配置", "订单/售后/评价/飞鸽消息", "当前账号无页面权限时，需先申请抖店开放平台应用和接口权限包"),
            ("淘宝-家居百货店12", "taobao", "淘宝", "运营-小陈", "陈主管", "家居百货组", "待授权", "订单/退款/评价/客服消息", "需服务市场或开放平台应用授权"),
            ("京东-小家电自营02", "jd", "京东", "运营-小周", "周主管", "家电自营组", "权限不足", "订单/售后", "缺客服消息或评价相关权限包"),
        ]
        for shop in seed_shops:
            conn.execute(
                """
                INSERT INTO shops(shop_name, platform_key, platform_name, owner, supervisor, team, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (*shop[:6], created_at),
            )
            shop_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            conn.execute(
                """
                INSERT INTO platform_auth(shop_id, platform_key, status, scopes, expires_at, issue, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (shop_id, shop[1], shop[6], shop[7], None, shop[8], created_at),
            )
        conn.execute(
            """
            INSERT INTO operation_logs(actor, action, target, detail, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            ("system", "init_db", "reputation_mvp.db", "初始化正式版店铺、授权、同步日志数据表", created_at),
        )


def seed_growth_data(conn):
    if conn.execute("SELECT COUNT(*) AS total FROM review_orders").fetchone()["total"]:
        return
    created_at = now_text()
    orders = [
        ("拼多多", "PDD-日化旗舰店01", "PDD20260708001", "A***7", "清透防晒乳 SPF50", "2026-07-08 14:20:00", "已反馈"),
        ("抖店", "抖店-户外直播店03", "DY20260709018", "直***客", "速干防晒冲锋衣", "2026-07-09 18:10:00", "已反馈"),
        ("淘宝", "淘宝-家居百货店12", "TB20260710032", "林***", "可折叠收纳置物架", "2026-07-10 09:45:00", "已触达"),
        ("京东", "京东-小家电自营02", "JD20260710009", "J***1", "智能恒温电热水壶", "2026-07-10 12:30:00", "待触达"),
    ]
    for platform, shop, order_no, buyer, product, completed_at, status in orders:
        conn.execute(
            "INSERT INTO review_orders(platform, shop_name, platform_order_id, buyer_mask, product_name, completed_at, invite_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (platform, shop, order_no, buyer, product, completed_at, status, created_at),
        )
    first_id = conn.execute("SELECT id FROM review_orders WHERE platform_order_id = ?", (orders[0][2],)).fetchone()["id"]
    second_id = conn.execute("SELECT id FROM review_orders WHERE platform_order_id = ?", (orders[1][2],)).fetchone()["id"]
    third_id = conn.execute("SELECT id FROM review_orders WHERE platform_order_id = ?", (orders[2][2],)).fetchone()["id"]
    conn.execute("INSERT INTO review_invitations(order_id, channel, token, status, sent_at, submitted_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (first_id, "短信", "demo-risk", "已提交", created_at, created_at, created_at))
    invitation_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.execute("INSERT INTO customer_feedback(invitation_id, score, content, media_count, media_authorized, risk_level, route, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (invitation_id, 2, "味道太冲了，而且有一点刺激，希望尽快处理。", 0, 0, "高风险", "售后处置", "待处理", created_at))
    feedback_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.execute("INSERT INTO growth_tasks(feedback_id, task_type, status, owner, due_at, created_at) VALUES (?, ?, ?, ?, ?, ?)", (feedback_id, "差评预警", "待处理", "售后主管", "2026-07-11 18:00:00", created_at))
    conn.execute("INSERT INTO review_invitations(order_id, channel, token, status, sent_at, submitted_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (second_id, "包裹卡", "demo-happy", "已提交", created_at, created_at, created_at))
    invitation_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.execute("INSERT INTO customer_feedback(invitation_id, score, content, media_count, media_authorized, risk_level, route, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (invitation_id, 5, "上身很轻，防晒效果不错，愿意分享照片。", 2, 1, "低风险", "评价增长", "待引导", created_at))
    feedback_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    conn.execute("INSERT INTO growth_tasks(feedback_id, task_type, status, owner, created_at) VALUES (?, ?, ?, ?, ?)", (feedback_id, "回平台评价", "待引导", "口碑运营", created_at))
    conn.execute("INSERT INTO reward_records(feedback_id, reward_type, reward_name, status, created_at) VALUES (?, ?, ?, ?, ?)", (feedback_id, "买家秀激励", "待对接复购权益", "待对接", created_at))
    conn.execute("INSERT INTO review_invitations(order_id, channel, token, status, sent_at, created_at) VALUES (?, ?, ?, ?, ?, ?)", (third_id, "短信", "demo-pending", "已发送", created_at, created_at))


def token_preview(token):
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return f"{token[:4]}...{token[-4:]}"


def token_cipher():
    secret = os.environ.get("FEEDBACK_TOKEN_SECRET", "local-pilot-secret-change-before-production")
    key = base64.urlsafe_b64encode(hashlib.sha256(secret.encode("utf-8")).digest())
    return Fernet(key)


def encrypt_token(token):
    return token_cipher().encrypt(token.encode("utf-8")).decode("ascii") if token else ""


def decrypt_token(ciphertext):
    if not ciphertext:
        return ""
    try:
        return token_cipher().decrypt(ciphertext.encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return ""


def parse_datetime(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        return None


def expiry_health(expires_at):
    expires = parse_datetime(expires_at)
    if not expires:
        return "unknown", None
    seconds = (expires - datetime.now()).total_seconds()
    days = max(0, int(seconds // 86400))
    if seconds <= 0:
        return "expired", 0
    if seconds <= 3 * 86400:
        return "critical", days
    if seconds <= 7 * 86400:
        return "expiring", days
    return "healthy", days


def shop_access_token(platform, shop_id=None):
    if shop_id:
        with db_connect() as conn:
            row = conn.execute("SELECT access_token_ciphertext FROM platform_auth WHERE shop_id=? AND platform_key=?", (shop_id, platform)).fetchone()
        token = decrypt_token(row["access_token_ciphertext"]) if row else ""
        if token:
            return token
    return os.environ.get(PLATFORM_AUTH[platform]["token_env"], "")


def platform_runtime_status(platform):
    auth_cfg = PLATFORM_AUTH[platform]
    app_key = os.environ.get(auth_cfg["app_key_env"], "")
    app_secret = os.environ.get(auth_cfg["secret_env"], "")
    token = os.environ.get(auth_cfg["token_env"], "")
    with db_connect() as conn:
        authorized_shop_count = conn.execute("SELECT COUNT(*) AS total FROM platform_auth WHERE platform_key=? AND access_token_ciphertext IS NOT NULL AND access_token_ciphertext<>''", (platform,)).fetchone()["total"]
    missing_config = [key for key in [auth_cfg["app_key_env"], auth_cfg["secret_env"]] if not os.environ.get(key)]
    return {
        "platform": platform,
        "name": PLATFORMS[platform]["name"],
        "app_configured": bool(app_key and app_secret),
        "token_ready": bool(token or authorized_shop_count),
        "authorized_shop_count": authorized_shop_count,
        "missing_config": missing_config,
        "token_env": auth_cfg["token_env"],
        "token_preview": token_preview(token),
    }


def effective_auth_status(auth_row):
    runtime = platform_runtime_status(auth_row["platform_key"])
    has_store_token = bool(auth_row["access_token_ciphertext"])
    health, days = expiry_health(auth_row["expires_at"])
    if auth_row["status"] in {"换Token失败", "刷新失败", "权限不足"}:
        return auth_row["status"], auth_row["issue"]
    if has_store_token and not runtime["app_configured"]:
        return "待配置", "店铺Token已保存，但缺少该平台应用Key和Secret"
    if has_store_token:
        if health == "expired":
            return "已过期", "Access Token已过期，自动同步已停止，请刷新或重新授权"
        if health == "critical":
            return "紧急续期", f"Access Token将在{days}天内过期，请立即续期"
        if health == "expiring":
            return "即将过期", f"Access Token将在{days}天内过期，建议尽快续期"
        return "已授权", "店铺独立Token有效，可发起平台请求"
    if runtime["app_configured"] and os.environ.get(PLATFORM_AUTH[auth_row["platform_key"]]["token_env"]):
        return "已授权", "当前使用平台级环境变量Token，建议迁移为一店一授权"
    if not runtime["app_configured"]:
        return "待配置", f"缺少开放平台应用密钥：{', '.join(runtime['missing_config'])}"
    if auth_row["status"] in {"授权回调成功", "待换Token"}:
        return "待换Token", auth_row["issue"]
    if not runtime["token_ready"]:
        return "待授权", f"缺少店铺授权 token：{runtime['token_env']}"
    return auth_row["status"], auth_row["issue"]


def list_authorizations():
    with db_connect() as conn:
        rows = conn.execute(
            """
            SELECT
              shops.id AS shop_id,
              shops.shop_name,
              shops.platform_key,
              shops.platform_name,
              shops.owner,
              shops.supervisor,
              shops.team,
              platform_auth.status,
              platform_auth.scopes,
              platform_auth.expires_at,
              platform_auth.issue,
              platform_auth.access_token_preview,
              platform_auth.refresh_token_preview,
              platform_auth.refresh_expires_at,
              platform_auth.authorized_at,
              platform_auth.last_refreshed_at,
              platform_auth.refresh_failures,
              platform_auth.auth_source,
              platform_auth.last_error,
              platform_auth.access_token_ciphertext,
              platform_auth.last_checked_at,
              platform_auth.updated_at
            FROM shops
            JOIN platform_auth ON platform_auth.shop_id = shops.id
            ORDER BY shops.id
            """
        ).fetchall()
    authorizations = []
    for row in rows:
        status, issue = effective_auth_status(row)
        health, days_remaining = expiry_health(row["expires_at"])
        authorizations.append(
            {
                "shop_id": row["shop_id"],
                "shop": row["shop_name"],
                "platform_key": row["platform_key"],
                "platform": row["platform_name"],
                "owner": row["owner"],
                "supervisor": row["supervisor"],
                "team": row["team"],
                "status": status,
                "expires": row["expires_at"] or "未授权",
                "expires_at": row["expires_at"],
                "refresh_expires_at": row["refresh_expires_at"],
                "expiry_health": health,
                "days_remaining": days_remaining,
                "token_preview": row["access_token_preview"] or "",
                "refresh_token_preview": row["refresh_token_preview"] or "",
                "authorized_at": row["authorized_at"],
                "last_refreshed_at": row["last_refreshed_at"],
                "refresh_failures": row["refresh_failures"] or 0,
                "auth_source": row["auth_source"] or "",
                "last_error": row["last_error"] or "",
                "scopes": row["scopes"],
                "issue": issue,
                "last_checked_at": row["last_checked_at"] or "未检查",
                "updated_at": row["updated_at"],
            }
        )
    return authorizations


def list_shops(user=None):
    with db_connect() as conn:
        rows = conn.execute("SELECT * FROM shops ORDER BY id").fetchall()
    items = [dict(row) for row in rows]
    if not user or user["role"] == "admin":
        return items
    platforms = pilot_api.allowed_platforms(user)
    shops = pilot_api.allowed_shops(user)
    return [item for item in items if (not platforms or item["platform_name"] in platforms) and (not shops or item["shop_name"] in shops)]


def user_can_access_shop(user, shop_id):
    if not user:
        return False
    if user["role"] == "admin":
        return True
    with db_connect() as conn:
        shop = conn.execute("SELECT platform_name, shop_name FROM shops WHERE id=?", (shop_id,)).fetchone()
    if not shop:
        return False
    platforms = pilot_api.allowed_platforms(user)
    shops = pilot_api.allowed_shops(user)
    return (not platforms or shop["platform_name"] in platforms) and (not shops or shop["shop_name"] in shops)


def user_can_access_platform_shop(user, platform, shop_id):
    if platform not in PLATFORMS or not user_can_access_shop(user, shop_id):
        return False
    with db_connect() as conn:
        return bool(conn.execute("SELECT 1 FROM shops WHERE id=? AND platform_key=?", (shop_id, platform)).fetchone())


def upload_file_name(path):
    decoded = unquote(path)
    if not decoded.startswith("/uploads/"):
        return ""
    relative = decoded[len("/uploads/"):]
    if not relative or "/" in relative or "\\" in relative or relative in {".", ".."}:
        return ""
    return relative


def user_can_access_upload(user, path):
    file_name = upload_file_name(path)
    if not user or not file_name:
        return False
    with pilot_api.connect() as conn:
        row = conn.execute(
            """SELECT review_orders.platform, review_orders.shop_name
               FROM feedback_media
               JOIN customer_feedback ON customer_feedback.id=feedback_media.feedback_id
               JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id
               JOIN review_orders ON review_orders.id=review_invitations.order_id
               WHERE feedback_media.file_name=?""",
            (file_name,),
        ).fetchone()
    if not row:
        return False
    platforms = pilot_api.allowed_platforms(user)
    shops = pilot_api.allowed_shops(user)
    return (not platforms or row["platform"] in platforms) and (not shops or row["shop_name"] in shops)


def serve_upload(handler, path, head_only=False):
    file_name = upload_file_name(path)
    file_path = pilot_api.UPLOAD_DIR / file_name
    if not file_name or not file_path.is_file():
        pilot_api.json_response(handler, 404, {"ok": False, "message": "素材不存在"})
        return
    content_type = mimetypes.guess_type(file_name)[0] or "application/octet-stream"
    handler.send_response(200)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(file_path.stat().st_size))
    handler.send_header("Cache-Control", "private, max-age=300")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    if not head_only:
        handler.wfile.write(file_path.read_bytes())


def create_shop(payload, user=None):
    shop_name = str(payload.get("shop_name") or "").strip()
    platform_key = str(payload.get("platform_key") or "").strip()
    owner = str(payload.get("owner") or "未分配运营").strip()
    supervisor = str(payload.get("supervisor") or "未分配主管").strip()
    team = str(payload.get("team") or "未分组").strip()
    if not shop_name:
        return 422, {"ok": False, "message": "shop_name不能为空"}
    if platform_key not in PLATFORMS:
        return 422, {"ok": False, "message": "platform_key不正确", "allowed": list(PLATFORMS)}
    if user and user["role"] != "admin":
        allowed_platforms = pilot_api.allowed_platforms(user)
        if allowed_platforms and PLATFORMS[platform_key]["name"] not in allowed_platforms:
            return 403, {"ok": False, "message": "不能在当前账号范围外新增平台店铺"}
        owner = user["display_name"]
        with pilot_api.connect() as user_conn:
            parent = user_conn.execute("SELECT display_name FROM users WHERE id=?", (user.get("parent_user_id"),)).fetchone()
        supervisor = parent["display_name"] if parent else user["display_name"]
    created_at = now_text()
    try:
        with db_connect() as conn:
            conn.execute(
                """
                INSERT INTO shops(shop_name, platform_key, platform_name, owner, supervisor, team, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (shop_name, platform_key, PLATFORMS[platform_key]["name"], owner, supervisor, team, created_at),
            )
            shop_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            conn.execute(
                """
                INSERT INTO platform_auth(shop_id, platform_key, status, scopes, issue, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (shop_id, platform_key, "待授权", PLATFORM_AUTH[platform_key]["scopes"], "新店铺待发起官方授权", created_at),
            )
            conn.execute(
                "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                (payload.get("actor") or "admin", "create_shop", shop_name, f"新增{PLATFORMS[platform_key]['name']}店铺", created_at),
            )
        if user and user["role"] != "admin" and user.get("allowed_shops") != "all" and shop_name not in pilot_api.allowed_shops(user):
            with pilot_api.connect() as user_conn:
                current = user_conn.execute("SELECT allowed_shops FROM users WHERE id=?", (user["id"],)).fetchone()
                current_shops = [item.strip() for item in (current["allowed_shops"] or "").split(",") if item.strip() and item.strip() != pilot_api.NO_SHOPS_SCOPE]
                if shop_name not in current_shops:
                    user_conn.execute("UPDATE users SET allowed_shops=? WHERE id=?", (",".join([*current_shops, shop_name]), user["id"]))
        return 200, {"ok": True, "shop_id": shop_id, "message": "店铺已创建，等待官方授权"}
    except sqlite3.IntegrityError:
        return 409, {"ok": False, "message": "店铺名称已存在"}


def bulk_create_shops(payload, user=None):
    shops = payload.get("shops") or []
    if not isinstance(shops, list) or not shops or len(shops) > 500:
        return 422, {"ok": False, "message": "每次批量导入1到500家店铺"}
    success, errors = [], []
    for index, shop in enumerate(shops, 1):
        code, result = create_shop({**shop, "actor": payload.get("actor") or "admin"}, user)
        if code == 200:
            success.append({"row": index, "shop_id": result["shop_id"], "shop_name": shop.get("shop_name")})
        else:
            errors.append({"row": index, "shop_name": shop.get("shop_name"), "message": result["message"]})
    return 200, {"ok": True, "success": success, "errors": errors, "message": f"成功导入{len(success)}家店铺，失败{len(errors)}家"}


def update_shop(shop_id, payload, actor):
    with db_connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE id=?", (shop_id,)).fetchone()
        if not shop:
            return 404, {"ok": False, "message": "店铺不存在"}
        owner = str(payload.get("owner") or shop["owner"]).strip()
        supervisor = str(payload.get("supervisor") or shop["supervisor"]).strip()
        team = str(payload.get("team") or shop["team"]).strip()
        conn.execute("UPDATE shops SET owner=?, supervisor=?, team=? WHERE id=?", (owner, supervisor, team, shop_id))
        conn.execute("INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, 'update_shop_assignment', ?, ?, ?)", (actor, shop["shop_name"], f"owner={owner}; supervisor={supervisor}; team={team}", now_text()))
    return 200, {"ok": True, "message": "店铺负责人和分组已更新"}


def save_shop_token(platform, payload, actor):
    shop_id = int(payload.get("shop_id") or 0)
    access_token = str(payload.get("access_token") or "").strip()
    refresh_token = str(payload.get("refresh_token") or "").strip()
    expires_at = str(payload.get("expires_at") or "").strip().replace("T", " ")
    refresh_expires_at = str(payload.get("refresh_expires_at") or "").strip().replace("T", " ")
    if not access_token:
        return 422, {"ok": False, "message": "Access Token不能为空"}
    if expires_at and not parse_datetime(expires_at):
        return 422, {"ok": False, "message": "Access Token过期时间格式不正确"}
    if refresh_expires_at and not parse_datetime(refresh_expires_at):
        return 422, {"ok": False, "message": "Refresh Token过期时间格式不正确"}
    stamp = now_text()
    with db_connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE id=? AND platform_key=?", (shop_id, platform)).fetchone()
        if not shop:
            return 404, {"ok": False, "message": "店铺不存在或平台不匹配"}
        existing = conn.execute("SELECT refresh_token_ciphertext FROM platform_auth WHERE shop_id=?", (shop_id,)).fetchone()
        refresh_ciphertext = encrypt_token(refresh_token) if refresh_token else (existing["refresh_token_ciphertext"] if existing else "")
        conn.execute(
            """UPDATE platform_auth SET status='已授权', access_token_ciphertext=?, refresh_token_ciphertext=?,
               access_token_preview=?, refresh_token_preview=COALESCE(NULLIF(?,''),refresh_token_preview),
               expires_at=?, refresh_expires_at=?, authorized_at=COALESCE(authorized_at,?),
               last_refreshed_at=?, refresh_failures=0, auth_source=?, last_error=NULL,
               issue='店铺独立Token已保存', last_checked_at=?, updated_at=? WHERE shop_id=?""",
            (encrypt_token(access_token), refresh_ciphertext, token_preview(access_token), token_preview(refresh_token), expires_at or None, refresh_expires_at or None, stamp, stamp, payload.get("auth_source") or "manual", stamp, stamp, shop_id),
        )
        conn.execute("INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, 'save_shop_token', ?, ?, ?)", (actor, shop["shop_name"], f"platform={platform}; expires_at={expires_at or 'unknown'}", stamp))
    return 200, {"ok": True, "message": "店铺Token已加密保存", "token_preview": token_preview(access_token), "expires_at": expires_at or None}


def find_oauth_token_payload(value, depth=0):
    if depth > 4 or not isinstance(value, dict):
        return None
    if value.get("access_token") or value.get("accessToken"):
        return value
    for key in ("data", "result", "response", "access_token_response"):
        nested = find_oauth_token_payload(value.get(key), depth + 1)
        if nested:
            return nested
    for nested_value in value.values():
        nested = find_oauth_token_payload(nested_value, depth + 1)
        if nested:
            return nested
    return None


def oauth_error_message(value):
    if isinstance(value, dict):
        for key in ("error_description", "error_message", "message", "msg", "sub_msg", "error"):
            item = value.get(key)
            if isinstance(item, str) and item.strip():
                return item.strip()[:300]
        for key in ("data", "result", "response"):
            message = oauth_error_message(value.get(key))
            if message:
                return message
    return "平台Token接口未返回access_token"


def token_expiry_text(key, value):
    if value in (None, ""):
        return ""
    if isinstance(value, str) and not value.strip().replace(".", "", 1).isdigit():
        parsed = parse_datetime(value.strip().replace("T", " ").replace("Z", ""))
        return parsed.strftime("%Y-%m-%d %H:%M:%S") if parsed else ""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    absolute = key.endswith("_at") or "expire_time" in key or number > 100_000_000
    target = datetime.fromtimestamp(number) if absolute else datetime.now() + timedelta(seconds=max(0, number))
    return target.strftime("%Y-%m-%d %H:%M:%S")


def first_token_value(node, keys):
    for key in keys:
        if node.get(key) not in (None, ""):
            return key, node[key]
    return "", None


def oauth_identity_value(value, keys, depth=0):
    if depth > 4 or not isinstance(value, dict):
        return ""
    for key in keys:
        item = value.get(key)
        if item not in (None, ""):
            return str(item).strip()
    for key in ("data", "result", "response", "access_token_response"):
        item = oauth_identity_value(value.get(key), keys, depth + 1)
        if item:
            return item
    return ""


def request_oauth_token(platform, grant_type, credential, redirect_uri=""):
    cfg = PLATFORM_AUTH[platform]
    payload = {
        "grant_type": grant_type,
        cfg["client_param"]: os.environ.get(cfg["app_key_env"], ""),
        cfg["secret_param"]: os.environ.get(cfg["secret_env"], ""),
    }
    if grant_type == "authorization_code":
        payload["code"] = credential
        if redirect_uri and platform == "taobao":
            payload["redirect_uri"] = redirect_uri
    else:
        payload["refresh_token"] = credential
    token_format = cfg["token_format"].lower()
    token_url = cfg["token_url"]
    if token_format == "json":
        http_code, response = request_json_body(token_url, payload, timeout=20)
    else:
        http_code, response = request_json(token_url, method="POST", body=payload, timeout=20)
    node = find_oauth_token_payload(response)
    if not 200 <= http_code < 300 or not node:
        return 502, {"ok": False, "message": oauth_error_message(response), "http_status": http_code}
    access_token = str(node.get("access_token") or node.get("accessToken") or "").strip()
    refresh_token = str(node.get("refresh_token") or node.get("refreshToken") or "").strip()
    if grant_type == "refresh_token" and not refresh_token:
        refresh_token = credential
    expires_key, expires_value = first_token_value(node, ("expires_in", "expiresIn", "expire_in", "expires_at", "expire_time"))
    refresh_key, refresh_value = first_token_value(node, ("refresh_token_expires_in", "refresh_expires_in", "refreshTokenExpiresIn", "refresh_expires_at", "refresh_expire_time"))
    return 200, {
        "ok": True,
        "access_token": access_token,
        "refresh_token": refresh_token,
        "expires_at": token_expiry_text(expires_key, expires_value),
        "refresh_expires_at": token_expiry_text(refresh_key, refresh_value),
        "account_id": oauth_identity_value(response, ("shop_id", "seller_id", "owner_id", "ownerId", "taobao_user_id", "user_id", "uid", "account_id")),
        "account_name": oauth_identity_value(response, ("shop_name", "seller_name", "owner_name", "ownerName", "taobao_user_nick", "user_nick", "nick", "account_name")),
    }


def record_token_failure(platform, shop_id, message, action):
    stamp = now_text()
    safe_message = str(message or "平台Token接口调用失败")[:300]
    with db_connect() as conn:
        shop = conn.execute("SELECT shop_name FROM shops WHERE id=?", (shop_id,)).fetchone()
        conn.execute(
            """UPDATE platform_auth SET status=?, issue=?, last_error=?, refresh_failures=COALESCE(refresh_failures,0)+1,
               last_checked_at=?, updated_at=? WHERE shop_id=?""",
            ("刷新失败" if action == "refresh" else "换Token失败", safe_message, safe_message, stamp, stamp, shop_id),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES ('system', ?, ?, ?, ?)",
            (f"oauth_{action}_failed", shop["shop_name"] if shop else str(shop_id), f"platform={platform}; {safe_message}", stamp),
        )


def exchange_authorization_code(platform, shop_id, code, redirect_uri):
    http_code, token = request_oauth_token(platform, "authorization_code", code, redirect_uri)
    if http_code != 200:
        record_token_failure(platform, shop_id, token["message"], "exchange")
        return http_code, {"ok": False, "stage": "token_exchange_failed", "message": f"平台授权成功，但自动换取Token失败：{token['message']}"}
    save_code, saved = save_shop_token(platform, {**token, "shop_id": shop_id, "auth_source": "oauth"}, "platform-oauth")
    if save_code != 200:
        record_token_failure(platform, shop_id, saved["message"], "exchange")
        return save_code, {"ok": False, "stage": "token_save_failed", "message": saved["message"]}
    return 200, {"ok": True, "stage": "authorized", "message": "店铺授权成功，Token已加密保存", "expires_at": token.get("expires_at") or None}


def authorization_summary(items):
    summary = {"total": len(items), "authorized": 0, "pending": 0, "expiring": 0, "critical": 0, "expired": 0, "failed": 0}
    reminders = []
    for item in items:
        status = item["status"]
        if status == "已授权": summary["authorized"] += 1
        elif status == "即将过期": summary["expiring"] += 1
        elif status == "紧急续期": summary["critical"] += 1
        elif status == "已过期": summary["expired"] += 1
        elif status in {"换Token失败", "刷新失败", "权限不足"}: summary["failed"] += 1
        else: summary["pending"] += 1
        if status in {"即将过期", "紧急续期", "已过期", "换Token失败", "刷新失败", "权限不足"}:
            reminders.append({"shop_id": item["shop_id"], "shop": item["shop"], "platform": item["platform"], "owner": item["owner"], "status": status, "expires_at": item["expires_at"], "issue": item["issue"]})
    return summary, reminders


def build_auth_url(platform, payload, host_header):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    runtime = platform_runtime_status(platform)
    auth_cfg = PLATFORM_AUTH[platform]
    shop_id = payload.get("shop_id")
    if not shop_id:
        return 422, {"ok": False, "message": "必须指定要授权的店铺"}
    with db_connect() as conn:
        shop = conn.execute("SELECT id, platform_key FROM shops WHERE id=?", (shop_id,)).fetchone()
    if not shop or shop["platform_key"] != platform:
        return 404, {"ok": False, "message": "店铺不存在或平台不匹配"}
    if not runtime["app_configured"]:
        return 200, {
            "ok": False,
            "stage": "pending_config",
            "platform": platform,
            "name": PLATFORMS[platform]["name"],
            "auth_url": None,
            "message": f"还不能生成真实授权链接，缺少开放平台应用密钥：{', '.join(runtime['missing_config'])}",
            "required_env": runtime["missing_config"],
            "docs": PLATFORMS[platform]["docs"],
            "next_step": "先让有权限账号申请开放平台应用和权限包，再把app_key/app_secret写入.env",
        }
    public_base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    redirect_uri = payload.get("redirect_uri") or (f"{public_base}/api/integrations/{platform}/callback" if public_base else f"http://{host_header}/api/integrations/{platform}/callback")
    state_value = secrets.token_urlsafe(32)
    created_at = now_text()
    state_expires = (datetime.now() + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")

    with db_connect() as conn:
        conn.execute("DELETE FROM platform_auth_attempts WHERE expires_at<? OR used_at IS NOT NULL", (created_at,))
        conn.execute("INSERT INTO platform_auth_attempts(state, shop_id, platform_key, redirect_uri, expires_at, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)", (state_value, shop_id, platform, redirect_uri, state_expires, payload.get("actor") or "admin", created_at))
        conn.execute(
            """
            INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (platform, shop_id, "auth_url", "created", "生成官方授权链接", created_at),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (payload.get("actor") or "admin", "create_auth_url", platform, f"shop_id={shop_id or 'unknown'}", created_at),
        )

    params = {
        "response_type": "code",
        auth_cfg["client_param"]: os.environ[auth_cfg["app_key_env"]],
        "redirect_uri": redirect_uri,
        "state": state_value,
    }
    return 200, {
        "ok": True,
        "stage": "ready_to_authorize",
        "platform": platform,
        "name": PLATFORMS[platform]["name"],
        "auth_url": f"{auth_cfg['auth_base']}?{urlencode(params)}",
        "redirect_uri": redirect_uri,
        "state": state_value,
        "scopes": auth_cfg["scopes"],
        "message": "已生成授权链接，需要店铺主账号或有授权权限的子账号在官方页面确认",
    }


def build_account_auth_url(platform, payload, host_header, user):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    allowed = pilot_api.allowed_platforms(user)
    if allowed and PLATFORMS[platform]["name"] not in allowed:
        return 403, {"ok": False, "message": "当前账号没有该平台授权范围"}
    runtime = platform_runtime_status(platform)
    if not runtime["app_configured"]:
        return 200, {
            "ok": False,
            "stage": "pending_config",
            "platform": platform,
            "message": f"还不能发起新增授权，缺少开放平台应用密钥：{', '.join(runtime['missing_config'])}",
            "required_env": runtime["missing_config"],
            "docs": PLATFORMS[platform]["docs"],
        }
    public_base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    redirect_uri = payload.get("redirect_uri") or (f"{public_base}/api/integrations/{platform}/callback" if public_base else f"http://{host_header}/api/integrations/{platform}/callback")
    state_value = secrets.token_urlsafe(32)
    created_at = now_text()
    expires_at = (datetime.now() + timedelta(minutes=10)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as conn:
        conn.execute("DELETE FROM account_auth_attempts WHERE expires_at<? OR used_at IS NOT NULL", (created_at,))
        conn.execute(
            "INSERT INTO account_auth_attempts(state, platform_key, redirect_uri, requested_by_user_id, requested_by, expires_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (state_value, platform, redirect_uri, user["id"], user["display_name"], expires_at, created_at),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, 'start_account_authorization', ?, ?, ?)",
            (user["display_name"], platform, "等待平台账号登录并确认授权", created_at),
        )
    cfg = PLATFORM_AUTH[platform]
    params = {
        "response_type": "code",
        cfg["client_param"]: os.environ[cfg["app_key_env"]],
        "redirect_uri": redirect_uri,
        "state": state_value,
    }
    return 200, {
        "ok": True,
        "stage": "ready_to_authorize_account",
        "platform": platform,
        "name": PLATFORMS[platform]["name"],
        "auth_url": f"{cfg['auth_base']}?{urlencode(params)}",
        "state": state_value,
        "message": "请在平台官方窗口登录账号并确认授权；授权完成后系统会自动新增账号和店铺",
    }


def account_shop_name(platform, token, state_value):
    name = str(token.get("account_name") or "").strip()
    if name:
        return name[:100]
    account_id = str(token.get("account_id") or "").strip()
    suffix = account_id[-8:] if account_id else state_value[-8:]
    return f"{PLATFORMS[platform]['name']}授权账号-{suffix}"


def find_or_create_authorized_shop(platform, token, state_value, user):
    account_id = str(token.get("account_id") or "").strip()
    shop_name = account_shop_name(platform, token, state_value)
    with db_connect() as conn:
        if account_id:
            shop = conn.execute("SELECT id, shop_name FROM shops WHERE platform_key=? AND platform_account_id=? LIMIT 1", (platform, account_id)).fetchone()
        else:
            shop = conn.execute("SELECT id, shop_name FROM shops WHERE platform_key=? AND shop_name=? AND COALESCE(platform_account_id,'')='' LIMIT 1", (platform, shop_name)).fetchone()
    if shop:
        shop_id = shop["id"]
        shop_name = shop["shop_name"]
        if user["role"] != "admin" and user.get("allowed_shops") != "all" and shop_name not in pilot_api.allowed_shops(user):
            with pilot_api.connect() as conn:
                current = conn.execute("SELECT allowed_shops FROM users WHERE id=?", (user["id"],)).fetchone()
                current_shops = [item.strip() for item in (current["allowed_shops"] or "").split(",") if item.strip() and item.strip() != pilot_api.NO_SHOPS_SCOPE]
                conn.execute("UPDATE users SET allowed_shops=? WHERE id=?", (",".join([*current_shops, shop_name]), user["id"]))
    else:
        with db_connect() as conn:
            conflict = conn.execute("SELECT 1 FROM shops WHERE shop_name=?", (shop_name,)).fetchone()
            if conflict:
                suffix = account_id[-6:] if account_id else platform
                base = f"{shop_name}-{PLATFORMS[platform]['name']}-{suffix}"[:100]
                candidate, counter = base, 2
                while conn.execute("SELECT 1 FROM shops WHERE shop_name=?", (candidate,)).fetchone():
                    candidate = f"{base[:94]}-{counter}"
                    counter += 1
                shop_name = candidate
        code, created = create_shop({
            "shop_name": shop_name,
            "platform_key": platform,
            "owner": user["display_name"],
            "supervisor": user["display_name"],
            "team": "授权同步",
            "actor": user["display_name"],
        }, user)
        if code != 200:
            return code, {"ok": False, "message": created["message"]}
        shop_id = created["shop_id"]
    if account_id:
        with db_connect() as conn:
            conn.execute("UPDATE shops SET platform_account_id=? WHERE id=?", (account_id, shop_id))
    return 200, {"ok": True, "shop_id": shop_id, "shop_name": shop_name}


def handle_account_auth_callback(platform, state_value, code):
    created_at = now_text()
    with db_connect() as conn:
        attempt = conn.execute("SELECT * FROM account_auth_attempts WHERE state=? AND platform_key=?", (state_value, platform)).fetchone()
        if not attempt or attempt["used_at"] or attempt["expires_at"] < created_at:
            return 400, {"ok": False, "platform": platform, "stage": "invalid_state", "message": "新增授权已失效，请回到评链通重新发起"}
        conn.execute("UPDATE account_auth_attempts SET used_at=?, status=? WHERE state=?", (created_at, "callback_received" if code else "missing_code", state_value))
    if not code:
        return 400, {"ok": False, "platform": platform, "stage": "missing_code", "message": "平台没有返回授权码，请重新授权"}
    exchange_code, token = request_oauth_token(platform, "authorization_code", code, attempt["redirect_uri"])
    if exchange_code != 200:
        with db_connect() as conn:
            conn.execute("UPDATE account_auth_attempts SET status='token_exchange_failed', last_error=? WHERE state=?", (token["message"], state_value))
            conn.execute("INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, 'account_authorization_failed', ?, ?, ?)", (attempt["requested_by"], platform, token["message"], now_text()))
        return exchange_code, {"ok": False, "platform": platform, "stage": "token_exchange_failed", "message": f"平台登录成功，但获取授权失败：{token['message']}"}
    with pilot_api.connect() as conn:
        user = conn.execute("SELECT * FROM users WHERE id=? AND status='active'", (attempt["requested_by_user_id"],)).fetchone()
    if not user:
        with db_connect() as conn:
            conn.execute("UPDATE account_auth_attempts SET status='requester_unavailable', last_error=? WHERE state=?", ("发起授权的账号已停用", state_value))
        return 403, {"ok": False, "platform": platform, "stage": "requester_unavailable", "message": "发起授权的账号已停用，请由有效账号重新发起"}
    shop_code, shop = find_or_create_authorized_shop(platform, token, state_value, dict(user))
    if shop_code != 200:
        with db_connect() as conn:
            conn.execute("UPDATE account_auth_attempts SET status='shop_create_failed', last_error=? WHERE state=?", (shop["message"], state_value))
        return shop_code, {"ok": False, "platform": platform, "stage": "shop_create_failed", "message": shop["message"]}
    save_code, saved = save_shop_token(platform, {**token, "shop_id": shop["shop_id"], "auth_source": "oauth-account"}, "platform-oauth")
    if save_code != 200:
        record_token_failure(platform, shop["shop_id"], saved["message"], "exchange")
        with db_connect() as conn:
            conn.execute("UPDATE account_auth_attempts SET status='token_save_failed', last_error=? WHERE state=?", (saved["message"], state_value))
        return save_code, {"ok": False, "platform": platform, "stage": "token_save_failed", "message": saved["message"]}
    with db_connect() as conn:
        conn.execute("UPDATE account_auth_attempts SET status='authorized' WHERE state=?", (state_value,))
        conn.execute("INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, message, created_at) VALUES (?, ?, 'account_authorization', 'success', ?, ?)", (platform, shop["shop_id"], "平台账号授权成功，店铺已自动同步", now_text()))
        conn.execute("INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, 'account_authorization_complete', ?, ?, ?)", (attempt["requested_by"], shop["shop_name"], f"platform={platform}; account_id={token.get('account_id') or 'unknown'}", now_text()))
    return 200, {"ok": True, "platform": platform, "stage": "authorized_account", "shop_id": shop["shop_id"], "shop_name": shop["shop_name"], "message": "平台账号授权成功，店铺已自动新增并接入"}


def handle_platform_callback(platform, query):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    code = (query.get("code") or query.get("auth_code") or [""])[0]
    state_value = (query.get("state") or [""])[0]
    with db_connect() as conn:
        account_attempt = conn.execute("SELECT 1 FROM account_auth_attempts WHERE state=? AND platform_key=?", (state_value, platform)).fetchone()
    if account_attempt:
        return handle_account_auth_callback(platform, state_value, code)
    created_at = now_text()
    with db_connect() as conn:
        attempt = conn.execute("SELECT * FROM platform_auth_attempts WHERE state=? AND platform_key=?", (state_value, platform)).fetchone()
        if not attempt or attempt["used_at"] or attempt["expires_at"] < created_at:
            return 400, {"ok": False, "platform": platform, "stage": "invalid_state", "message": "授权状态已失效，请回到评链通重新点击授权"}
        status = "callback_received" if code else "callback_missing_code"
        conn.execute("UPDATE platform_auth_attempts SET used_at=? WHERE state=?", (created_at, state_value))
        if code:
            conn.execute("UPDATE platform_auth SET status='待换Token', issue='已收到官方授权码，正在自动换取Token', last_checked_at=?, updated_at=? WHERE shop_id=?", (created_at, created_at, attempt["shop_id"]))
        conn.execute(
            """
            INSERT INTO sync_jobs(platform_key, job_type, status, message, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (platform, "oauth_callback", status, "收到授权回调，开始自动换取Token" if code else "授权回调缺少code", created_at),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            ("platform", "oauth_callback", platform, f"state={state_value}; code_received={bool(code)}", created_at),
        )
    if not code:
        return 400, {
            "ok": False,
            "platform": platform,
            "name": PLATFORMS[platform]["name"],
            "stage": "missing_code",
            "message": "没有收到授权code，请检查平台授权是否成功",
            "state": state_value,
            "shop_id": attempt["shop_id"],
            "code_received": False,
        }
    exchange_code, exchange = exchange_authorization_code(platform, attempt["shop_id"], code, attempt["redirect_uri"])
    with db_connect() as conn:
        conn.execute(
            "INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, message, created_at) VALUES (?, ?, 'token_exchange', ?, ?, ?)",
            (platform, attempt["shop_id"], "success" if exchange.get("ok") else "failed", exchange["message"], now_text()),
        )
    return exchange_code, {
        **exchange,
        "platform": platform,
        "name": PLATFORMS[platform]["name"],
        "state": state_value,
        "shop_id": attempt["shop_id"],
        "code_received": True,
    }


def list_sync_jobs():
    with db_connect() as conn:
        rows = conn.execute(
            """
            SELECT sync_jobs.*, shops.shop_name
            FROM sync_jobs
            LEFT JOIN shops ON shops.id = sync_jobs.shop_id
            ORDER BY sync_jobs.id DESC
            LIMIT 30
            """
        ).fetchall()
    return [dict(row) for row in rows]


def growth_snapshot():
    with db_connect() as conn:
        orders = [dict(row) for row in conn.execute("SELECT * FROM review_orders ORDER BY completed_at DESC").fetchall()]
        feedback = [dict(row) for row in conn.execute(
            """
            SELECT customer_feedback.*, review_invitations.token, review_orders.platform,
                   review_orders.shop_name, review_orders.platform_order_id,
                   review_orders.buyer_mask, review_orders.product_name
            FROM customer_feedback
            JOIN review_invitations ON review_invitations.id = customer_feedback.invitation_id
            JOIN review_orders ON review_orders.id = review_invitations.order_id
            ORDER BY customer_feedback.id DESC
            """
        ).fetchall()]
        tasks = [dict(row) for row in conn.execute(
            """
            SELECT growth_tasks.*, customer_feedback.score, customer_feedback.risk_level,
                   review_orders.platform, review_orders.shop_name, review_orders.buyer_mask,
                   review_orders.product_name
            FROM growth_tasks
            JOIN customer_feedback ON customer_feedback.id = growth_tasks.feedback_id
            JOIN review_invitations ON review_invitations.id = customer_feedback.invitation_id
            JOIN review_orders ON review_orders.id = review_invitations.order_id
            ORDER BY growth_tasks.id DESC
            """
        ).fetchall()]
        rewards = [dict(row) for row in conn.execute(
            """
            SELECT reward_records.*, review_orders.platform, review_orders.buyer_mask, review_orders.product_name
            FROM reward_records
            JOIN customer_feedback ON customer_feedback.id = reward_records.feedback_id
            JOIN review_invitations ON review_invitations.id = customer_feedback.invitation_id
            JOIN review_orders ON review_orders.id = review_invitations.order_id
            ORDER BY reward_records.id DESC
            """
        ).fetchall()]
    metrics = {
        "completed_orders": len(orders),
        "invited": sum(order["invite_status"] != "待触达" for order in orders),
        "feedback": len(feedback),
        "risk": sum(item["risk_level"] == "高风险" for item in feedback),
        "ugc": sum(item["media_authorized"] == 1 and item["media_count"] > 0 for item in feedback),
        "platform_review": sum(item["task_type"] == "回平台评价" and item["status"] == "已完成" for item in tasks),
    }
    return {"metrics": metrics, "orders": orders, "feedback": feedback, "tasks": tasks, "rewards": rewards}


def create_invitation(payload):
    order_id = int(payload.get("order_id") or 0)
    channel = str(payload.get("channel") or "短信")
    created_at = now_text()
    with db_connect() as conn:
        order = conn.execute("SELECT * FROM review_orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            return 404, {"ok": False, "message": "订单不存在"}
        existing = conn.execute("SELECT token FROM review_invitations WHERE order_id = ?", (order_id,)).fetchone()
        if existing:
            return 200, {"ok": True, "token": existing["token"], "url": f"/feedback.html?token={existing['token']}", "message": "该订单已有反馈邀请"}
        token = hashlib.sha256(f"{order['platform_order_id']}:{time.time()}".encode()).hexdigest()[:20]
        conn.execute("INSERT INTO review_invitations(order_id, channel, token, status, sent_at, created_at) VALUES (?, ?, ?, ?, ?, ?)", (order_id, channel, token, "已发送", created_at, created_at))
        conn.execute("UPDATE review_orders SET invite_status = '已触达' WHERE id = ?", (order_id,))
    return 201, {"ok": True, "token": token, "url": f"/feedback.html?token={token}", "message": "反馈邀请已创建"}


def invitation_detail(token):
    with db_connect() as conn:
        row = conn.execute(
            """
            SELECT review_invitations.*, review_orders.platform, review_orders.shop_name,
                   review_orders.platform_order_id, review_orders.buyer_mask, review_orders.product_name
            FROM review_invitations JOIN review_orders ON review_orders.id = review_invitations.order_id
            WHERE review_invitations.token = ?
            """, (token,)
        ).fetchone()
    return dict(row) if row else None


def submit_feedback(payload):
    token = str(payload.get("token") or "").strip()
    score = int(payload.get("score") or 0)
    content = str(payload.get("content") or "").strip()
    media_count = max(0, int(payload.get("media_count") or 0))
    media_authorized = 1 if payload.get("media_authorized") else 0
    if score not in range(1, 6) or not content:
        return 422, {"ok": False, "message": "请填写1至5星评分和反馈内容"}
    created_at = now_text()
    with db_connect() as conn:
        invitation = conn.execute("SELECT * FROM review_invitations WHERE token = ?", (token,)).fetchone()
        if not invitation:
            return 404, {"ok": False, "message": "反馈链接不存在或已失效"}
        if conn.execute("SELECT id FROM customer_feedback WHERE invitation_id = ?", (invitation["id"],)).fetchone():
            return 409, {"ok": False, "message": "该订单已经提交过反馈"}
        risk_level = "高风险" if score <= 2 or any(word in content for word in RISK_WORDS) else "中风险" if score == 3 else "低风险"
        route = "售后处置" if risk_level == "高风险" else "人工回访" if risk_level == "中风险" else "评价增长"
        status = "待处理" if risk_level != "低风险" else "待引导"
        conn.execute("INSERT INTO customer_feedback(invitation_id, score, content, media_count, media_authorized, risk_level, route, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (invitation["id"], score, content, media_count, media_authorized, risk_level, route, status, created_at))
        feedback_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        task_type, owner = ("差评预警", "售后主管") if risk_level == "高风险" else ("满意度回访", "售后客服") if risk_level == "中风险" else ("回平台评价", "口碑运营")
        conn.execute("INSERT INTO growth_tasks(feedback_id, task_type, status, owner, created_at) VALUES (?, ?, ?, ?, ?)", (feedback_id, task_type, "待处理" if risk_level != "低风险" else "待引导", owner, created_at))
        if media_count and media_authorized:
            conn.execute("INSERT INTO reward_records(feedback_id, reward_type, reward_name, status, created_at) VALUES (?, ?, ?, ?, ?)", (feedback_id, "买家秀激励", "待对接复购权益", "待对接", created_at))
        conn.execute("UPDATE review_invitations SET status = '已提交', submitted_at = ? WHERE id = ?", (created_at, invitation["id"]))
        conn.execute("UPDATE review_orders SET invite_status = '已反馈' WHERE id = ?", (invitation["order_id"],))
    message = "我们已优先创建售后任务，不会要求您公开好评。" if risk_level == "高风险" else "感谢真实反馈，您可以自愿返回原平台评价。" if risk_level == "低风险" else "反馈已收到，客服将进一步回访。"
    return 201, {"ok": True, "feedback_id": feedback_id, "risk_level": risk_level, "route": route, "message": message}


def update_growth_task(task_id, payload):
    status = str(payload.get("status") or "").strip()
    if status not in ["待处理", "处理中", "待引导", "已完成"]:
        return 422, {"ok": False, "message": "任务状态不正确"}
    with db_connect() as conn:
        task = conn.execute("SELECT * FROM growth_tasks WHERE id = ?", (task_id,)).fetchone()
        if not task:
            return 404, {"ok": False, "message": "任务不存在"}
        conn.execute("UPDATE growth_tasks SET status = ? WHERE id = ?", (status, task_id))
        conn.execute("UPDATE customer_feedback SET status = ? WHERE id = ?", (status, task["feedback_id"]))
    return 200, {"ok": True, "message": "任务状态已更新"}


def create_sync_job(platform, payload):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    missing = require_credentials(platform, payload.get("shop_id"))
    created_at = now_text()
    status = "blocked" if missing else "queued"
    message = missing["message"] if missing else "同步任务已创建，可调用真实订单接口"
    with db_connect() as conn:
        conn.execute(
            """
            INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, total, success, failed, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (platform, payload.get("shop_id"), payload.get("job_type") or "orders", status, 0, 0, 0, message, created_at),
        )
    if missing:
        return 200, {"ok": False, "stage": "blocked", "platform": platform, "message": message, "required_env": missing["required_env"]}
    return 200, {"ok": True, "stage": "queued", "platform": platform, "message": message}


def ensure_mock_shop(platform, user):
    """Create or reuse a clearly labelled demo shop for offline acceptance tests."""
    shop_name = f"{PLATFORMS[platform]['name']}-模拟联调店"
    with db_connect() as conn:
        row = conn.execute("SELECT id FROM shops WHERE platform_key=? AND shop_name=?", (platform, shop_name)).fetchone()
    if row:
        return int(row["id"]), shop_name, False
    code, created = create_shop(
        {
            "shop_name": shop_name,
            "platform_key": platform,
            "owner": user.get("display_name") or "技术联调",
            "supervisor": user.get("display_name") or "技术联调",
            "team": "技术联调组",
            "actor": user.get("display_name") or "system",
        },
        user,
    )
    if code == 200:
        return int(created["shop_id"]), shop_name, True
    with db_connect() as conn:
        row = conn.execute("SELECT id FROM shops WHERE platform_key=? AND shop_name=?", (platform, shop_name)).fetchone()
    if row:
        return int(row["id"]), shop_name, False
    raise RuntimeError(created.get("message") or "无法创建模拟联调店铺")


def mock_sync_job(platform, payload, user):
    """Run a deterministic, offline read-only pipeline for acceptance testing.

    It exercises shop scope, CSV normalization, risk classification, task creation,
    idempotent imports and sync-job reporting without pretending to call a platform.
    """
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    if os.environ.get("MOCK_SYNC_ENABLED", "true").lower() in {"0", "false", "no"}:
        return 403, {"ok": False, "message": "模拟联调已被服务器配置关闭"}
    scenario = str(payload.get("scenario") or "success").strip().lower()
    if scenario not in {"success", "partial_failure", "expired_token", "rate_limit"}:
        return 422, {"ok": False, "message": "scenario必须是success、partial_failure、expired_token或rate_limit"}
    requested_shop_id = int(payload.get("shop_id") or 0)
    shop_id, shop_name, created_shop = (ensure_mock_shop(platform, user) if not requested_shop_id else (requested_shop_id, "", False))
    with db_connect() as conn:
        shop = conn.execute("SELECT * FROM shops WHERE id=? AND platform_key=?", (shop_id, platform)).fetchone()
    if not shop:
        return 404, {"ok": False, "message": "模拟联调店铺不存在或平台不匹配"}
    if not user_can_access_platform_shop(user, platform, shop_id):
        return 403, {"ok": False, "message": "无权对该平台店铺进行模拟联调"}
    shop_name = shop["shop_name"]
    created_at = now_text()
    if scenario in {"expired_token", "rate_limit"}:
        message = "模拟Token已过期，系统应提示重新授权" if scenario == "expired_token" else "模拟平台限流，系统应记录失败并等待重试"
        with db_connect() as conn:
            conn.execute(
                "INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, total, success, failed, message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (platform, shop_id, "mock_readonly_sync", "failed", 0, 0, 1, f"模拟联调：{message}", created_at),
            )
        return 200, {"ok": False, "simulation": True, "stage": scenario, "shop_id": shop_id, "message": message, "created_shop": created_shop}

    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    platform_name = PLATFORMS[platform]["name"]
    review_rows = [
        [platform_name, shop_name, f"MOCK-{platform}-{shop_id}-1", "买家A***1", "模拟联调商品", "2", "物流没有更新，收到后发现包装破损，希望尽快处理", created_at, f"MOCK-ORDER-{stamp}-1", "标准款", "1"],
        [platform_name, shop_name, f"MOCK-{platform}-{shop_id}-2", "买家B***2", "模拟联调商品", "5", "商品符合预期，使用体验不错", created_at, f"MOCK-ORDER-{stamp}-2", "标准款", "2"],
        [platform_name, shop_name, f"MOCK-{platform}-{shop_id}-3", "买家C***3", "模拟联调商品", "3", "尺寸和页面描述有一点差异", created_at, f"MOCK-ORDER-{stamp}-3", "大号", "1"],
    ]
    if scenario == "partial_failure":
        review_rows.append([platform_name, shop_name, f"MOCK-{platform}-{shop_id}-bad", "买家D***4", "模拟联调商品", "9", "用于验证字段校验失败", created_at, f"MOCK-ORDER-{stamp}-bad", "标准款", "0"])
    review_buffer = io.StringIO()
    review_writer = csv.writer(review_buffer, lineterminator="\n")
    review_writer.writerow(["platform", "shop_name", "review_id", "buyer_mask", "product_name", "score", "content", "reviewed_at", "order_id", "sku_name", "media_count"])
    review_writer.writerows(review_rows)
    sale_buffer = io.StringIO()
    sale_writer = csv.writer(sale_buffer, lineterminator="\n")
    sale_writer.writerow(["platform", "shop_name", "after_sale_id", "order_id", "buyer_mask", "product_name", "after_sale_type", "reason", "amount", "status", "applied_at"])
    sale_writer.writerow([platform_name, shop_name, f"MOCK-SALE-{platform}-{shop_id}-1", f"MOCK-ORDER-{stamp}-1", "买家A***1", "模拟联调商品", "退款", "包装破损，申请退款", "19.90", "处理中", created_at])
    sale_writer.writerow([platform_name, shop_name, f"MOCK-SALE-{platform}-{shop_id}-2", f"MOCK-ORDER-{stamp}-3", "买家C***3", "模拟联调商品", "换货", "尺寸不合适，申请换货", "29.90", "已完成", created_at])
    review_code, review_result = voc_api.import_reviews(user, {"csv": review_buffer.getvalue(), "file_name": f"[模拟联调]{platform}-评价.csv"})
    sale_code, sale_result = voc_api.import_after_sales(user, {"csv": sale_buffer.getvalue(), "file_name": f"[模拟联调]{platform}-售后.csv"})
    errors = (review_result.get("errors") or []) + (sale_result.get("errors") or [])
    success = int(review_result.get("success") or 0) + int(sale_result.get("success") or 0)
    skipped = int(review_result.get("skipped") or 0) + int(sale_result.get("skipped") or 0)
    total = len(review_rows) + 2
    status = "mock_success" if not errors else "mock_partial"
    message = f"模拟联调完成（非真实平台）：读取{total}条，新增{success}条，重复{skipped}条，失败{len(errors)}条"
    with db_connect() as conn:
        conn.execute(
            "INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, total, success, failed, message, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (platform, shop_id, "mock_readonly_sync", status, total, success, len(errors), message, created_at),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (user.get("display_name") or "system", "mock_readonly_sync", shop_name, message, created_at),
        )
    return 200, {"ok": True, "simulation": True, "stage": status, "shop_id": shop_id, "shop_name": shop_name, "created_shop": created_shop, "total": total, "success": success, "skipped": skipped, "failed": len(errors), "errors": errors[:10], "message": message}


def refresh_platform_token(platform, payload):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    shop_id = int(payload.get("shop_id") or 0)
    if not shop_id:
        return 422, {"ok": False, "message": "必须指定要刷新的店铺"}
    runtime = platform_runtime_status(platform)
    if not runtime["app_configured"]:
        return 409, {"ok": False, "stage": "blocked", "platform": platform, "message": "缺少应用密钥，不能刷新Token", "required_env": runtime["missing_config"]}
    with db_connect() as conn:
        row = conn.execute(
            "SELECT shops.shop_name, platform_auth.refresh_token_ciphertext FROM shops JOIN platform_auth ON platform_auth.shop_id=shops.id WHERE shops.id=? AND shops.platform_key=?",
            (shop_id, platform),
        ).fetchone()
    if not row:
        return 404, {"ok": False, "message": "店铺不存在或平台不匹配"}
    refresh_token = decrypt_token(row["refresh_token_ciphertext"])
    if not refresh_token:
        return 409, {"ok": False, "stage": "reauthorize_required", "message": "该店铺没有Refresh Token，请重新发起官方授权"}
    http_code, token = request_oauth_token(platform, "refresh_token", refresh_token)
    if http_code != 200:
        record_token_failure(platform, shop_id, token["message"], "refresh")
        return http_code, {"ok": False, "stage": "refresh_failed", "message": f"Token刷新失败：{token['message']}"}
    save_code, saved = save_shop_token(platform, {**token, "shop_id": shop_id, "auth_source": "oauth-refresh"}, payload.get("actor") or "system")
    if save_code != 200:
        record_token_failure(platform, shop_id, saved["message"], "refresh")
        return save_code, {"ok": False, "stage": "refresh_save_failed", "message": saved["message"]}
    return 200, {"ok": True, "stage": "refreshed", "platform": platform, "shop_id": shop_id, "message": "店铺Token已自动刷新", "expires_at": token.get("expires_at") or None}


def refresh_due_tokens():
    threshold = (datetime.now() + timedelta(hours=24)).strftime("%Y-%m-%d %H:%M:%S")
    with db_connect() as conn:
        rows = conn.execute(
            """SELECT shops.id AS shop_id, shops.platform_key,
                      COALESCE(platform_auth.refresh_failures,0) AS refresh_failures,
                      platform_auth.last_checked_at
               FROM shops
               JOIN platform_auth ON platform_auth.shop_id=shops.id
               WHERE platform_auth.refresh_token_ciphertext IS NOT NULL
                 AND platform_auth.refresh_token_ciphertext<>''
                 AND platform_auth.expires_at IS NOT NULL
                 AND platform_auth.expires_at<=?""",
            (threshold,),
        ).fetchall()
    results = []
    for row in rows:
        failures = int(row["refresh_failures"] or 0)
        last_checked = parse_datetime(row["last_checked_at"])
        backoff_hours = min(24, 2 ** max(0, failures - 1)) if failures else 0
        if backoff_hours and last_checked and last_checked > datetime.now() - timedelta(hours=backoff_hours):
            results.append({"shop_id": row["shop_id"], "platform": row["platform_key"], "status": "backoff", "ok": False, "retry_after_hours": backoff_hours})
            continue
        if platform_runtime_status(row["platform_key"])["app_configured"]:
            code, result = refresh_platform_token(row["platform_key"], {"shop_id": row["shop_id"], "actor": "system-auto-refresh"})
            results.append({"shop_id": row["shop_id"], "platform": row["platform_key"], "status": code, "ok": result.get("ok", False)})
    return results


def token_refresh_worker():
    interval = max(300, int(os.environ.get("TOKEN_REFRESH_INTERVAL_SECONDS", "3600")))
    while True:
        try:
            refresh_due_tokens()
        except Exception as error:
            print(f"Token自动刷新任务异常：{error}")
        time.sleep(interval)


def json_response(handler, status, payload):
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def oauth_callback_response(handler, status, payload):
    ok = bool(payload.get("ok"))
    title = "授权回调已接收" if ok else "授权未完成"
    message = html.escape(str(payload.get("message") or "请返回评链通重试"))
    color = "#14815a" if ok else "#b42318"
    event = json.dumps({"type": "platform-auth-complete", "ok": ok, "shop_id": payload.get("shop_id"), "stage": payload.get("stage")}, ensure_ascii=False)
    body = f"""<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{title}</title><style>body{{margin:0;display:grid;place-items:center;min-height:100vh;background:#f3f6fa;font-family:'Microsoft YaHei',sans-serif;color:#172033}}main{{width:min(460px,88vw);padding:30px;border:1px solid #e2e8f0;border-radius:10px;background:#fff;box-shadow:0 16px 45px rgba(29,61,110,.12)}}h1{{margin:0 0 14px;color:{color};font-size:22px}}p{{margin:0;color:#68758a;line-height:1.8}}small{{display:block;margin-top:18px;color:#8a94a5}}</style></head><body><main><h1>{title}</h1><p>{message}</p><small>此窗口将自动关闭</small></main><script>if(window.opener)window.opener.postMessage({event},window.location.origin);setTimeout(()=>window.close(),1500);</script></body></html>"""
    data = body.encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def read_json(handler):
    length = int(handler.headers.get("Content-Length", "0"))
    if length <= 0:
        return {}
    raw = handler.rfile.read(length).decode("utf-8")
    if not raw.strip():
        return {}
    return json.loads(raw)


def get_ai_config():
    return {
        "api_key": RUNTIME_AI_CONFIG.get("api_key") or os.environ.get("DEEPSEEK_API_KEY", ""),
        "model": RUNTIME_AI_CONFIG.get("model") or os.environ.get("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
        "endpoint": RUNTIME_AI_CONFIG.get("endpoint") or os.environ.get("DEEPSEEK_ENDPOINT", DEEPSEEK_ENDPOINT),
        "temperature": RUNTIME_AI_CONFIG.get("temperature") if RUNTIME_AI_CONFIG.get("temperature") is not None else 0.2,
        "max_tokens": RUNTIME_AI_CONFIG.get("max_tokens") if RUNTIME_AI_CONFIG.get("max_tokens") is not None else 300,
    }


def md5_upper(text):
    return hashlib.md5(text.encode("utf-8")).hexdigest().upper()


def sorted_sign(secret, params):
    source = secret + "".join(f"{key}{params[key]}" for key in sorted(params) if params[key] is not None) + secret
    return md5_upper(source)


def request_json(url, params=None, method="GET", body=None, headers=None, timeout=12):
    headers = headers or {}
    if method == "GET":
        target = f"{url}?{urlencode(params or {})}"
        request = Request(target, headers=headers, method="GET")
    else:
        data = urlencode(body or params or {}).encode("utf-8")
        request = Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded", **headers}, method=method)
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            try:
                return response.status, json.loads(raw)
            except json.JSONDecodeError:
                return response.status, {"raw": raw}
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        return error.code, {"error": raw}
    except URLError as error:
        return 599, {"error": str(error.reason)}


def request_json_body(url, payload, headers=None, timeout=30):
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = Request(url, data=data, headers={"Content-Type": "application/json", **(headers or {})}, method="POST")
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            return response.status, json.loads(raw)
    except HTTPError as error:
        raw = error.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"error": raw}
        return error.code, payload
    except URLError as error:
        return 599, {"error": str(error.reason)}


def credentials_status(platform, shop_id=None):
    cfg = PLATFORMS[platform]
    app_env = cfg["env"][:2]
    token_env = cfg["env"][2]
    token = shop_access_token(platform, shop_id)
    if not shop_id and not token:
        with db_connect() as conn:
            stored = conn.execute("SELECT 1 FROM platform_auth WHERE platform_key=? AND access_token_ciphertext IS NOT NULL AND access_token_ciphertext<>'' LIMIT 1", (platform,)).fetchone()
        token = "stored-shop-token" if stored else ""
    app_missing = [key for key in app_env if not os.environ.get(key)]
    if not token:
        missing = [*app_missing, token_env]
    else:
        missing = app_missing[:]
    public_base = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
    return {
        "platform": platform,
        "name": cfg["name"],
        "ready": not missing,
        "app_ready": not app_missing,
        "app_missing": app_missing,
        "token_ready": bool(token),
        "missing": missing,
        "configured": [key for key in app_env if os.environ.get(key)] + ([f"shop:{shop_id}:token"] if shop_id and token else [token_env] if token else []),
        "docs": cfg["docs"],
        "callback_url": f"{public_base}/api/integrations/{platform}/callback" if public_base else "",
    }


PLATFORM_APP_ENV = {
    "taobao": ("TAOBAO_APP_KEY", "TAOBAO_APP_SECRET"),
    "pdd": ("PDD_CLIENT_ID", "PDD_CLIENT_SECRET"),
    "jd": ("JD_APP_KEY", "JD_APP_SECRET"),
    "douyin": ("DOUDIAN_APP_KEY", "DOUDIAN_APP_SECRET"),
}


def save_platform_config(platform, payload, actor):
    if platform not in PLATFORM_APP_ENV:
        return 404, {"ok": False, "message": "未知平台"}
    app_key_env, secret_env = PLATFORM_APP_ENV[platform]
    app_key = str(payload.get("app_key") or "").strip()
    app_secret = str(payload.get("app_secret") or "").strip()
    public_base = str(payload.get("public_base_url") or "").strip().rstrip("/")
    if any("\n" in value or "\r" in value for value in (app_key, app_secret, public_base)):
        return 422, {"ok": False, "message": "配置内容不能包含换行符"}
    if public_base and not public_base.startswith(("http://", "https://")):
        return 422, {"ok": False, "message": "公网地址必须以 http:// 或 https:// 开头"}
    if not app_key and not os.environ.get(app_key_env):
        return 422, {"ok": False, "message": "请填写 App Key / Client ID"}
    if not app_secret and not os.environ.get(secret_env):
        return 422, {"ok": False, "message": "请填写 App Secret"}
    updates = {key: value for key, value in ((app_key_env, app_key), (secret_env, app_secret), ("PUBLIC_BASE_URL", public_base)) if value}
    if updates:
        save_local_env_values(ROOT / ".env", updates)
    with db_connect() as conn:
        conn.execute("INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)", (actor, "save_platform_config", platform, "更新平台应用配置（密钥已隐藏）", now_text()))
    status = credentials_status(platform)
    return 200, {"ok": True, "platform": platform, "app_ready": status["app_ready"], "callback_url": status["callback_url"], "message": f"{PLATFORMS[platform]['name']}应用配置已保存"}


def require_credentials(platform, shop_id=None):
    status = credentials_status(platform, shop_id)
    if status["ready"]:
        return None
    return {
        "ok": False,
        "stage": "待授权",
        "message": f"{status['name']} 尚未配置真实应用密钥或商家授权 token，不能发起真实平台请求。",
        "required_env": status["missing"],
        "docs": status["docs"],
    }


def classify_message(text):
    if any(word in text for word in ["差评", "投诉", "举报", "平台介入", "12315", "假货", "过敏"]):
        return "高风险", "投诉/差评风险"
    if any(word in text for word in ["退款", "退货", "破损", "错发"]):
        return "高风险", "售后退款"
    if any(word in text for word in ["物流", "快递", "没更新", "什么时候到"]):
        return "中风险", "物流咨询"
    if any(word in text for word in ["发票", "抬头", "开票"]):
        return "低风险", "发票咨询"
    if any(word in text for word in ["尺码", "尺寸", "型号", "怎么用"]):
        return "低风险", "商品咨询"
    return "低风险", "普通咨询"


def local_ai_reply(payload):
    message = payload.get("message", "")
    platform = payload.get("platform", "平台")
    product = payload.get("product", "商品")
    risk_level, category = classify_message(message)
    if category == "物流咨询":
        reply = "您好，已收到您的反馈。我先帮您核实物流节点，如确实长时间未更新，会按平台规则继续跟进处理。给您带来等待不便，非常抱歉。"
    elif category == "售后退款":
        reply = "您好，非常抱歉影响您的体验。建议您先按平台售后入口提交申请，我们会根据订单情况和平台规则尽快核实处理。"
    elif category == "投诉/差评风险":
        reply = "您好，很抱歉这次体验没有达到预期。这个问题我会优先转人工核实，先帮您确认订单和商品情况，再按平台规则给出处理方案。"
    elif category == "发票咨询":
        reply = "您好，可以按平台订单入口提交发票信息。企业抬头请填写完整公司名称和税号，通常会在1到3个工作日内处理。"
    elif category == "商品咨询":
        reply = f"您好，关于{product}的选择建议，我会结合商品参数给您说明。若您提供身高体重或使用场景，我们可以给出更准确建议。"
    else:
        reply = f"您好，您的消息我们已收到，会结合{platform}订单情况尽快为您处理。"
    return {
        "ok": True,
        "provider": "local-rule",
        "model": "规则兜底",
        "risk_level": risk_level,
        "category": category,
        "reply": reply,
        "review_required": risk_level in ["高风险", "中风险"],
        "matched_rules": [item["title"] for item in KNOWLEDGE_BASE if category[:2] in item["content"] or category[:2] in item["title"]],
        "forbidden_hits": [word for word in FORBIDDEN_REPLY_WORDS if word in reply],
    }


def deepseek_ai_reply(payload):
    config = get_ai_config()
    api_key = config["api_key"]
    if not api_key:
        result = local_ai_reply(payload)
        result["message"] = "未配置 DEEPSEEK_API_KEY，已使用本地规则兜底回复。"
        return 200, result

    risk_level, category = classify_message(payload.get("message", ""))
    system_prompt = (
        "你是电商售后客服AI助手。只生成合规、克制、可由客服确认后发送的中文回复。"
        "不得承诺好评返现、删差评、加微信、私下转账、保证退款、保证当天到。"
        "高风险投诉、退款、过敏、假货、平台介入类问题必须建议人工确认。"
    )
    user_prompt = {
        "platform": payload.get("platform", ""),
        "store": payload.get("store", ""),
        "product": payload.get("product", ""),
        "buyer_message": payload.get("message", ""),
        "detected_category": category,
        "detected_risk_level": risk_level,
        "knowledge_base": KNOWLEDGE_BASE,
        "output_requirements": "返回80字以内客服回复，不要解释推理过程。",
    }
    request_payload = {
        "model": config["model"],
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False)},
        ],
        "temperature": config["temperature"],
        "max_tokens": config["max_tokens"],
    }
    code, data = request_json_body(
        config["endpoint"],
        request_payload,
        headers={"Authorization": f"Bearer {api_key}"},
        timeout=30,
    )
    if not 200 <= code < 300:
        fallback = local_ai_reply(payload)
        fallback["provider"] = "local-rule-fallback"
        fallback["deepseek_error"] = data
        return 200, fallback
    reply = data.get("choices", [{}])[0].get("message", {}).get("content", "").strip()
    forbidden_hits = [word for word in FORBIDDEN_REPLY_WORDS if word in reply]
    return 200, {
        "ok": True,
        "provider": "deepseek",
        "model": request_payload["model"],
        "risk_level": risk_level,
        "category": category,
        "reply": reply,
        "review_required": risk_level in ["高风险", "中风险"] or bool(forbidden_hits),
        "matched_rules": [item["title"] for item in KNOWLEDGE_BASE],
        "forbidden_hits": forbidden_hits,
    }


def parse_csv_import(payload):
    import csv
    import io

    text = payload.get("csv", "")
    if not text.strip():
        return 400, {"ok": False, "message": "CSV内容为空"}
    reader = csv.DictReader(io.StringIO(text))
    rows = list(reader)
    required = ["platform", "product", "buyer"]
    missing = [field for field in required if field not in (reader.fieldnames or [])]
    if missing:
        return 422, {"ok": False, "message": "CSV缺少必填字段", "missing": missing}
    normalized = []
    for index, row in enumerate(rows, start=1):
        normalized.append(
            {
                "id": row.get("id") or f"IMP-{int(time.time())}-{index}",
                "platform": row.get("platform", "未知平台"),
                "product": row.get("product", "未命名商品"),
                "buyer": row.get("buyer", "脱敏买家"),
                "status": row.get("status", "已签收"),
                "invite": row.get("invite", "待生成"),
                "amount": float(row.get("amount") or 0),
            }
        )
    return 200, {"ok": True, "rows": normalized, "count": len(normalized)}


def taobao_orders(payload):
    token = shop_access_token("taobao", payload.get("shop_id"))
    missing = require_credentials("taobao", payload.get("shop_id"))
    if missing:
        return 200, missing

    params = {
        "method": payload.get("method", "taobao.open.trades.sold.get"),
        "app_key": os.environ["TAOBAO_APP_KEY"],
        "session": token,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "format": "json",
        "v": "2.0",
        "sign_method": "md5",
        "fields": payload.get("fields", "tid,status,payment,created,modified,buyer_nick,buyer_open_uid,orders"),
        "page_no": str(payload.get("page_no", 1)),
        "page_size": str(payload.get("page_size", 20)),
    }
    if payload.get("start_created"):
        params["start_created"] = payload["start_created"]
    if payload.get("end_created"):
        params["end_created"] = payload["end_created"]
    params["sign"] = sorted_sign(os.environ["TAOBAO_APP_SECRET"], params)
    code, data = request_json(os.environ.get("TAOBAO_ENDPOINT", PLATFORMS["taobao"]["default_endpoint"]), params=params)
    return code, {"ok": 200 <= code < 300, "platform": "taobao", "request_method": params["method"], "data": data}


def pdd_orders(payload):
    token = shop_access_token("pdd", payload.get("shop_id"))
    missing = require_credentials("pdd", payload.get("shop_id"))
    if missing:
        return 200, missing

    params = {
        "type": payload.get("type", "pdd.order.number.list.increment.get"),
        "client_id": os.environ["PDD_CLIENT_ID"],
        "access_token": token,
        "timestamp": str(int(time.time())),
        "data_type": "JSON",
        "version": "V1",
        "start_updated_at": str(payload.get("start_updated_at", int(time.time()) - 3600)),
        "end_updated_at": str(payload.get("end_updated_at", int(time.time()))),
        "page_size": str(payload.get("page_size", 20)),
        "page": str(payload.get("page", 1)),
    }
    params["sign"] = sorted_sign(os.environ["PDD_CLIENT_SECRET"], params)
    code, data = request_json(os.environ.get("PDD_ENDPOINT", PLATFORMS["pdd"]["default_endpoint"]), body=params, method="POST")
    return code, {"ok": 200 <= code < 300, "platform": "pdd", "request_method": params["type"], "data": data}


def jd_orders(payload):
    token = shop_access_token("jd", payload.get("shop_id"))
    missing = require_credentials("jd", payload.get("shop_id"))
    if missing:
        return 200, missing

    biz = {
        "start_date": payload.get("start_date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        "end_date": payload.get("end_date", datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        "page": str(payload.get("page", 1)),
        "page_size": str(payload.get("page_size", 20)),
    }
    params = {
        "method": payload.get("method", "jingdong.pop.order.search"),
        "app_key": os.environ["JD_APP_KEY"],
        "access_token": token,
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "format": "json",
        "v": "2.0",
        "sign_method": "md5",
        "360buy_param_json": json.dumps(biz, ensure_ascii=False, separators=(",", ":")),
    }
    params["sign"] = sorted_sign(os.environ["JD_APP_SECRET"], params)
    code, data = request_json(os.environ.get("JD_ENDPOINT", PLATFORMS["jd"]["default_endpoint"]), body=params, method="POST")
    return code, {"ok": 200 <= code < 300, "platform": "jd", "request_method": params["method"], "data": data}


def douyin_orders(payload):
    token = shop_access_token("douyin", payload.get("shop_id"))
    missing = require_credentials("douyin", payload.get("shop_id"))
    if missing:
        return 200, missing

    # 抖店开放平台签名规则和网关版本会随应用类型变化，先把真实请求参数集中在这里。
    # 拿到应用后，应以开放平台“签名生成工具/API调试工具”的结果校验此处签名。
    param_json = json.dumps(
        {
            "page": payload.get("page", 0),
            "size": payload.get("size", 20),
            "create_time_start": payload.get("create_time_start", int(time.time()) - 86400),
            "create_time_end": payload.get("create_time_end", int(time.time())),
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )
    params = {
        "app_key": os.environ["DOUDIAN_APP_KEY"],
        "access_token": token,
        "timestamp": str(int(time.time())),
        "method": payload.get("method", "/order/searchList"),
        "param_json": param_json,
        "v": "2",
    }
    source = os.environ["DOUDIAN_APP_SECRET"] + "".join(f"{key}{params[key]}" for key in sorted(params)) + os.environ["DOUDIAN_APP_SECRET"]
    params["sign"] = hmac.new(os.environ["DOUDIAN_APP_SECRET"].encode("utf-8"), source.encode("utf-8"), hashlib.sha256).hexdigest()
    endpoint = os.environ.get("DOUDIAN_ENDPOINT", PLATFORMS["douyin"]["default_endpoint"])
    code, data = request_json(f"{endpoint}/order/searchList", body=params, method="POST")
    return code, {
        "ok": 200 <= code < 300,
        "platform": "douyin",
        "request_method": "/order/searchList",
        "warning": "抖店签名需用官方调试工具二次校验后再生产使用。",
        "data": data,
    }


ORDER_HANDLERS = {
    "taobao": taobao_orders,
    "pdd": pdd_orders,
    "douyin": douyin_orders,
    "jd": jd_orders,
}


class IntegrationHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_GET(self):
        raw_path = urlparse(self.path).path
        if raw_path == APP_PATH_PREFIX:
            self.send_response(308)
            self.send_header("Location", APP_PATH_PREFIX + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if redirect_public_entry(self, raw_path):
            return
        self.path = strip_app_path_prefix(self.path)
        if voc_api.dispatch(self):
            return
        if pilot_api.dispatch(self):
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/uploads/"):
            user = pilot_api.current_user(self)
            if not user:
                pilot_api.json_response(self, 401, {"ok": False, "message": "请先登录后查看授权素材"})
            elif user.get("must_change_password"):
                pilot_api.json_response(self, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"})
            elif not user_can_access_upload(user, path):
                pilot_api.json_response(self, 403, {"ok": False, "message": "无权查看该店铺素材"})
            else:
                serve_upload(self, path)
            return
        if not path.startswith("/api/") and path not in PUBLIC_STATIC_PATHS:
            pilot_api.json_response(self, 404, {"ok": False, "message": "资源不存在"})
            return
        is_oauth_callback = path.startswith("/api/integrations/") and path.endswith("/callback")
        if path.startswith("/api/") and not is_oauth_callback:
            request_user = pilot_api.current_user(self)
            if not request_user:
                pilot_api.json_response(self, 401, {"ok": False, "message": "请先登录"})
                return
            if request_user.get("must_change_password"):
                pilot_api.json_response(self, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"})
                return
        if path == "/api/integrations/status":
            if pilot_api.current_user(self)["role"] != "admin":
                json_response(self, 403, {"ok": False, "message": "仅技术经理可以查看平台应用配置"})
                return
            json_response(self, 200, {"ok": True, "platforms": [credentials_status(key) for key in PLATFORMS]})
            return
        if path == "/api/shops":
            json_response(self, 200, {"ok": True, "shops": list_shops(pilot_api.current_user(self))})
            return
        if path == "/api/shops/authorizations":
            user = pilot_api.current_user(self)
            platforms = pilot_api.allowed_platforms(user)
            shops = pilot_api.allowed_shops(user)
            items = list_authorizations()
            if platforms:
                items = [item for item in items if item["platform"] in platforms]
            if shops:
                items = [item for item in items if item["shop"] in shops]
            summary, reminders = authorization_summary(items)
            json_response(self, 200, {"ok": True, "authorizations": items, "summary": summary, "reminders": reminders})
            return
        if path == "/api/sync/jobs":
            user = pilot_api.current_user(self)
            jobs = list_sync_jobs()
            allowed_platforms = pilot_api.allowed_platforms(user)
            allowed_shops = pilot_api.allowed_shops(user)
            if allowed_platforms:
                jobs = [job for job in jobs if job.get("platform_key") in allowed_platforms or PLATFORMS.get(job.get("platform_key"), {}).get("name") in allowed_platforms]
            if allowed_shops:
                jobs = [job for job in jobs if not job.get("shop_name") or job.get("shop_name") in allowed_shops]
            json_response(self, 200, {"ok": True, "jobs": jobs})
            return
        if path == "/api/growth/snapshot":
            json_response(self, 200, {"ok": True, **pilot_api.snapshot(pilot_api.current_user(self))})
            return
        if path == "/api/growth/invitation":
            token = (parse_qs(parsed.query).get("token") or [""])[0]
            invitation, error = pilot_api.invitation_detail(token, mark_open=True)
            json_response(self, 200 if invitation else 404, {"ok": bool(invitation), "invitation": invitation, "message": error})
            return
        if path == "/api/demo/sample-messages":
            json_response(self, 200, {"ok": True, "messages": SAMPLE_MESSAGES, "knowledge_base": KNOWLEDGE_BASE})
            return
        if path == "/api/ai/status":
            config = get_ai_config()
            json_response(
                self,
                200,
                {
                    "ok": True,
                    "provider": "DeepSeek",
                    "model": config["model"],
                    "endpoint": config["endpoint"],
                    "ready": bool(config["api_key"]),
                    "secret_source": "runtime" if RUNTIME_AI_CONFIG.get("api_key") else "env" if os.environ.get("DEEPSEEK_API_KEY") else "empty",
                    "fallback": "未配置 DEEPSEEK_API_KEY 时使用本地规则兜底。",
                },
            )
            return
        if path.startswith("/api/integrations/") and path.endswith("/callback"):
            platform = path.split("/")[3]
            code, payload = handle_platform_callback(platform, parse_qs(parsed.query))
            oauth_callback_response(self, code, payload)
            return
        if path.startswith("/api/integrations/") and path.endswith("/docs"):
            if pilot_api.current_user(self)["role"] != "admin":
                json_response(self, 403, {"ok": False, "message": "仅技术经理可以查看平台接入配置"})
                return
            platform = path.split("/")[3]
            if platform not in PLATFORMS:
                json_response(self, 404, {"ok": False, "message": "未知平台"})
                return
            json_response(self, 200, {"ok": True, **credentials_status(platform)})
            return
        super().do_GET()

    def do_HEAD(self):
        raw_path = urlparse(self.path).path
        if raw_path == APP_PATH_PREFIX:
            self.send_response(308)
            self.send_header("Location", APP_PATH_PREFIX + "/")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if redirect_public_entry(self, raw_path):
            return
        self.path = strip_app_path_prefix(self.path)
        path = urlparse(self.path).path
        if path.startswith("/uploads/"):
            user = pilot_api.current_user(self)
            if not user:
                pilot_api.json_response(self, 401, {"ok": False, "message": "请先登录后查看授权素材"})
            elif user.get("must_change_password"):
                pilot_api.json_response(self, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"})
            elif not user_can_access_upload(user, path):
                pilot_api.json_response(self, 403, {"ok": False, "message": "无权查看该店铺素材"})
            else:
                serve_upload(self, path, head_only=True)
            return
        if path not in PUBLIC_STATIC_PATHS:
            pilot_api.json_response(self, 404, {"ok": False, "message": "资源不存在"})
            return
        super().do_HEAD()

    def do_POST(self):
        if voc_api.dispatch(self):
            return
        if pilot_api.dispatch(self):
            return
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            request_user = pilot_api.current_user(self)
            if not request_user:
                pilot_api.json_response(self, 401, {"ok": False, "message": "请先登录"})
                return
            if request_user.get("must_change_password"):
                pilot_api.json_response(self, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"})
                return
        parts = path.strip("/").split("/")
        user = pilot_api.current_user(self)
        role = user["role"]
        if path == "/api/shops":
            if role == "viewer":
                json_response(self, 403, {"ok": False, "message": "只读账号不能新增店铺"})
                return
            try:
                body = read_json(self)
                code, payload = create_shop({**body, "actor": user["display_name"]}, user)
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/shops/bulk":
            if role != "admin":
                json_response(self, 403, {"ok": False, "message": "仅技术经理可批量导入店铺"})
                return
            try:
                body = read_json(self)
                code, payload = bulk_create_shops({**body, "actor": user["display_name"]}, user)
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 3 and parts[:2] == ["api", "shops"]:
            shop_id = int(parts[2])
            if role not in {"admin", "supervisor"} or not user_can_access_shop(user, shop_id):
                json_response(self, 403, {"ok": False, "message": "无权管理该店铺"})
                return
            try:
                code, payload = update_shop(shop_id, read_json(self), user["display_name"])
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/ai/config":
            if role != "admin":
                json_response(self, 403, {"ok": False, "message": "仅技术经理可以配置AI服务"})
                return
            try:
                payload = read_json(self)
                if payload.get("api_key"):
                    RUNTIME_AI_CONFIG["api_key"] = str(payload["api_key"]).strip()
                if payload.get("model"):
                    RUNTIME_AI_CONFIG["model"] = str(payload["model"]).strip()
                if payload.get("endpoint"):
                    RUNTIME_AI_CONFIG["endpoint"] = str(payload["endpoint"]).strip()
                if "temperature" in payload:
                    RUNTIME_AI_CONFIG["temperature"] = float(payload["temperature"])
                if "max_tokens" in payload:
                    RUNTIME_AI_CONFIG["max_tokens"] = int(payload["max_tokens"])
                config = get_ai_config()
                json_response(
                    self,
                    200,
                    {
                        "ok": True,
                        "provider": "DeepSeek",
                        "model": config["model"],
                        "endpoint": config["endpoint"],
                        "ready": bool(config["api_key"]),
                        "api_key_saved": bool(RUNTIME_AI_CONFIG.get("api_key")),
                        "message": "模型配置已写入本地服务内存，API Key不会回显。",
                    },
                )
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "config":
            if role != "admin":
                json_response(self, 403, {"ok": False, "message": "仅技术经理可以配置平台应用"})
                return
            try:
                code, payload = save_platform_config(parts[2], read_json(self), user["display_name"])
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": "平台配置保存失败，请检查服务日志"})
            return
        if path == "/api/ai/reply":
            if role not in OPERATING_ROLES:
                json_response(self, 403, {"ok": False, "message": "当前岗位无权生成AI回复"})
                return
            try:
                code, payload = deepseek_ai_reply(read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/imports/csv":
            if role not in SYNC_ROLES:
                json_response(self, 403, {"ok": False, "message": "当前岗位无权导入数据"})
                return
            try:
                code, payload = parse_csv_import(read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/growth/invitations":
            if role not in SYNC_ROLES:
                json_response(self, 403, {"ok": False, "message": "当前岗位无权创建反馈邀请"})
                return
            try:
                code, payload = pilot_api.create_invitation(user, read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/growth/feedback":
            try:
                code, payload = pilot_api.submit_feedback(read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:3] == ["api", "growth", "tasks"]:
            if role not in OPERATING_ROLES:
                json_response(self, 403, {"ok": False, "message": "当前岗位无权处理任务"})
                return
            try:
                code, payload = pilot_api.update_task(user, int(parts[3]), read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "account-auth-url":
            platform = parts[2]
            try:
                if role == "viewer":
                    json_response(self, 403, {"ok": False, "message": "只读账号不能新增平台授权"})
                    return
                body = read_json(self)
                code, payload = build_account_auth_url(platform, body, self.headers.get("Host", "127.0.0.1:4174"), user)
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "auth-url":
            platform = parts[2]
            try:
                body = read_json(self)
                shop_id = int(body.get("shop_id") or 0)
                if role == "viewer" or not user_can_access_platform_shop(user, platform, shop_id):
                    json_response(self, 403, {"ok": False, "message": "无权发起该店铺授权"})
                    return
                code, payload = build_auth_url(platform, {**body, "actor": user["display_name"]}, self.headers.get("Host", "127.0.0.1:4174"))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "manual-token":
            platform = parts[2]
            if role != "admin":
                json_response(self, 403, {"ok": False, "message": "仅技术经理可录入平台Token"})
                return
            try:
                body = read_json(self)
                code, payload = save_shop_token(platform, body, user["display_name"])
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "refresh-token":
            platform = parts[2]
            try:
                body = read_json(self)
                shop_id = int(body.get("shop_id") or 0)
                if role == "viewer" or not user_can_access_platform_shop(user, platform, shop_id):
                    json_response(self, 403, {"ok": False, "message": "无权刷新该店铺授权"})
                    return
                code, payload = refresh_platform_token(platform, {**body, "actor": user["display_name"]})
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "sync"] and parts[3] == "orders":
            platform = parts[2]
            try:
                body = read_json(self)
                shop_id = int(body.get("shop_id") or 0)
                if role not in SYNC_ROLES:
                    json_response(self, 403, {"ok": False, "message": "当前岗位无权发起平台同步"})
                    return
                if not shop_id:
                    json_response(self, 422, {"ok": False, "message": "必须指定同步店铺"})
                    return
                if not user_can_access_platform_shop(user, platform, shop_id):
                    json_response(self, 403, {"ok": False, "message": "无权同步该平台店铺"})
                    return
                code, payload = create_sync_job(platform, body)
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "sync"] and parts[3] == "mock":
            platform = parts[2]
            try:
                if role not in SYNC_ROLES:
                    json_response(self, 403, {"ok": False, "message": "当前岗位无权发起模拟联调"})
                    return
                code, payload = mock_sync_job(platform, read_json(self), user)
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": f"模拟联调失败：{error}"})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "orders":
            platform = parts[2]
            if platform not in ORDER_HANDLERS:
                json_response(self, 404, {"ok": False, "message": "未知平台"})
                return
            try:
                body = read_json(self)
                shop_id = int(body.get("shop_id") or 0)
                if role not in SYNC_ROLES:
                    json_response(self, 403, {"ok": False, "message": "当前岗位无权读取平台订单"})
                    return
                if not shop_id:
                    json_response(self, 422, {"ok": False, "message": "必须指定读取店铺"})
                    return
                if not user_can_access_platform_shop(user, platform, shop_id):
                    json_response(self, 403, {"ok": False, "message": "无权读取该平台店铺"})
                    return
                code, payload = ORDER_HANDLERS[platform](body)
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        json_response(self, 404, {"ok": False, "message": "未找到接口"})


def main():
    load_dotenv()
    init_db()
    pilot_api.init_db()
    voc_api.init_db()
    if os.environ.get("TOKEN_AUTO_REFRESH", "true").lower() not in {"0", "false", "no"}:
        threading.Thread(target=token_refresh_worker, name="token-refresh", daemon=True).start()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "4174"))
    server = ThreadingHTTPServer((host, port), IntegrationHandler)
    print(f"评链通本地服务已启动：http://{host}:{port}")
    print("接口状态：http://127.0.0.1:%s/api/integrations/status" % port)
    server.serve_forever()


if __name__ == "__main__":
    main()
