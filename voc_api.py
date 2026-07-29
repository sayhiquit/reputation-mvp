import csv
import io
import json
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from urllib.parse import urlparse

import pilot_api
import ai_service


PLATFORMS = {"淘宝", "拼多多", "京东", "抖店"}
CATEGORY_RULES = {
    "质量问题": ["质量", "坏了", "漏液", "破损", "开裂", "掉色", "瑕疵", "假货"],
    "使用体验": ["刺激", "过敏", "难用", "不好用", "味道", "气味", "效果差"],
    "物流包装": ["物流", "快递", "包装", "发货慢", "没收到", "压坏"],
    "描述不符": ["不符", "色差", "与图片", "虚假", "夸大", "不是一样"],
    "尺码规格": ["尺码", "偏大", "偏小", "尺寸", "规格"],
    "客服服务": ["客服", "态度", "不回复", "没人管", "推诿"],
    "售后退款": ["退款", "退货", "售后", "不处理", "拒绝"],
}
SEVERE_WORDS = ["投诉", "举报", "12315", "假货", "过敏", "受伤", "平台介入", "欺诈"]
REVIEW_HEADER_ALIASES = {"平台": "platform", "店铺": "shop_name", "店铺名称": "shop_name", "评价ID": "review_id", "评价编号": "review_id", "订单号": "order_id", "买家": "buyer_mask", "买家昵称": "buyer_mask", "商品": "product_name", "商品名称": "product_name", "规格": "sku_name", "SKU": "sku_name", "评分": "score", "评价内容": "content", "内容": "content", "图片数": "media_count", "评价时间": "reviewed_at"}
SALE_HEADER_ALIASES = {"平台": "platform", "店铺": "shop_name", "店铺名称": "shop_name", "售后单号": "after_sale_id", "售后编号": "after_sale_id", "订单号": "order_id", "买家": "buyer_mask", "买家昵称": "buyer_mask", "商品": "product_name", "商品名称": "product_name", "售后类型": "after_sale_type", "原因": "reason", "售后原因": "reason", "金额": "amount", "状态": "status", "申请时间": "applied_at"}


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def data_health(reviews, after_sales, batches, current_time=None, visible_platforms=None):
    current_time = current_time or datetime.now()
    platforms_in_scope = visible_platforms if visible_platforms is not None else PLATFORMS
    sources = {platform: {"reviews": [], "after_sales": []} for platform in sorted(platforms_in_scope)}
    for item in reviews:
        sources.setdefault(item["platform"], {"reviews": [], "after_sales": []})["reviews"].append(item)
    for item in after_sales:
        sources.setdefault(item["platform"], {"reviews": [], "after_sales": []})["after_sales"].append(item)

    platforms = []
    for platform, rows in sources.items():
        all_rows = rows["reviews"] + rows["after_sales"]
        latest_text = max((item.get("created_at") or "" for item in all_rows), default="")
        age_hours = None
        if latest_text:
            try:
                age_hours = max(0, int((current_time - datetime.strptime(latest_text, "%Y-%m-%d %H:%M:%S")).total_seconds() // 3600))
            except ValueError:
                latest_text = ""
        if age_hours is None:
            status, issue = "无数据", "尚未接入该平台评价或售后数据"
        elif age_hours <= 24:
            status, issue = "正常", "最近24小时内有新数据"
        elif age_hours <= 72:
            status, issue = "待更新", "超过24小时没有新数据"
        else:
            status, issue = "已断更", "超过72小时没有新数据"
        platforms.append({
            "platform": platform,
            "status": status,
            "issue": issue,
            "latest_ingested_at": latest_text or None,
            "age_hours": age_hours,
            "review_count": len(rows["reviews"]),
            "after_sale_count": len(rows["after_sales"]),
        })

    recent = batches[:10]
    total = sum(int(item.get("total") or 0) for item in recent)
    success = sum(int(item.get("success") or 0) for item in recent)
    skipped = sum(int(item.get("skipped") or 0) for item in recent)
    failed = sum(int(item.get("failed") or 0) for item in recent)
    quality = {
        "last_import_at": batches[0]["created_at"] if batches else None,
        "recent_batches": len(recent),
        "total": total,
        "success": success,
        "skipped": skipped,
        "failed": failed,
        "success_rate": round(success * 100 / total, 1) if total else None,
    }
    return {
        "platforms": platforms,
        "stale_count": sum(item["status"] in {"待更新", "已断更", "无数据"} for item in platforms),
        "quality": quality,
    }


def normalize_csv_headers(text, aliases):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return text
    rows[0] = [aliases.get(cell.strip(), cell.strip()) for cell in rows[0]]
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerows(rows)
    return output.getvalue()


def init_db():
    with pilot_api.connect() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS import_batches (
              id INTEGER PRIMARY KEY AUTOINCREMENT, data_type TEXT NOT NULL,
              file_name TEXT NOT NULL, total INTEGER NOT NULL, success INTEGER NOT NULL,
              skipped INTEGER NOT NULL, failed INTEGER NOT NULL, imported_by TEXT NOT NULL,
              created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS platform_reviews (
              id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, shop_name TEXT NOT NULL,
              review_id TEXT NOT NULL, order_id TEXT, buyer_mask TEXT NOT NULL,
              product_name TEXT NOT NULL, sku_name TEXT, score INTEGER NOT NULL,
              content TEXT NOT NULL, media_count INTEGER NOT NULL DEFAULT 0,
              reviewed_at TEXT NOT NULL, reply_status TEXT NOT NULL DEFAULT '待回复',
              merchant_reply TEXT, reply_suggestion TEXT, sentiment TEXT NOT NULL,
              category TEXT NOT NULL, risk_level TEXT NOT NULL, source_batch_id INTEGER,
              created_at TEXT NOT NULL,
              UNIQUE(platform, shop_name, review_id)
            );
            CREATE TABLE IF NOT EXISTS after_sale_records (
              id INTEGER PRIMARY KEY AUTOINCREMENT, platform TEXT NOT NULL, shop_name TEXT NOT NULL,
              after_sale_id TEXT NOT NULL, order_id TEXT NOT NULL, buyer_mask TEXT NOT NULL,
              product_name TEXT NOT NULL, after_sale_type TEXT NOT NULL, reason TEXT NOT NULL,
              amount REAL NOT NULL DEFAULT 0, status TEXT NOT NULL, applied_at TEXT NOT NULL,
              category TEXT NOT NULL, risk_level TEXT NOT NULL, source_batch_id INTEGER,
              created_at TEXT NOT NULL,
              UNIQUE(platform, shop_name, after_sale_id)
            );
            CREATE TABLE IF NOT EXISTS risk_cases (
              id INTEGER PRIMARY KEY AUTOINCREMENT, source_type TEXT NOT NULL, source_id INTEGER NOT NULL,
              platform TEXT NOT NULL, shop_name TEXT NOT NULL, product_name TEXT NOT NULL,
              title TEXT NOT NULL, category TEXT NOT NULL, risk_level TEXT NOT NULL,
              priority TEXT NOT NULL, status TEXT NOT NULL, owner TEXT NOT NULL,
              due_at TEXT NOT NULL, suggestion TEXT NOT NULL, resolution_note TEXT,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
              UNIQUE(source_type, source_id)
            );
            CREATE TABLE IF NOT EXISTS risk_case_logs (
              id INTEGER PRIMARY KEY AUTOINCREMENT, case_id INTEGER NOT NULL,
              actor TEXT NOT NULL, action TEXT NOT NULL, note TEXT NOT NULL,
              created_at TEXT NOT NULL, FOREIGN KEY(case_id) REFERENCES risk_cases(id)
            );
            CREATE TABLE IF NOT EXISTS ai_analysis_runs (
              id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT NOT NULL, model TEXT NOT NULL,
              sample_count INTEGER NOT NULL, result_json TEXT NOT NULL,
              created_by TEXT NOT NULL, created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS risk_rules (
              id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL UNIQUE,
              category TEXT NOT NULL, keywords_json TEXT NOT NULL, severity TEXT NOT NULL,
              owner TEXT NOT NULL, sla_hours INTEGER NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
              created_at TEXT NOT NULL, updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS account_distribution_batches (
              id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
              created_by INTEGER NOT NULL, account_count INTEGER NOT NULL,
              created_at TEXT NOT NULL
            );
            """
        )
        pilot_api.add_column(conn, "platform_reviews", "reply_provider TEXT")
        pilot_api.add_column(conn, "platform_reviews", "reply_model TEXT")
        seed_risk_rules(conn)
        seed_demo_data(conn)
        reclassify_existing(conn)


def reclassify_existing(conn):
    for row in conn.execute("SELECT * FROM platform_reviews").fetchall():
        category, risk, sentiment, _ = classify(row["score"], row["content"], conn)
        conn.execute("UPDATE platform_reviews SET category=?, risk_level=?, sentiment=? WHERE id=?", (category, risk, sentiment, row["id"]))
        if risk == "低风险":
            conn.execute("DELETE FROM risk_cases WHERE source_type='review' AND source_id=?", (row["id"],))
        else:
            create_case(conn, "review", row["id"], row["platform"], row["shop_name"], row["product_name"], row["content"], category, risk)
            conn.execute("UPDATE risk_cases SET category=?, risk_level=?, priority=?, updated_at=? WHERE source_type='review' AND source_id=?", (category, risk, "P1" if risk == "高风险" else "P2", now_text(), row["id"]))
    for row in conn.execute("SELECT * FROM after_sale_records").fetchall():
        category, risk, _, _ = classify(2 if row["status"] != "已完成" else 3, row["reason"], conn)
        conn.execute("UPDATE after_sale_records SET category=?, risk_level=? WHERE id=?", (category, risk, row["id"]))
        create_case(conn, "after_sale", row["id"], row["platform"], row["shop_name"], row["product_name"], row["reason"], category, risk)
        conn.execute("UPDATE risk_cases SET category=?, risk_level=?, priority=?, updated_at=? WHERE source_type='after_sale' AND source_id=?", (category, risk, "P1" if risk == "高风险" else "P2", now_text(), row["id"]))


def seed_risk_rules(conn):
    stamp = now_text()
    for category, words in CATEGORY_RULES.items():
        conn.execute("INSERT OR IGNORE INTO risk_rules(name, category, keywords_json, severity, owner, sla_hours, enabled, created_at, updated_at) VALUES (?, ?, ?, '中风险', '店铺运营', 24, 1, ?, ?)", (category + "识别", category, json.dumps(words, ensure_ascii=False), stamp, stamp))
    conn.execute("INSERT OR IGNORE INTO risk_rules(name, category, keywords_json, severity, owner, sla_hours, enabled, created_at, updated_at) VALUES ('重大投诉识别', '重大投诉', ?, '高风险', '售后主管', 2, 1, ?, ?)", (json.dumps(SEVERE_WORDS, ensure_ascii=False), stamp, stamp))


def active_rules(conn=None):
    if conn is not None:
        rows = conn.execute("SELECT * FROM risk_rules WHERE enabled=1 ORDER BY CASE severity WHEN '高风险' THEN 0 ELSE 1 END, id").fetchall()
        return [dict(row) for row in rows]
    with pilot_api.connect() as managed:
        return active_rules(managed)


def classify(score, text, conn=None):
    category = "其他问题"
    hits = []
    matched_severity = ""
    for rule in active_rules(conn):
        label = rule["category"]
        words = json.loads(rule["keywords_json"])
        matched = [word for word in words if word in text]
        if matched:
            category, hits = label, matched
            matched_severity = rule["severity"]
            break
    severe = matched_severity == "高风险" or any(word in text for word in SEVERE_WORDS)
    if score <= 2 or severe:
        risk, sentiment = "高风险", "负面"
    elif score == 3:
        risk, sentiment = "中风险", "中性"
    else:
        risk, sentiment = "低风险", "正面"
    return category, risk, sentiment, hits


def reply_for(category, text, platform="平台"):
    templates = {
        "质量问题": "您好，非常抱歉商品质量影响了您的体验。我们已记录您反馈的具体问题，会优先核对订单和商品批次，并按平台售后规则为您处理。",
        "使用体验": "您好，很抱歉这次使用体验没有达到预期。我们会核实商品及您的使用情况；如出现刺激或不适，请先停止使用，并通过平台售后入口联系我们处理。",
        "物流包装": "您好，很抱歉物流或包装问题给您带来不便。我们会核查物流节点和包装情况，并根据订单状态按平台规则继续跟进。",
        "描述不符": "您好，感谢您指出商品信息与实际体验之间的差异。我们会复核商品详情和您收到的实物情况，并尽快给出处理方案。",
        "尺码规格": "您好，很抱歉尺码或规格没有符合预期。我们会结合您购买的规格核实，并协助您按平台规则处理换货或退货。",
        "客服服务": "您好，很抱歉之前的服务没有及时解决您的问题。我们已将情况升级处理，会核查沟通记录并尽快跟进。",
        "售后退款": "您好，已收到您的售后反馈。我们会核实订单、申请状态和平台规则，尽快推进处理，请留意平台售后进度。",
        "其他问题": f"您好，您在{platform}提交的反馈我们已经收到。我们会结合订单和商品情况核实，并尽快通过平台内渠道处理。",
    }
    return templates.get(category, templates["其他问题"])


def create_case(conn, source_type, source_id, platform, shop, product, title, category, risk):
    if risk == "低风险":
        return
    rule = conn.execute("SELECT owner, sla_hours, severity FROM risk_rules WHERE category=? AND enabled=1 ORDER BY CASE severity WHEN '高风险' THEN 0 ELSE 1 END LIMIT 1", (category,)).fetchone()
    priority = "P1" if risk == "高风险" else "P2"
    use_rule = rule and rule["severity"] == risk
    hours = rule["sla_hours"] if use_rule else 2 if risk == "高风险" else 24
    owner = rule["owner"] if use_rule else "售后主管" if risk == "高风险" else "店铺运营"
    due = (datetime.now() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    suggestion = reply_for(category, title, platform)
    stamp = now_text()
    conn.execute(
        "INSERT OR IGNORE INTO risk_cases(source_type, source_id, platform, shop_name, product_name, title, category, risk_level, priority, status, owner, due_at, suggestion, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '待处理', ?, ?, ?, ?, ?)",
        (source_type, source_id, platform, shop, product, title[:160], category, risk, priority, owner, due, suggestion, stamp, stamp),
    )


def seed_demo_data(conn):
    if conn.execute("SELECT id FROM platform_reviews LIMIT 1").fetchone():
        return
    reviews = [
        ("拼多多", "PDD-日化旗舰店01", "PDD-R-001", "PDD20260708001", "A***7", "清透防晒乳 SPF50", "50ml", 1, "味道太冲了，用完脸有点刺激，客服也一直不回复。", 0, "2026-07-11 08:20:00"),
        ("抖店", "抖店-户外直播店03", "DY-R-002", "DY20260709018", "直***客", "速干防晒冲锋衣", "灰色/M", 3, "尺码偏小，直播间说正常码，实际穿着很紧。", 1, "2026-07-11 09:15:00"),
        ("淘宝", "淘宝-家居百货店12", "TB-R-003", "TB20260710032", "林***", "可折叠收纳置物架", "四层/白色", 5, "安装简单，包装完整，收纳效果不错。", 2, "2026-07-11 09:50:00"),
        ("京东", "京东-小家电自营02", "JD-R-004", "JD20260710009", "J***1", "智能恒温电热水壶", "白色", 2, "收到时包装压坏了，壶盖也有瑕疵，申请退货。", 2, "2026-07-11 10:05:00"),
        ("拼多多", "PDD-日化旗舰店01", "PDD-R-005", "PDD20260708022", "M***2", "清透防晒乳 SPF50", "50ml", 2, "效果一般，而且气味很重，和详情描述不符。", 0, "2026-07-11 10:30:00"),
        ("抖店", "抖店-户外直播店03", "DY-R-006", "DY20260709128", "刘***", "速干防晒冲锋衣", "黑色/L", 5, "衣服很轻，防晒效果好，物流也快。", 1, "2026-07-11 10:48:00"),
    ]
    for row in reviews:
        category, risk, sentiment, _ = classify(row[7], row[8], conn)
        conn.execute("INSERT INTO platform_reviews(platform, shop_name, review_id, order_id, buyer_mask, product_name, sku_name, score, content, media_count, reviewed_at, sentiment, category, risk_level, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (*row, sentiment, category, risk, now_text()))
        review_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        create_case(conn, "review", review_id, row[0], row[1], row[5], row[8], category, risk)
    after_sales = [
        ("拼多多", "PDD-日化旗舰店01", "AS-PDD-001", "PDD20260708001", "A***7", "清透防晒乳 SPF50", "退货退款", "使用后刺激", 59.9, "待商家处理", "2026-07-11 08:32:00"),
        ("京东", "京东-小家电自营02", "AS-JD-002", "JD20260710009", "J***1", "智能恒温电热水壶", "退货", "商品破损", 129.0, "处理中", "2026-07-11 10:10:00"),
        ("抖店", "抖店-户外直播店03", "AS-DY-003", "DY20260709018", "直***客", "速干防晒冲锋衣", "换货", "尺码偏小", 169.0, "已完成", "2026-07-11 09:30:00"),
    ]
    for row in after_sales:
        category, risk, _, _ = classify(2 if row[9] != "已完成" else 3, row[7], conn)
        conn.execute("INSERT INTO after_sale_records(platform, shop_name, after_sale_id, order_id, buyer_mask, product_name, after_sale_type, reason, amount, status, applied_at, category, risk_level, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (*row, category, risk, now_text()))
        source_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        create_case(conn, "after_sale", source_id, row[0], row[1], row[5], row[7], category, risk)


def scope_sql(user, alias):
    platforms = pilot_api.allowed_platforms(user)
    shops = pilot_api.allowed_shops(user)
    clauses, params = [], []
    if platforms:
        clauses.append(f"{alias}.platform IN ({','.join('?' for _ in platforms)})")
        params.extend(sorted(platforms))
    if shops:
        clauses.append(f"{alias}.shop_name IN ({','.join('?' for _ in shops)})")
        params.extend(sorted(shops))
    return (" WHERE " + " AND ".join(clauses), params) if clauses else ("", [])


def snapshot(user):
    review_where, params = scope_sql(user, "platform_reviews")
    sale_where, sale_params = scope_sql(user, "after_sale_records")
    case_where, case_params = scope_sql(user, "risk_cases")
    with pilot_api.connect() as conn:
        reviews = [dict(row) for row in conn.execute(f"SELECT * FROM platform_reviews{review_where} ORDER BY reviewed_at DESC", params).fetchall()]
        after_sales = [dict(row) for row in conn.execute(f"SELECT * FROM after_sale_records{sale_where} ORDER BY applied_at DESC", sale_params).fetchall()]
        cases = [dict(row) for row in conn.execute(f"SELECT * FROM risk_cases{case_where} ORDER BY priority, due_at", case_params).fetchall()]
        case_logs = [dict(row) for row in conn.execute("SELECT risk_case_logs.*, risk_cases.platform, risk_cases.shop_name FROM risk_case_logs JOIN risk_cases ON risk_cases.id=risk_case_logs.case_id" + case_where + " ORDER BY risk_case_logs.id DESC", case_params).fetchall()]
        rules = [dict(row) for row in conn.execute("SELECT * FROM risk_rules ORDER BY enabled DESC, id").fetchall()] if user["role"] == "admin" else []
        users = visible_users(conn, user)
        current_name = user.get("display_name") or user.get("username") or ""
        team_names = sorted({current_name, *(item["display_name"] for item in users)})
        if user["role"] == "admin":
            batches = [dict(row) for row in conn.execute("SELECT * FROM import_batches ORDER BY id DESC LIMIT 30").fetchall()]
            ai_row = conn.execute("SELECT * FROM ai_analysis_runs ORDER BY id DESC LIMIT 1").fetchone()
        else:
            marks = ",".join("?" for _ in team_names)
            batches = [dict(row) for row in conn.execute(f"SELECT * FROM import_batches WHERE imported_by IN ({marks}) ORDER BY id DESC LIMIT 30", team_names).fetchall()]
            ai_row = conn.execute(f"SELECT * FROM ai_analysis_runs WHERE created_by IN ({marks}) ORDER BY id DESC LIMIT 1", team_names).fetchone()
        account_batches = [dict(row) for row in conn.execute("SELECT account_distribution_batches.*, users.display_name AS creator_name FROM account_distribution_batches JOIN users ON users.id=account_distribution_batches.created_by WHERE account_distribution_batches.created_by=? OR ?='admin' ORDER BY account_distribution_batches.id DESC LIMIT 30", (user["id"], user["role"])).fetchall()] if user["role"] in {"admin", "supervisor"} else []
    metrics = {
        "reviews": len(reviews),
        "negative_reviews": sum(item["score"] <= 2 for item in reviews),
        "pending_reply": sum(item["reply_status"] == "待回复" and item["risk_level"] != "低风险" for item in reviews),
        "after_sales": len(after_sales),
        "high_risk": sum(item["risk_level"] == "高风险" and item["status"] != "已解决" for item in cases),
        "overdue": sum(item["due_at"] < now_text() and item["status"] != "已解决" for item in cases),
        "resolved": sum(item["status"] == "已解决" for item in cases),
    }
    return {
        "metrics": metrics,
        "reviews": reviews,
        "after_sales": after_sales,
        "cases": cases,
        "case_logs": case_logs,
        "batches": batches,
        "data_health": data_health(reviews, after_sales, batches, visible_platforms=pilot_api.allowed_platforms(user)),
        "rules": rules,
        "users": users,
        "account_batches": account_batches,
        "trends": trend_data(reviews, after_sales),
        "product_ranking": product_ranking(reviews, after_sales),
        "shop_ranking": shop_ranking(reviews, after_sales),
        "issues": issue_summary(reviews, after_sales),
        "ai_analysis": json.loads(ai_row["result_json"]) if ai_row else None,
        "ai_status": ai_service.status(),
    }


def visible_users(conn, user):
    base = """SELECT child.id, child.username, child.display_name, child.role, child.allowed_platforms, child.allowed_shops, child.status, child.parent_user_id, child.must_change_password, child.last_login_at, child.created_at, parent.display_name AS parent_name FROM users child LEFT JOIN users parent ON parent.id=child.parent_user_id"""
    if user["role"] == "admin":
        rows = conn.execute(base + " WHERE child.status<>'deleted' ORDER BY CASE child.role WHEN 'admin' THEN 0 WHEN 'supervisor' THEN 1 WHEN 'ops' THEN 2 WHEN 'service' THEN 3 ELSE 4 END, child.id").fetchall()
    elif user["role"] == "supervisor":
        rows = conn.execute(base + " WHERE child.status<>'deleted' AND (child.id=? OR child.parent_user_id=?) ORDER BY child.id", (user["id"], user["id"])).fetchall()
    else:
        return []
    return [dict(row) for row in rows]


def trend_data(reviews, after_sales):
    days = defaultdict(lambda: {"reviews": 0, "negative": 0, "after_sales": 0})
    for item in reviews:
        day = item["reviewed_at"][:10]
        days[day]["reviews"] += 1
        days[day]["negative"] += item["score"] <= 2
    for item in after_sales:
        days[item["applied_at"][:10]]["after_sales"] += 1
    return [{"date": day, **values} for day, values in sorted(days.items())[-30:]]


def product_ranking(reviews, after_sales):
    data = defaultdict(lambda: {"reviews": 0, "negative": 0, "after_sales": 0, "score_total": 0})
    for item in reviews:
        row = data[item["product_name"]]
        row["reviews"] += 1; row["score_total"] += item["score"]
        row["negative"] += item["score"] <= 2
    for item in after_sales:
        data[item["product_name"]]["after_sales"] += 1
    result = []
    for product, row in data.items():
        result.append({"product_name": product, **row, "average_score": round(row["score_total"] / max(row["reviews"], 1), 1), "risk_score": row["negative"] * 3 + row["after_sales"] * 2})
    return sorted(result, key=lambda x: x["risk_score"], reverse=True)


def shop_ranking(reviews, after_sales):
    data = defaultdict(lambda: {"platform": "", "reviews": 0, "negative": 0, "after_sales": 0})
    for item in reviews:
        row = data[item["shop_name"]]; row["platform"] = item["platform"]; row["reviews"] += 1; row["negative"] += item["score"] <= 2
    for item in after_sales:
        row = data[item["shop_name"]]; row["platform"] = item["platform"]; row["after_sales"] += 1
    return sorted([{"shop_name": shop, **row, "risk_score": row["negative"] * 3 + row["after_sales"] * 2} for shop, row in data.items()], key=lambda x: x["risk_score"], reverse=True)


def issue_summary(reviews, after_sales):
    counter, samples, products = Counter(), {}, defaultdict(set)
    for item in [*[review for review in reviews if review["risk_level"] != "低风险"], *after_sales]:
        category = item["category"]
        counter[category] += 1
        samples.setdefault(category, item.get("content") or item.get("reason") or "")
        products[category].add(item["product_name"])
    return [{"category": key, "count": count, "sample": samples[key], "products": len(products[key]), "priority": "P1" if count >= 3 else "P2"} for key, count in counter.most_common()]


def import_reviews(user, payload):
    text = normalize_csv_headers(str(payload.get("csv") or "").strip(), REVIEW_HEADER_ALIASES)
    reader = csv.DictReader(io.StringIO(text))
    required = {"platform", "shop_name", "review_id", "buyer_mask", "product_name", "score", "content", "reviewed_at"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        return 422, {"ok": False, "message": "评价CSV缺少字段：" + ", ".join(sorted(required - set(reader.fieldnames or [])))}
    success = skipped = 0; errors = []
    with pilot_api.connect() as conn:
        conn.execute("INSERT INTO import_batches(data_type, file_name, total, success, skipped, failed, imported_by, created_at) VALUES ('reviews', ?, 0, 0, 0, 0, ?, ?)", (payload.get("file_name") or "评价导入.csv", user["display_name"], now_text()))
        batch_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        rows = list(reader)
        for line, row in enumerate(rows, 2):
            try:
                platform, shop = row["platform"].strip(), row["shop_name"].strip()
                validate_scope(user, platform, shop)
                score = int(row["score"])
                if score not in range(1, 6): raise ValueError("评分必须为1到5")
                datetime.strptime(row["reviewed_at"].strip(), "%Y-%m-%d %H:%M:%S")
                content = row["content"].strip()
                category, risk, sentiment, _ = classify(score, content, conn)
                try:
                    conn.execute("INSERT INTO platform_reviews(platform, shop_name, review_id, order_id, buyer_mask, product_name, sku_name, score, content, media_count, reviewed_at, sentiment, category, risk_level, source_batch_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (platform, shop, row["review_id"].strip(), (row.get("order_id") or "").strip(), row["buyer_mask"].strip(), row["product_name"].strip(), (row.get("sku_name") or "").strip(), score, content, int(row.get("media_count") or 0), row["reviewed_at"].strip(), sentiment, category, risk, batch_id, now_text()))
                except Exception as error:
                    if "UNIQUE" in str(error): skipped += 1; continue
                    raise
                source_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
                create_case(conn, "review", source_id, platform, shop, row["product_name"].strip(), content, category, risk)
                success += 1
            except Exception as error:
                errors.append({"line": line, "message": str(error)})
        conn.execute("UPDATE import_batches SET total=?, success=?, skipped=?, failed=? WHERE id=?", (len(rows), success, skipped, len(errors), batch_id))
        pilot_api.audit(conn, user, "import_platform_reviews", str(batch_id), f"成功{success}，跳过{skipped}，失败{len(errors)}")
    return 200, {"ok": True, "success": success, "skipped": skipped, "errors": errors}


def import_after_sales(user, payload):
    text = normalize_csv_headers(str(payload.get("csv") or "").strip(), SALE_HEADER_ALIASES)
    reader = csv.DictReader(io.StringIO(text))
    required = {"platform", "shop_name", "after_sale_id", "order_id", "buyer_mask", "product_name", "after_sale_type", "reason", "status", "applied_at"}
    if not reader.fieldnames or not required.issubset(reader.fieldnames):
        return 422, {"ok": False, "message": "售后CSV缺少字段：" + ", ".join(sorted(required - set(reader.fieldnames or [])))}
    success = skipped = 0; errors = []
    with pilot_api.connect() as conn:
        conn.execute("INSERT INTO import_batches(data_type, file_name, total, success, skipped, failed, imported_by, created_at) VALUES ('after_sales', ?, 0, 0, 0, 0, ?, ?)", (payload.get("file_name") or "售后导入.csv", user["display_name"], now_text()))
        batch_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
        rows = list(reader)
        for line, row in enumerate(rows, 2):
            try:
                platform, shop = row["platform"].strip(), row["shop_name"].strip()
                validate_scope(user, platform, shop)
                datetime.strptime(row["applied_at"].strip(), "%Y-%m-%d %H:%M:%S")
                category, risk, _, _ = classify(2 if row["status"].strip() != "已完成" else 3, row["reason"].strip(), conn)
                try:
                    conn.execute("INSERT INTO after_sale_records(platform, shop_name, after_sale_id, order_id, buyer_mask, product_name, after_sale_type, reason, amount, status, applied_at, category, risk_level, source_batch_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", (platform, shop, row["after_sale_id"].strip(), row["order_id"].strip(), row["buyer_mask"].strip(), row["product_name"].strip(), row["after_sale_type"].strip(), row["reason"].strip(), float(row.get("amount") or 0), row["status"].strip(), row["applied_at"].strip(), category, risk, batch_id, now_text()))
                except Exception as error:
                    if "UNIQUE" in str(error): skipped += 1; continue
                    raise
                source_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
                create_case(conn, "after_sale", source_id, platform, shop, row["product_name"].strip(), row["reason"].strip(), category, risk)
                success += 1
            except Exception as error:
                errors.append({"line": line, "message": str(error)})
        conn.execute("UPDATE import_batches SET total=?, success=?, skipped=?, failed=? WHERE id=?", (len(rows), success, skipped, len(errors), batch_id))
        pilot_api.audit(conn, user, "import_after_sales", str(batch_id), f"成功{success}，跳过{skipped}，失败{len(errors)}")
    return 200, {"ok": True, "success": success, "skipped": skipped, "errors": errors}


def validate_scope(user, platform, shop):
    if platform not in PLATFORMS: raise ValueError("平台不支持")
    platforms, shops = pilot_api.allowed_platforms(user), pilot_api.allowed_shops(user)
    if platforms and platform not in platforms: raise ValueError("无该平台数据权限")
    if shops and shop not in shops: raise ValueError("无该店铺数据权限")


def suggest_reply(user, review_id):
    with pilot_api.connect() as conn:
        review = conn.execute("SELECT * FROM platform_reviews WHERE id=?", (review_id,)).fetchone()
        if not review: return 404, {"ok": False, "message": "评价不存在"}
        validate_scope(user, review["platform"], review["shop_name"])
        generated = ai_service.review_reply(dict(review), reply_for(review["category"], review["content"], review["platform"]))
        conn.execute("UPDATE platform_reviews SET reply_suggestion=?, reply_provider=?, reply_model=? WHERE id=?", (generated["text"], generated["provider"], generated["model"], review_id))
        pilot_api.audit(conn, user, "generate_review_reply", str(review_id), f"{review['category']}; provider={generated['provider']}")
    return 200, {"ok": True, "suggestion": generated["text"], "provider": generated["provider"], "model": generated["model"], "fallback": generated["fallback"]}


def fallback_analysis(data):
    top_issue = data["issues"][0] if data["issues"] else {"category": "暂无集中问题", "count": 0, "products": 0, "sample": ""}
    top_product = data["product_ranking"][0] if data["product_ranking"] else {"product_name": "暂无", "risk_score": 0}
    return {
        "summary": f"当前共分析{len(data['reviews'])}条评价和{len(data['after_sales'])}条售后记录，最集中问题为{top_issue['category']}，风险最高商品为{top_product['product_name']}。",
        "issues": [{"name": item["category"], "count": item["count"], "products": item["products"], "evidence": item["sample"]} for item in data["issues"][:6]],
        "actions": [
            {"priority": "P1", "owner": "商品/质检", "action": f"优先复核{top_product['product_name']}的商品批次、描述和售后原因。"},
            {"priority": "P2", "owner": "店铺运营", "action": f"针对{top_issue['category']}更新详情说明和平台回复规范。"},
        ],
        "alerts": [f"当前未闭环高风险任务{data['metrics']['high_risk']}个。"],
    }


def run_ai_analysis(user, payload=None):
    data = snapshot(user)
    platform = str((payload or {}).get("platform") or "all")
    if platform != "all":
        data["reviews"] = [row for row in data["reviews"] if row["platform"] == platform]
        data["after_sales"] = [row for row in data["after_sales"] if row["platform"] == platform]
        data["issues"] = issue_summary(data["reviews"], data["after_sales"])
        data["product_ranking"] = product_ranking(data["reviews"], data["after_sales"])
        data["shop_ranking"] = shop_ranking(data["reviews"], data["after_sales"])
        data["metrics"]["high_risk"] = sum(row["risk_level"] == "高风险" for row in data["reviews"]) + sum(row["risk_level"] == "高风险" for row in data["after_sales"])
    result = ai_service.feedback_analysis(data["reviews"], data["after_sales"], fallback_analysis(data))
    with pilot_api.connect() as conn:
        conn.execute("INSERT INTO ai_analysis_runs(provider, model, sample_count, result_json, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)", (result["provider"], result["model"], len(data["reviews"]) + len(data["after_sales"]), json.dumps(result, ensure_ascii=False), user["display_name"], now_text()))
        pilot_api.audit(conn, user, "run_ai_voc_analysis", result["provider"], f"样本{len(data['reviews']) + len(data['after_sales'])}条")
    return 200, {"ok": True, "analysis": result}


def mark_replied(user, review_id, payload):
    reply = str(payload.get("reply") or "").strip()
    if len(reply) < 5: return 422, {"ok": False, "message": "请填写最终回复内容"}
    with pilot_api.connect() as conn:
        review = conn.execute("SELECT * FROM platform_reviews WHERE id=?", (review_id,)).fetchone()
        if not review: return 404, {"ok": False, "message": "评价不存在"}
        validate_scope(user, review["platform"], review["shop_name"])
        conn.execute("UPDATE platform_reviews SET merchant_reply=?, reply_status='已回复' WHERE id=?", (reply, review_id))
        pilot_api.audit(conn, user, "mark_review_replied", str(review_id), reply[:80])
    return 200, {"ok": True, "message": "已记录平台回复"}


def update_case(user, case_id, payload):
    status = str(payload.get("status") or "").strip()
    note = str(payload.get("note") or "").strip()
    owner = str(payload.get("owner") or "").strip()
    if status not in {"待处理", "处理中", "待主管确认", "已解决"}: return 422, {"ok": False, "message": "案例状态不正确"}
    if status == "已解决" and len(note) < 2: return 422, {"ok": False, "message": "解决案例时必须填写处理结果"}
    with pilot_api.connect() as conn:
        case = conn.execute("SELECT * FROM risk_cases WHERE id=?", (case_id,)).fetchone()
        if not case: return 404, {"ok": False, "message": "风险案例不存在"}
        validate_scope(user, case["platform"], case["shop_name"])
        conn.execute("UPDATE risk_cases SET status=?, owner=COALESCE(NULLIF(?,''),owner), resolution_note=?, updated_at=? WHERE id=?", (status, owner, note, now_text(), case_id))
        conn.execute("INSERT INTO risk_case_logs(case_id, actor, action, note, created_at) VALUES (?, ?, ?, ?, ?)", (case_id, user["display_name"], status, note or "状态推进", now_text()))
        pilot_api.audit(conn, user, "update_risk_case", str(case_id), f"{status}; {note}")
    return 200, {"ok": True, "message": "风险案例已更新"}


def save_rule(user, payload, rule_id=None):
    name = str(payload.get("name") or "").strip()
    category = str(payload.get("category") or "").strip()
    keywords = payload.get("keywords")
    if isinstance(keywords, str):
        keywords = [word.strip() for word in keywords.replace("，", ",").split(",") if word.strip()]
    if not name or not category or not keywords:
        return 422, {"ok": False, "message": "规则名称、分类和关键词不能为空"}
    severity = payload.get("severity") if payload.get("severity") in {"高风险", "中风险"} else "中风险"
    owner = str(payload.get("owner") or "店铺运营").strip()
    sla_hours = max(1, min(int(payload.get("sla_hours") or 24), 720))
    enabled = 1 if payload.get("enabled", True) else 0
    with pilot_api.connect() as conn:
        if rule_id:
            if not conn.execute("SELECT id FROM risk_rules WHERE id=?", (rule_id,)).fetchone():
                return 404, {"ok": False, "message": "规则不存在"}
            conn.execute("UPDATE risk_rules SET name=?, category=?, keywords_json=?, severity=?, owner=?, sla_hours=?, enabled=?, updated_at=? WHERE id=?", (name, category, json.dumps(keywords, ensure_ascii=False), severity, owner, sla_hours, enabled, now_text(), rule_id))
        else:
            try:
                conn.execute("INSERT INTO risk_rules(name, category, keywords_json, severity, owner, sla_hours, enabled, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", (name, category, json.dumps(keywords, ensure_ascii=False), severity, owner, sla_hours, enabled, now_text(), now_text()))
                rule_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            except Exception as error:
                if "UNIQUE" in str(error): return 409, {"ok": False, "message": "规则名称已存在"}
                raise
        reclassify_existing(conn)
        pilot_api.audit(conn, user, "save_risk_rule", str(rule_id), f"{category}; {severity}; enabled={enabled}")
    return 200, {"ok": True, "rule_id": rule_id, "message": "风险规则已保存并重新分析现有评价"}


def scope_subset(child, parent):
    if child == pilot_api.NO_SHOPS_SCOPE:
        return True
    if parent == pilot_api.NO_SHOPS_SCOPE:
        return False
    if parent == "all":
        return True
    if child == "all":
        return False
    child_set = {item.strip() for item in child.split(",") if item.strip()}
    parent_set = {item.strip() for item in parent.split(",") if item.strip()}
    return bool(child_set) and child_set.issubset(parent_set)


def allowed_child_roles(role):
    if role == "admin":
        return {"supervisor", "ops", "service", "viewer"}
    if role == "supervisor":
        return {"ops", "service", "viewer"}
    return set()


def save_user(user, payload, user_id=None):
    username = str(payload.get("username") or "").strip()
    display_name = str(payload.get("display_name") or "").strip()
    role = str(payload.get("role") or "viewer")
    platforms = str(payload.get("allowed_platforms") or user["allowed_platforms"]).strip()
    shops = str(payload.get("allowed_shops") or user["allowed_shops"]).strip()
    status = "active" if payload.get("status", "active") == "active" else "disabled"
    password = str(payload.get("password") or "")
    if not username or not display_name:
        return 422, {"ok": False, "message": "登录账号和显示姓名不能为空"}
    if user["role"] not in {"admin", "supervisor"}:
        return 403, {"ok": False, "message": "当前角色不能分发账号"}
    with pilot_api.connect() as conn:
        target = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone() if user_id else None
        if user_id and not target:
            return 404, {"ok": False, "message": "账号不存在"}
        if target and int(target["id"]) == int(user["id"]):
            if user["role"] != "admin" or role != "admin" or status != "active":
                return 409, {"ok": False, "message": "不能停用自己或修改自己的管理层级"}
        elif role not in allowed_child_roles(user["role"]):
            return 403, {"ok": False, "message": "不能创建或修改为高于当前权限的角色"}
        if user["role"] == "supervisor" and target and int(target["parent_user_id"] or 0) != int(user["id"]):
            return 403, {"ok": False, "message": "主管只能管理自己创建的下属账号"}
        parent_id = int(payload.get("parent_user_id") or (target["parent_user_id"] if target else user["id"]) or user["id"])
        if user["role"] == "supervisor":
            parent_id = user["id"]
        parent = conn.execute("SELECT * FROM users WHERE id=? AND status='active'", (parent_id,)).fetchone()
        if not parent:
            return 422, {"ok": False, "message": "上级账号不存在或已停用"}
        if role == "supervisor" and parent["role"] != "admin":
            return 422, {"ok": False, "message": "运营主管的上级必须是技术经理"}
        if role in {"ops", "service", "viewer"} and parent["role"] not in {"admin", "supervisor"}:
            return 422, {"ok": False, "message": "员工账号的上级必须是技术经理或运营主管"}
        if not scope_subset(platforms, parent["allowed_platforms"]) or not scope_subset(shops, parent["allowed_shops"]):
            return 403, {"ok": False, "message": "下属的数据范围不能超过上级账号"}
        if user["role"] == "supervisor" and (not scope_subset(platforms, user["allowed_platforms"]) or not scope_subset(shops, user["allowed_shops"])):
            return 403, {"ok": False, "message": "下属的数据范围不能超过主管自身范围"}
        if target:
            conn.execute("UPDATE users SET username=?, display_name=?, role=?, allowed_platforms=?, allowed_shops=?, status=?, parent_user_id=? WHERE id=?", (username, display_name, role, platforms, shops, status, parent_id, user_id))
            if password:
                if len(password) < 8: return 422, {"ok": False, "message": "重置密码至少8位"}
                conn.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?", (pilot_api.password_hash(password), user_id))
        else:
            if len(password) < 8:
                return 422, {"ok": False, "message": "新账号初始密码至少8位"}
            try:
                conn.execute("INSERT INTO users(username, display_name, role, password_hash, allowed_platforms, allowed_shops, status, parent_user_id, created_by, distribution_batch_id, must_change_password, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)", (username, display_name, role, pilot_api.password_hash(password), platforms, shops, status, parent_id, user["id"], payload.get("distribution_batch_id"), now_text()))
                user_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
            except Exception as error:
                if "UNIQUE" in str(error): return 409, {"ok": False, "message": "账号名已存在"}
                raise
        pilot_api.audit(conn, user, "save_user", str(user_id), f"{username}; role={role}; parent={parent_id}; status={status}")
    return 200, {"ok": True, "user_id": user_id, "message": "账号权限已保存"}


def temporary_password():
    return "Aa9!" + secrets.token_urlsafe(6)


def managed_user(conn, user, user_id):
    target = conn.execute("SELECT * FROM users WHERE id=? AND status<>'deleted'", (user_id,)).fetchone()
    if not target:
        return None, (404, {"ok": False, "message": "账号不存在或已删除"})
    if int(target["id"]) == int(user["id"]):
        return None, (409, {"ok": False, "message": "当前账号请通过顶部修改密码，不能删除或重置自己"})
    if target["role"] == "admin":
        return None, (403, {"ok": False, "message": "技术经理账号不能通过账号分发操作"})
    if user["role"] == "supervisor" and int(target["parent_user_id"] or 0) != int(user["id"]):
        return None, (403, {"ok": False, "message": "主管只能管理自己创建的下属账号"})
    return target, None


def reset_user_password(user, user_id):
    with pilot_api.connect() as conn:
        target, error = managed_user(conn, user, user_id)
        if error:
            return error
        password = temporary_password()
        conn.execute("UPDATE users SET password_hash=?, must_change_password=1 WHERE id=?", (pilot_api.password_hash(password), user_id))
        conn.execute("DELETE FROM user_sessions WHERE user_id=?", (user_id,))
        pilot_api.audit(conn, user, "reset_user_password", str(user_id), f"重置账号 {target['username']} 的临时密码并注销现有会话")
    return 200, {"ok": True, "user_id": user_id, "username": target["username"], "temporary_password": password, "must_change_password": True, "message": "临时密码已生成，现有登录已注销"}


def delete_user(user, user_id):
    with pilot_api.connect() as conn:
        target, error = managed_user(conn, user, user_id)
        if error:
            return error
        child = conn.execute("SELECT id FROM users WHERE parent_user_id=? AND status<>'deleted' LIMIT 1", (user_id,)).fetchone()
        if child:
            return 409, {"ok": False, "message": "该账号仍有下级，请先转移或删除下级账号"}
        conn.execute("UPDATE users SET status='deleted', must_change_password=0 WHERE id=?", (user_id,))
        conn.execute("DELETE FROM user_sessions WHERE user_id=?", (user_id,))
        pilot_api.audit(conn, user, "delete_user", str(user_id), f"安全删除账号 {target['username']}，保留历史业务与审计记录")
    return 200, {"ok": True, "user_id": user_id, "message": "账号已删除，历史业务记录保留"}


def bulk_create_users(user, payload):
    accounts = payload.get("accounts") or []
    if not isinstance(accounts, list) or not accounts or len(accounts) > 100:
        return 422, {"ok": False, "message": "每次批量创建1到100个账号"}
    batch_name = str(payload.get("batch_name") or f"账号分发-{datetime.now():%Y%m%d-%H%M}").strip()
    with pilot_api.connect() as conn:
        conn.execute("INSERT INTO account_distribution_batches(name, created_by, account_count, created_at) VALUES (?, ?, 0, ?)", (batch_name, user["id"], now_text()))
        batch_id = conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"]
    credentials, errors = [], []
    prefix_map = {"supervisor": "zg", "ops": "yy", "service": "kf", "viewer": "ld"}
    for index, account in enumerate(accounts, 1):
        role = str(account.get("role") or "viewer")
        username = str(account.get("username") or "").strip() or f"{prefix_map.get(role, 'user')}{datetime.now():%m%d%H%M%S}{index:02d}{secrets.token_hex(1)}"
        password = str(account.get("password") or "").strip() or temporary_password()
        item = {**account, "username": username, "password": password, "distribution_batch_id": batch_id, "status": "active"}
        code, result = save_user(user, item)
        if code == 200:
            credentials.append({"username": username, "password": password, "display_name": item.get("display_name"), "role": role, "allowed_platforms": item.get("allowed_platforms") or user["allowed_platforms"], "allowed_shops": item.get("allowed_shops") or user["allowed_shops"], "must_change_password": True})
        else:
            errors.append({"row": index, "display_name": item.get("display_name"), "message": result["message"]})
    with pilot_api.connect() as conn:
        conn.execute("UPDATE account_distribution_batches SET account_count=? WHERE id=?", (len(credentials), batch_id))
        pilot_api.audit(conn, user, "bulk_create_users", str(batch_id), f"成功{len(credentials)}，失败{len(errors)}")
    return 200, {"ok": True, "batch_id": batch_id, "batch_name": batch_name, "credentials": credentials, "errors": errors, "message": f"成功创建{len(credentials)}个账号"}


def rollback_batch(user, batch_id):
    with pilot_api.connect() as conn:
        batch = conn.execute("SELECT * FROM import_batches WHERE id=?", (batch_id,)).fetchone()
        if not batch: return 404, {"ok": False, "message": "导入批次不存在"}
        table = "platform_reviews" if batch["data_type"] == "reviews" else "after_sale_records"
        source_type = "review" if batch["data_type"] == "reviews" else "after_sale"
        source_rows = conn.execute(f"SELECT id, platform, shop_name FROM {table} WHERE source_batch_id=?", (batch_id,)).fetchall()
        try:
            for row in source_rows:
                validate_scope(user, row["platform"], row["shop_name"])
        except ValueError:
            return 403, {"ok": False, "message": "不能回滚超出当前平台或店铺范围的导入批次"}
        source_ids = [row["id"] for row in source_rows]
        if source_ids:
            placeholders = ",".join("?" for _ in source_ids)
            case_ids = [row["id"] for row in conn.execute(f"SELECT id FROM risk_cases WHERE source_type=? AND source_id IN ({placeholders})", (source_type, *source_ids)).fetchall()]
            if case_ids:
                case_marks = ",".join("?" for _ in case_ids)
                conn.execute(f"DELETE FROM risk_case_logs WHERE case_id IN ({case_marks})", case_ids)
                conn.execute(f"DELETE FROM risk_cases WHERE id IN ({case_marks})", case_ids)
            conn.execute(f"DELETE FROM {table} WHERE source_batch_id=?", (batch_id,))
        conn.execute("DELETE FROM import_batches WHERE id=?", (batch_id,))
        pilot_api.audit(conn, user, "rollback_import_batch", str(batch_id), f"删除{len(source_ids)}条{batch['data_type']}数据")
    return 200, {"ok": True, "deleted": len(source_ids), "message": "导入批次已回滚"}


def export_csv(user):
    data = snapshot(user); output = io.StringIO(); writer = csv.writer(output)
    writer.writerow(["平台", "店铺", "评价ID", "商品", "SKU", "评分", "风险", "问题分类", "评价内容", "回复状态", "评价时间"])
    for row in data["reviews"]:
        writer.writerow([row["platform"], row["shop_name"], row["review_id"], row["product_name"], row["sku_name"], row["score"], row["risk_level"], row["category"], row["content"], row["reply_status"], row["reviewed_at"]])
    return output.getvalue()


def dispatch(handler):
    path = urlparse(handler.path).path
    if not path.startswith("/api/voc/"):
        return False
    if path == "/api/voc/health" and handler.command == "GET":
        try:
            with pilot_api.connect() as conn:
                conn.execute("SELECT 1").fetchone()
            pilot_api.json_response(handler, 200, {"ok": True, "status": "healthy", "database": "ok", "ai": ai_service.status()})
        except Exception as error:
            pilot_api.json_response(handler, 503, {"ok": False, "status": "unhealthy", "message": str(error)})
        return True
    user = pilot_api.current_user(handler)
    if not user:
        pilot_api.json_response(handler, 401, {"ok": False, "message": "请先登录"}); return True
    if user.get("must_change_password"):
        pilot_api.json_response(handler, 403, {"ok": False, "code": "MUST_CHANGE_PASSWORD", "message": "首次登录必须修改初始密码"}); return True
    if handler.command == "GET":
        if path == "/api/voc/snapshot": pilot_api.json_response(handler, 200, {"ok": True, **snapshot(user)})
        elif path == "/api/voc/ai/status": pilot_api.json_response(handler, 200, {"ok": True, **ai_service.status()})
        elif path == "/api/voc/export.csv": pilot_api.text_response(handler, 200, "text/csv; charset=utf-8", export_csv(user), "platform-reviews.csv")
        else: pilot_api.json_response(handler, 404, {"ok": False, "message": "接口不存在"})
        return True
    if handler.command == "POST":
        try:
            payload = pilot_api.read_json(handler); role = user["role"]
            if role == "viewer": code, result = 403, {"ok": False, "message": "当前账号为只读权限"}
            elif path == "/api/voc/ai/config" and role == "admin": code, result = 200, {"ok": True, **ai_service.update(payload, pilot_api.ROOT / ".env"), "message": "AI配置已保存到本机配置，密钥不会回显"}
            elif path == "/api/voc/ai/analyze" and role in {"admin", "supervisor", "ops"}: code, result = run_ai_analysis(user, payload)
            elif path == "/api/voc/rules" and role == "admin": code, result = save_rule(user, payload)
            elif path.startswith("/api/voc/rules/") and role == "admin": code, result = save_rule(user, payload, int(path.rsplit("/", 1)[1]))
            elif path == "/api/voc/users/bulk" and role in {"admin", "supervisor"}: code, result = bulk_create_users(user, payload)
            elif path == "/api/voc/users" and role in {"admin", "supervisor"}: code, result = save_user(user, payload)
            elif path.startswith("/api/voc/users/") and path.endswith("/reset-password") and role in {"admin", "supervisor"}: code, result = reset_user_password(user, int(path.split("/")[-2]))
            elif path.startswith("/api/voc/users/") and path.endswith("/delete") and role in {"admin", "supervisor"}: code, result = delete_user(user, int(path.split("/")[-2]))
            elif path.startswith("/api/voc/users/") and role in {"admin", "supervisor"}: code, result = save_user(user, payload, int(path.rsplit("/", 1)[1]))
            elif path.startswith("/api/voc/import-batches/") and path.endswith("/rollback") and role in {"admin", "supervisor", "ops"}: code, result = rollback_batch(user, int(path.split("/")[-2]))
            elif path == "/api/voc/import/reviews" and role in {"admin", "supervisor", "ops"}: code, result = import_reviews(user, payload)
            elif path == "/api/voc/import/after-sales" and role in {"admin", "supervisor", "ops"}: code, result = import_after_sales(user, payload)
            elif path.startswith("/api/voc/reviews/") and path.endswith("/suggest") and role in {"admin", "supervisor", "ops", "service"}: code, result = suggest_reply(user, int(path.split("/")[-2]))
            elif path.startswith("/api/voc/reviews/") and path.endswith("/reply") and role in {"admin", "supervisor", "ops", "service"}: code, result = mark_replied(user, int(path.split("/")[-2]), payload)
            elif path.startswith("/api/voc/cases/") and role in {"admin", "supervisor", "ops", "service"}: code, result = update_case(user, int(path.rsplit("/", 1)[1]), payload)
            else: code, result = 403, {"ok": False, "message": "当前岗位无权执行此操作"}
            pilot_api.json_response(handler, code, result)
        except Exception as error:
            pilot_api.json_response(handler, 500, {"ok": False, "message": str(error)})
        return True
    return False
