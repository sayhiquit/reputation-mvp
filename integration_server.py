import hashlib
import hmac
import json
import os
import sqlite3
import time
from datetime import datetime
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "reputation_mvp.db"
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
        "client_param": "client_id",
        "scopes": "订单/退款/评价/客服消息",
    },
    "pdd": {
        "app_key_env": "PDD_CLIENT_ID",
        "secret_env": "PDD_CLIENT_SECRET",
        "token_env": "PDD_ACCESS_TOKEN",
        "auth_base": os.environ.get("PDD_AUTH_URL", "https://mms.pinduoduo.com/open.html"),
        "client_param": "client_id",
        "scopes": "订单/售后/评价/客服消息",
    },
    "douyin": {
        "app_key_env": "DOUDIAN_APP_KEY",
        "secret_env": "DOUDIAN_APP_SECRET",
        "token_env": "DOUDIAN_ACCESS_TOKEN",
        "auth_base": os.environ.get("DOUDIAN_AUTH_URL", "https://op.jinritemai.com/oauth2/authorize"),
        "client_param": "app_key",
        "scopes": "订单/售后/评价/飞鸽消息",
    },
    "jd": {
        "app_key_env": "JD_APP_KEY",
        "secret_env": "JD_APP_SECRET",
        "token_env": "JD_ACCESS_TOKEN",
        "auth_base": os.environ.get("JD_AUTH_URL", "https://open-oauth.jd.com/oauth2/to_login"),
        "client_param": "app_key",
        "scopes": "订单/售后/评价/咚咚消息",
    },
}

PLATFORM_NAME_TO_KEY = {value["name"]: key for key, value in PLATFORMS.items()}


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


def db_connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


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

            CREATE TABLE IF NOT EXISTS operation_logs (
              id INTEGER PRIMARY KEY AUTOINCREMENT,
              actor TEXT NOT NULL,
              action TEXT NOT NULL,
              target TEXT NOT NULL,
              detail TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            """
        )
        row = conn.execute("SELECT COUNT(*) AS total FROM shops").fetchone()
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


def token_preview(token):
    if not token:
        return ""
    if len(token) <= 8:
        return "*" * len(token)
    return f"{token[:4]}...{token[-4:]}"


def platform_runtime_status(platform):
    auth_cfg = PLATFORM_AUTH[platform]
    app_key = os.environ.get(auth_cfg["app_key_env"], "")
    app_secret = os.environ.get(auth_cfg["secret_env"], "")
    token = os.environ.get(auth_cfg["token_env"], "")
    missing_config = [key for key in [auth_cfg["app_key_env"], auth_cfg["secret_env"]] if not os.environ.get(key)]
    return {
        "platform": platform,
        "name": PLATFORMS[platform]["name"],
        "app_configured": bool(app_key and app_secret),
        "token_ready": bool(token),
        "missing_config": missing_config,
        "token_env": auth_cfg["token_env"],
        "token_preview": token_preview(token),
    }


def effective_auth_status(auth_row):
    runtime = platform_runtime_status(auth_row["platform_key"])
    if runtime["app_configured"] and runtime["token_ready"]:
        return "已授权", "环境变量已有应用密钥和授权 token，可发起真实接口请求"
    if not runtime["app_configured"]:
        return "待配置", f"缺少开放平台应用密钥：{', '.join(runtime['missing_config'])}"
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
                "scopes": row["scopes"],
                "issue": issue,
                "last_checked_at": row["last_checked_at"] or "未检查",
                "updated_at": row["updated_at"],
            }
        )
    return authorizations


def list_shops():
    with db_connect() as conn:
        rows = conn.execute("SELECT * FROM shops ORDER BY id").fetchall()
    return [dict(row) for row in rows]


def create_shop(payload):
    shop_name = str(payload.get("shop_name") or "").strip()
    platform_key = str(payload.get("platform_key") or "").strip()
    owner = str(payload.get("owner") or "未分配运营").strip()
    supervisor = str(payload.get("supervisor") or "未分配主管").strip()
    team = str(payload.get("team") or "未分组").strip()
    if not shop_name:
        return 422, {"ok": False, "message": "shop_name不能为空"}
    if platform_key not in PLATFORMS:
        return 422, {"ok": False, "message": "platform_key不正确", "allowed": list(PLATFORMS)}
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
        return 200, {"ok": True, "shop_id": shop_id, "message": "店铺已创建，等待官方授权"}
    except sqlite3.IntegrityError:
        return 409, {"ok": False, "message": "店铺名称已存在"}


def build_auth_url(platform, payload, host_header):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    runtime = platform_runtime_status(platform)
    auth_cfg = PLATFORM_AUTH[platform]
    shop_id = payload.get("shop_id")
    redirect_uri = payload.get("redirect_uri") or f"http://{host_header}/api/integrations/{platform}/callback"
    state_value = payload.get("state") or f"shop:{shop_id or 'unknown'}:{int(time.time())}"
    created_at = now_text()

    with db_connect() as conn:
        conn.execute(
            """
            INSERT INTO sync_jobs(platform_key, shop_id, job_type, status, message, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (platform, shop_id, "auth_url", "created" if runtime["app_configured"] else "pending_config", "生成官方授权链接" if runtime["app_configured"] else "缺少开放平台应用密钥，暂不能生成真实授权链接", created_at),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (payload.get("actor") or "admin", "create_auth_url", platform, f"shop_id={shop_id or 'unknown'}", created_at),
        )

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


def handle_platform_callback(platform, query):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    code = (query.get("code") or query.get("auth_code") or [""])[0]
    state_value = (query.get("state") or [""])[0]
    created_at = now_text()
    status = "callback_received" if code else "callback_missing_code"
    with db_connect() as conn:
        conn.execute(
            """
            INSERT INTO sync_jobs(platform_key, job_type, status, message, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (platform, "oauth_callback", status, "收到授权回调，待用code换取token" if code else "授权回调缺少code", created_at),
        )
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            ("platform", "oauth_callback", platform, f"state={state_value}; code_received={bool(code)}", created_at),
        )
    return 200, {
        "ok": bool(code),
        "platform": platform,
        "name": PLATFORMS[platform]["name"],
        "stage": "callback_received" if code else "missing_code",
        "message": "已收到授权code；下一步需要按平台规则换取access_token并加密保存" if code else "没有收到授权code，请检查平台授权是否成功",
        "state": state_value,
        "code_received": bool(code),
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


def create_sync_job(platform, payload):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    missing = require_credentials(platform)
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


def refresh_platform_token(platform, payload):
    if platform not in PLATFORMS:
        return 404, {"ok": False, "message": "未知平台"}
    runtime = platform_runtime_status(platform)
    created_at = now_text()
    status = "blocked" if not runtime["app_configured"] else "manual_required"
    message = "缺少应用密钥，不能刷新token" if not runtime["app_configured"] else "已具备应用密钥，但仍需按平台规则使用refresh_token换取新token"
    with db_connect() as conn:
        conn.execute(
            "INSERT INTO operation_logs(actor, action, target, detail, created_at) VALUES (?, ?, ?, ?, ?)",
            (payload.get("actor") or "admin", "refresh_token", platform, message, created_at),
        )
    return 200, {
        "ok": False,
        "stage": status,
        "platform": platform,
        "message": message,
        "token_ready": runtime["token_ready"],
        "required_env": runtime["missing_config"],
    }


def json_response(handler, status, payload):
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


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


def credentials_status(platform):
    cfg = PLATFORMS[platform]
    missing = [key for key in cfg["env"] if not os.environ.get(key)]
    return {
        "platform": platform,
        "name": cfg["name"],
        "ready": not missing,
        "missing": missing,
        "configured": [key for key in cfg["env"] if os.environ.get(key)],
        "docs": cfg["docs"],
    }


def require_credentials(platform):
    status = credentials_status(platform)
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
    missing = require_credentials("taobao")
    if missing:
        return 200, missing

    params = {
        "method": payload.get("method", "taobao.open.trades.sold.get"),
        "app_key": os.environ["TAOBAO_APP_KEY"],
        "session": os.environ["TAOBAO_SESSION"],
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
    missing = require_credentials("pdd")
    if missing:
        return 200, missing

    params = {
        "type": payload.get("type", "pdd.order.number.list.increment.get"),
        "client_id": os.environ["PDD_CLIENT_ID"],
        "access_token": os.environ["PDD_ACCESS_TOKEN"],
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
    missing = require_credentials("jd")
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
        "access_token": os.environ["JD_ACCESS_TOKEN"],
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
    missing = require_credentials("douyin")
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
        "access_token": os.environ["DOUDIAN_ACCESS_TOKEN"],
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
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/integrations/status":
            json_response(self, 200, {"ok": True, "platforms": [credentials_status(key) for key in PLATFORMS]})
            return
        if path == "/api/shops":
            json_response(self, 200, {"ok": True, "shops": list_shops()})
            return
        if path == "/api/shops/authorizations":
            json_response(self, 200, {"ok": True, "authorizations": list_authorizations()})
            return
        if path == "/api/sync/jobs":
            json_response(self, 200, {"ok": True, "jobs": list_sync_jobs()})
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
            json_response(self, code, payload)
            return
        if path.startswith("/api/integrations/") and path.endswith("/docs"):
            platform = path.split("/")[3]
            if platform not in PLATFORMS:
                json_response(self, 404, {"ok": False, "message": "未知平台"})
                return
            json_response(self, 200, {"ok": True, **credentials_status(platform)})
            return
        super().do_GET()

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        parts = path.strip("/").split("/")
        if path == "/api/shops":
            try:
                code, payload = create_shop(read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/ai/config":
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
        if path == "/api/ai/reply":
            try:
                code, payload = deepseek_ai_reply(read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if path == "/api/imports/csv":
            try:
                code, payload = parse_csv_import(read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "auth-url":
            platform = parts[2]
            try:
                code, payload = build_auth_url(platform, read_json(self), self.headers.get("Host", "127.0.0.1:4174"))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "refresh-token":
            platform = parts[2]
            try:
                code, payload = refresh_platform_token(platform, read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "sync"] and parts[3] == "orders":
            platform = parts[2]
            try:
                code, payload = create_sync_job(platform, read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        if len(parts) == 4 and parts[:2] == ["api", "integrations"] and parts[3] == "orders":
            platform = parts[2]
            if platform not in ORDER_HANDLERS:
                json_response(self, 404, {"ok": False, "message": "未知平台"})
                return
            try:
                code, payload = ORDER_HANDLERS[platform](read_json(self))
                json_response(self, code, payload)
            except Exception as error:
                json_response(self, 500, {"ok": False, "message": str(error)})
            return
        json_response(self, 404, {"ok": False, "message": "未找到接口"})


def main():
    load_dotenv()
    init_db()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "4174"))
    server = ThreadingHTTPServer((host, port), IntegrationHandler)
    print(f"评链通本地服务已启动：http://{host}:{port}")
    print("接口状态：http://127.0.0.1:%s/api/integrations/status" % port)
    server.serve_forever()


if __name__ == "__main__":
    main()
