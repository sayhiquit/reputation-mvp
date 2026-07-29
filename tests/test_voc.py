import io
import json
import os
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import ai_service
import integration_server
import pilot_api
import voc_api


class FakeHandler:
    def __init__(self, path, command="GET", payload=None, cookie=""):
        raw = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
        self.path = path
        self.command = command
        self.headers = {"Content-Length": str(len(raw))}
        if cookie:
            self.headers["Cookie"] = cookie
        self.rfile = io.BytesIO(raw)
        self.wfile = io.BytesIO()
        self.status = None
        self.response_headers = {}

    def send_response(self, status):
        self.status = status

    def send_header(self, key, value):
        self.response_headers[key] = value

    def end_headers(self):
        pass

    def json(self):
        return json.loads(self.wfile.getvalue().decode("utf-8"))


class VocApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "test.db"
        self.original_paths = (integration_server.DB_PATH, pilot_api.DB_PATH)
        self.original_ai_env = {key: os.environ.get(key) for key in ["DEEPSEEK_API_KEY", "DEEPSEEK_MODEL", "DEEPSEEK_ENDPOINT", "DEEPSEEK_TEMPERATURE", "DEEPSEEK_MAX_TOKENS"]}
        os.environ.pop("DEEPSEEK_API_KEY", None)
        integration_server.DB_PATH = self.db_path
        pilot_api.DB_PATH = self.db_path
        integration_server.init_db()
        pilot_api.init_db()
        voc_api.init_db()
        with pilot_api.LOGIN_FAILURE_LOCK:
            pilot_api.LOGIN_FAILURES.clear()
        self.admin = {"id": 1, "display_name": "测试管理员", "role": "admin", "allowed_platforms": "all", "allowed_shops": "all"}
        ai_service.RUNTIME_CONFIG.update({"api_key": "", "model": "", "endpoint": "", "temperature": None, "max_tokens": None})

    def login_cookie(self, username, password):
        handler = FakeHandler("/api/auth/login", "POST")
        pilot_api.login(handler, {"username": username, "password": password})
        self.assertEqual(200, handler.status)
        return handler.response_headers["Set-Cookie"].split(";", 1)[0]

    def tearDown(self):
        integration_server.DB_PATH, pilot_api.DB_PATH = self.original_paths
        for key, value in self.original_ai_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.temp.cleanup()

    def test_seed_and_scope_snapshot(self):
        data = voc_api.snapshot(self.admin)
        self.assertEqual(6, len(data["reviews"]))
        self.assertEqual({"淘宝", "拼多多", "京东", "抖店"}, {row["platform"] for row in data["reviews"]})
        self.assertEqual(4, len(data["data_health"]["platforms"]))
        self.assertIn("quality", data["data_health"])
        service = {"role": "service", "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01"}
        scoped = voc_api.snapshot(service)
        self.assertTrue(all(row["shop_name"] == "PDD-日化旗舰店01" for row in scoped["reviews"]))
        self.assertEqual(["拼多多"], [row["platform"] for row in scoped["data_health"]["platforms"]])

    def test_data_health_marks_stale_and_reports_import_quality(self):
        now = datetime(2026, 7, 24, 12, 0, 0)
        reviews = [{"platform": "淘宝", "created_at": "2026-07-20 10:00:00"}]
        batches = [{"created_at": "2026-07-24 11:00:00", "total": 10, "success": 8, "skipped": 1, "failed": 1}]
        health = voc_api.data_health(reviews, [], batches, now)
        taobao = next(item for item in health["platforms"] if item["platform"] == "淘宝")
        self.assertEqual("已断更", taobao["status"])
        self.assertEqual(98, taobao["age_hours"])
        self.assertEqual(80.0, health["quality"]["success_rate"])
        self.assertEqual(1, health["quality"]["failed"])

    def test_login_rate_limit_blocks_repeated_failures(self):
        for _ in range(pilot_api.LOGIN_FAILURE_LIMIT):
            handler = FakeHandler("/api/auth/login", "POST", {"username": "admin", "password": "wrong-password"})
            pilot_api.login(handler, {"username": "admin", "password": "wrong-password"})
            self.assertEqual(401, handler.status)
        blocked = FakeHandler("/api/auth/login", "POST", {"username": "admin", "password": "admin123"})
        pilot_api.login(blocked, {"username": "admin", "password": "admin123"})
        self.assertEqual(429, blocked.status)
        self.assertGreater(blocked.json()["retry_after"], 0)
        self.assertIn("Retry-After", blocked.response_headers)

    def test_sensitive_server_files_are_not_public_static_assets(self):
        for path in ["/.env", "/reputation_mvp.db", "/integration_server.py", "/backups/"]:
            handler = FakeHandler(path)
            integration_server.IntegrationHandler.do_GET(handler)
            self.assertEqual(404, handler.status, path)

    def test_prefixed_app_path_keeps_query_and_maps_to_root_asset(self):
        self.assertEqual("/", integration_server.strip_app_path_prefix("/pingliantong/"))
        self.assertEqual("/app.js?v=3", integration_server.strip_app_path_prefix("/pingliantong/app.js?v=3"))
        self.assertEqual("/api/voc/health", integration_server.strip_app_path_prefix("/api/voc/health"))

    def test_mock_platform_sync_runs_pipeline_and_is_idempotent(self):
        code, first = integration_server.mock_sync_job("douyin", {"scenario": "success"}, self.admin)
        self.assertEqual(200, code)
        self.assertTrue(first["ok"])
        self.assertTrue(first["simulation"])
        self.assertEqual("mock_success", first["stage"])
        self.assertEqual(5, first["success"])
        self.assertEqual(0, first["skipped"])
        code, repeated = integration_server.mock_sync_job("douyin", {"scenario": "success"}, self.admin)
        self.assertEqual(200, code)
        self.assertEqual(0, repeated["success"])
        self.assertEqual(5, repeated["skipped"])
        code, partial = integration_server.mock_sync_job("douyin", {"scenario": "partial_failure"}, self.admin)
        self.assertEqual(200, code)
        self.assertEqual("mock_partial", partial["stage"])
        self.assertEqual(1, partial["failed"])
        with integration_server.db_connect() as conn:
            job = conn.execute("SELECT status, job_type FROM sync_jobs ORDER BY id DESC LIMIT 1").fetchone()
            mock_shop = conn.execute("SELECT shop_name FROM shops WHERE id=?", (first["shop_id"],)).fetchone()
        self.assertEqual("mock_partial", job["status"])
        self.assertEqual("mock_readonly_sync", job["job_type"])
        self.assertIn("模拟联调店", mock_shop["shop_name"])

    def test_root_and_legacy_static_entries_redirect_to_single_app_path(self):
        for source, target in [
            ("/", "/pingliantong/"),
            ("/index.html", "/pingliantong/"),
            ("/application.html", "/pingliantong/application.html"),
            ("/app.js", "/pingliantong/app.js"),
        ]:
            handler = FakeHandler(source)
            integration_server.IntegrationHandler.do_GET(handler)
            self.assertEqual(308, handler.status, source)
            self.assertEqual(target, handler.response_headers["Location"])

    def test_hidden_legacy_endpoints_enforce_roles_on_server(self):
        viewer_cookie = self.login_cookie("viewer", "viewer123")
        service_cookie = self.login_cookie("service", "service123")
        requests = [
            (viewer_cookie, "/api/ai/config", {}),
            (viewer_cookie, "/api/ai/reply", {"message": "测试"}),
            (service_cookie, "/api/imports/csv", {"csv": "platform,product,buyer"}),
            (service_cookie, "/api/growth/invitations", {"order_id": 1}),
            (service_cookie, "/api/sync/pdd/orders", {"shop_id": 1}),
        ]
        with integration_server.db_connect() as conn:
            before_jobs = conn.execute("SELECT COUNT(*) AS total FROM sync_jobs").fetchone()["total"]
        for cookie, path, payload in requests:
            handler = FakeHandler(path, "POST", payload, cookie)
            integration_server.IntegrationHandler.do_POST(handler)
            self.assertEqual(403, handler.status, path)
        status_handler = FakeHandler("/api/integrations/status", cookie=viewer_cookie)
        integration_server.IntegrationHandler.do_GET(status_handler)
        self.assertEqual(403, status_handler.status)
        with integration_server.db_connect() as conn:
            after_jobs = conn.execute("SELECT COUNT(*) AS total FROM sync_jobs").fetchone()["total"]
        self.assertEqual(before_jobs, after_jobs)

    def test_shop_scoped_actions_cannot_cross_account_range(self):
        scoped = {"id": 99, "display_name": "范围测试", "role": "ops", "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01"}
        with pilot_api.connect() as conn:
            reward = conn.execute("SELECT reward_records.id FROM reward_records ORDER BY reward_records.id LIMIT 1").fetchone()
            feedback = conn.execute(
                """SELECT customer_feedback.id
                   FROM customer_feedback
                   JOIN review_invitations ON review_invitations.id=customer_feedback.invitation_id
                   JOIN review_orders ON review_orders.id=review_invitations.order_id
                   WHERE review_orders.shop_name<>'PDD-日化旗舰店01'
                   ORDER BY customer_feedback.id LIMIT 1"""
            ).fetchone()
        self.assertIsNotNone(reward)
        self.assertIsNotNone(feedback)
        code, _ = pilot_api.issue_reward({**scoped, "allowed_shops": pilot_api.NO_SHOPS_SCOPE}, reward["id"])
        self.assertEqual(403, code)
        code, _ = pilot_api.revoke_media(scoped, feedback["id"])
        self.assertEqual(403, code)

    def test_production_seeds_only_forced_change_admin_and_secure_cookie(self):
        original_app_env = os.environ.get("APP_ENV")
        original_password = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD")
        original_public_base = os.environ.get("PUBLIC_BASE_URL")
        current_db_paths = (integration_server.DB_PATH, pilot_api.DB_PATH)
        production_db = Path(self.temp.name) / "production.db"
        try:
            os.environ["APP_ENV"] = "production"
            os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "ProductionAdmin123!"
            os.environ["PUBLIC_BASE_URL"] = "https://reviews.example.cn"
            integration_server.DB_PATH = production_db
            pilot_api.DB_PATH = production_db
            integration_server.init_db()
            pilot_api.init_db()
            with pilot_api.connect() as conn:
                users = conn.execute("SELECT username, password_hash, must_change_password FROM users").fetchall()
            self.assertEqual(["admin"], [row["username"] for row in users])
            self.assertTrue(pilot_api.password_ok("ProductionAdmin123!", users[0]["password_hash"]))
            self.assertEqual(1, users[0]["must_change_password"])

            handler = FakeHandler("/api/auth/login", "POST", {"username": "admin", "password": "ProductionAdmin123!"})
            pilot_api.login(handler, {"username": "admin", "password": "ProductionAdmin123!"})
            self.assertIn("; Secure", handler.response_headers["Set-Cookie"])
        finally:
            integration_server.DB_PATH, pilot_api.DB_PATH = current_db_paths
            for key, value in {
                "APP_ENV": original_app_env,
                "BOOTSTRAP_ADMIN_PASSWORD": original_password,
                "PUBLIC_BASE_URL": original_public_base,
            }.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_import_and_rollback(self):
        content = "平台,店铺名称,评价ID,买家昵称,商品名称,评分,评价内容,评价时间\n拼多多,PDD-日化旗舰店01,T-R-1,测***客,测试商品,1,使用后过敏并投诉,2026-07-13 10:00:00"
        code, result = voc_api.import_reviews(self.admin, {"csv": content, "file_name": "test.csv"})
        self.assertEqual(200, code)
        self.assertEqual(1, result["success"])
        data = voc_api.snapshot(self.admin)
        review = next(row for row in data["reviews"] if row["review_id"] == "T-R-1")
        self.assertEqual("高风险", review["risk_level"])
        batch = next(row for row in data["batches"] if row["file_name"] == "test.csv")
        code, rolled_back = voc_api.rollback_batch(self.admin, batch["id"])
        self.assertEqual(200, code)
        self.assertEqual(1, rolled_back["deleted"])
        self.assertFalse(any(row["review_id"] == "T-R-1" for row in voc_api.snapshot(self.admin)["reviews"]))

    def test_ai_fallback_is_explicit(self):
        code, result = voc_api.run_ai_analysis(self.admin)
        self.assertEqual(200, code)
        self.assertEqual("rules-fallback", result["analysis"]["provider"])
        self.assertTrue(result["analysis"]["fallback"])

    def test_custom_high_risk_rule_reclassifies(self):
        code, saved = voc_api.save_rule(self.admin, {"name": "安全事故", "category": "安全事故", "keywords": "爆炸,起火", "severity": "高风险", "owner": "安全主管", "sla_hours": 1, "enabled": True})
        self.assertEqual(200, code)
        category, risk, _, hits = voc_api.classify(5, "机器突然起火", None)
        self.assertEqual("安全事故", category)
        self.assertEqual("高风险", risk)
        self.assertIn("起火", hits)

    def test_user_management(self):
        code, result = voc_api.save_user(self.admin, {"username": "newops", "display_name": "新运营", "role": "ops", "allowed_platforms": "淘宝", "allowed_shops": "淘宝-家居百货店12", "password": "password123", "status": "active"})
        self.assertEqual(200, code)
        users = voc_api.snapshot(self.admin)["users"]
        self.assertTrue(any(row["id"] == result["user_id"] and row["allowed_platforms"] == "淘宝" for row in users))

        code, reset = voc_api.reset_user_password(self.admin, result["user_id"])
        self.assertEqual(200, code)
        self.assertTrue(reset["temporary_password"].startswith("Aa9!"))
        with pilot_api.connect() as conn:
            reset_row = conn.execute("SELECT password_hash, must_change_password FROM users WHERE id=?", (result["user_id"],)).fetchone()
        self.assertTrue(pilot_api.password_ok(reset["temporary_password"], reset_row["password_hash"]))
        self.assertEqual(1, reset_row["must_change_password"])

        code, deleted = voc_api.delete_user(self.admin, result["user_id"])
        self.assertEqual(200, code)
        self.assertFalse(any(row["id"] == result["user_id"] for row in voc_api.snapshot(self.admin)["users"]))
        with pilot_api.connect() as conn:
            self.assertEqual("deleted", conn.execute("SELECT status FROM users WHERE id=?", (result["user_id"],)).fetchone()["status"])

    def test_supervisor_bulk_distribution_and_hierarchy(self):
        code, created = voc_api.save_user(self.admin, {
            "username": "eastlead", "display_name": "华东主管", "role": "supervisor",
            "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01",
            "password": "Supervisor123!", "status": "active",
        })
        self.assertEqual(200, code)
        with pilot_api.connect() as conn:
            supervisor = dict(conn.execute("SELECT * FROM users WHERE id=?", (created["user_id"],)).fetchone())

        code, result = voc_api.bulk_create_users(supervisor, {
            "batch_name": "华东组首批账号",
            "accounts": [
                {"display_name": "华东运营", "role": "ops", "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01"},
                {"display_name": "华东客服", "role": "service", "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01"},
                {"display_name": "华东领导", "role": "viewer", "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01"},
            ],
        })
        self.assertEqual(200, code)
        self.assertEqual(3, len(result["credentials"]))
        self.assertEqual([], result["errors"])
        self.assertTrue(all(item["must_change_password"] for item in result["credentials"]))
        self.assertTrue(all(item["password"] for item in result["credentials"]))

        visible = voc_api.snapshot(supervisor)
        self.assertEqual({supervisor["id"], *[row["id"] for row in visible["users"] if row["parent_user_id"] == supervisor["id"]]}, {row["id"] for row in visible["users"]})
        self.assertEqual(4, len(visible["users"]))
        self.assertEqual(1, len(visible["account_batches"]))
        self.assertFalse(any("password" in row for row in visible["users"]))

        code, denied = voc_api.save_user(supervisor, {
            "username": "secondlead", "display_name": "越权主管", "role": "supervisor",
            "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01", "password": "Password123!",
        })
        self.assertEqual(403, code)
        self.assertIn("高于当前权限", denied["message"])

        code, denied = voc_api.save_user(supervisor, {
            "username": "outscope", "display_name": "越权账号", "role": "ops",
            "allowed_platforms": "淘宝", "allowed_shops": "淘宝-家居百货店12", "password": "Password123!",
        })
        self.assertEqual(403, code)
        self.assertIn("不能超过", denied["message"])

    def test_first_login_must_change_password(self):
        code, created = voc_api.save_user(self.admin, {
            "username": "firstlogin", "display_name": "首次登录测试", "role": "ops",
            "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01",
            "password": "Temporary123!", "status": "active",
        })
        self.assertEqual(200, code)

        login = FakeHandler("/api/auth/login", "POST")
        pilot_api.login(login, {"username": "firstlogin", "password": "Temporary123!"})
        self.assertEqual(200, login.status)
        self.assertTrue(login.json()["user"]["must_change_password"])
        cookie = login.response_headers["Set-Cookie"].split(";", 1)[0]

        blocked = FakeHandler("/api/voc/snapshot", cookie=cookie)
        self.assertTrue(voc_api.dispatch(blocked))
        self.assertEqual(403, blocked.status)
        self.assertEqual("MUST_CHANGE_PASSWORD", blocked.json()["code"])

        legacy_blocked = FakeHandler("/api/shops", cookie=cookie)
        integration_server.IntegrationHandler.do_GET(legacy_blocked)
        self.assertEqual(403, legacy_blocked.status)
        self.assertEqual("MUST_CHANGE_PASSWORD", legacy_blocked.json()["code"])

        changed = FakeHandler("/api/auth/change-password", "POST", {
            "old_password": "Temporary123!", "new_password": "NewPassword456!",
        }, cookie)
        self.assertTrue(pilot_api.dispatch(changed))
        self.assertEqual(200, changed.status)

        allowed = FakeHandler("/api/voc/snapshot", cookie=cookie)
        self.assertTrue(voc_api.dispatch(allowed))
        self.assertEqual(200, allowed.status)
        self.assertTrue(allowed.json()["ok"])
        with pilot_api.connect() as conn:
            row = conn.execute("SELECT must_change_password FROM users WHERE id=?", (created["user_id"],)).fetchone()
        self.assertEqual(0, row["must_change_password"])

    def test_platform_authorization_lifecycle(self):
        original = {key: os.environ.get(key) for key in ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET", "PDD_ACCESS_TOKEN"]}
        os.environ["PDD_CLIENT_ID"] = "test-client"
        os.environ["PDD_CLIENT_SECRET"] = "test-secret"
        os.environ.pop("PDD_ACCESS_TOKEN", None)
        try:
            code, auth = integration_server.build_auth_url("pdd", {"shop_id": 1, "actor": "测试管理员"}, "127.0.0.1:4174")
            self.assertEqual(200, code)
            self.assertTrue(auth["ok"])
            self.assertIn(auth["state"], auth["auth_url"])
            self.assertNotIn("state_expires_at", auth["auth_url"])

            token_response = {
                "access_token": "oauth-access-token",
                "refresh_token": "oauth-refresh-token",
                "expires_in": 3600,
                "refresh_token_expires_in": 86400,
            }
            with patch.object(integration_server, "request_json_body", return_value=(200, token_response)):
                code, callback = integration_server.handle_platform_callback("pdd", {"code": ["official-code"], "state": [auth["state"]]})
            self.assertEqual(200, code)
            self.assertTrue(callback["ok"])
            self.assertEqual("authorized", callback["stage"])
            self.assertEqual(1, callback["shop_id"])
            with integration_server.db_connect() as conn:
                oauth_row = conn.execute("SELECT access_token_ciphertext, refresh_token_ciphertext FROM platform_auth WHERE shop_id=1").fetchone()
            self.assertEqual("oauth-access-token", integration_server.decrypt_token(oauth_row["access_token_ciphertext"]))
            self.assertEqual("oauth-refresh-token", integration_server.decrypt_token(oauth_row["refresh_token_ciphertext"]))
            code, replay = integration_server.handle_platform_callback("pdd", {"code": ["official-code"], "state": [auth["state"]]})
            self.assertEqual(400, code)
            self.assertEqual("invalid_state", replay["stage"])

            expires = (datetime.now() + timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S")
            refresh_expires = (datetime.now() + timedelta(days=60)).strftime("%Y-%m-%d %H:%M:%S")
            code, saved = integration_server.save_shop_token("pdd", {"shop_id": 1, "access_token": "secret-access-token", "refresh_token": "secret-refresh-token", "expires_at": expires, "refresh_expires_at": refresh_expires}, "测试管理员")
            self.assertEqual(200, code)
            self.assertEqual("secr...oken", saved["token_preview"])
            with integration_server.db_connect() as conn:
                row = conn.execute("SELECT access_token_ciphertext FROM platform_auth WHERE shop_id=1").fetchone()
            self.assertNotIn("secret-access-token", row["access_token_ciphertext"])
            self.assertEqual("secret-access-token", integration_server.decrypt_token(row["access_token_ciphertext"]))
            with patch.object(integration_server, "request_json_body", return_value=(200, {
                "access_token": "refreshed-access-token",
                "refresh_token": "refreshed-refresh-token",
                "expires_in": 2592000,
                "refresh_token_expires_in": 5184000,
            })):
                code, refreshed = integration_server.refresh_platform_token("pdd", {"shop_id": 1, "actor": "测试管理员"})
            self.assertEqual(200, code)
            self.assertTrue(refreshed["ok"])
            with integration_server.db_connect() as conn:
                refreshed_row = conn.execute("SELECT access_token_ciphertext FROM platform_auth WHERE shop_id=1").fetchone()
            self.assertEqual("refreshed-access-token", integration_server.decrypt_token(refreshed_row["access_token_ciphertext"]))
            item = next(row for row in integration_server.list_authorizations() if row["shop_id"] == 1)
            self.assertEqual("已授权", item["status"])
            summary, reminders = integration_server.authorization_summary([item])
            self.assertEqual(1, summary["authorized"])
            self.assertEqual(0, len(reminders))
            with patch.object(integration_server, "request_json_body", return_value=(401, {"error_description": "refresh token expired"})):
                code, failed_refresh = integration_server.refresh_platform_token("pdd", {"shop_id": 1, "actor": "测试管理员"})
            self.assertEqual(502, code)
            self.assertEqual("refresh_failed", failed_refresh["stage"])
            failed_item = next(row for row in integration_server.list_authorizations() if row["shop_id"] == 1)
            self.assertEqual("刷新失败", failed_item["status"])
            failed_summary, failed_reminders = integration_server.authorization_summary([failed_item])
            self.assertEqual(1, failed_summary["failed"])
            self.assertEqual(1, len(failed_reminders))
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_account_authorization_creates_shop_after_platform_login(self):
        original = {key: os.environ.get(key) for key in ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET"]}
        os.environ["PDD_CLIENT_ID"] = "test-client"
        os.environ["PDD_CLIENT_SECRET"] = "test-secret"
        try:
            code, auth = integration_server.build_account_auth_url("pdd", {}, "127.0.0.1:4174", self.admin)
            self.assertEqual(200, code)
            self.assertTrue(auth["ok"])
            self.assertIn(auth["state"], auth["auth_url"])
            with patch.object(integration_server, "request_json_body", return_value=(200, {
                "access_token": "account-flow-access-token",
                "refresh_token": "account-flow-refresh-token",
                "expires_in": 2592000,
                "owner_id": "pdd-owner-7788",
                "owner_name": "新增授权测试店",
            })):
                code, callback = integration_server.handle_platform_callback("pdd", {"code": ["account-flow-code"], "state": [auth["state"]]})
            self.assertEqual(200, code)
            self.assertTrue(callback["ok"])
            self.assertEqual("authorized_account", callback["stage"])
            self.assertEqual("新增授权测试店", callback["shop_name"])
            with integration_server.db_connect() as conn:
                shop = conn.execute("SELECT id, platform_account_id FROM shops WHERE shop_name='新增授权测试店'").fetchone()
                auth_row = conn.execute("SELECT access_token_ciphertext FROM platform_auth WHERE shop_id=?", (shop["id"],)).fetchone()
            self.assertEqual("pdd-owner-7788", shop["platform_account_id"])
            self.assertEqual("account-flow-access-token", integration_server.decrypt_token(auth_row["access_token_ciphertext"]))

            code, repeat_auth = integration_server.build_account_auth_url("pdd", {}, "127.0.0.1:4174", self.admin)
            self.assertEqual(200, code)
            with patch.object(integration_server, "request_json_body", return_value=(200, {
                "access_token": "repeated-account-token",
                "refresh_token": "repeated-refresh-token",
                "expires_in": 2592000,
                "owner_id": "pdd-owner-7788",
                "owner_name": "店铺名称已修改",
            })):
                code, repeated = integration_server.handle_platform_callback("pdd", {"code": ["repeat-code"], "state": [repeat_auth["state"]]})
            self.assertEqual(200, code)
            self.assertEqual(callback["shop_id"], repeated["shop_id"])
            with integration_server.db_connect() as conn:
                same_account_count = conn.execute("SELECT COUNT(*) AS total FROM shops WHERE platform_key='pdd' AND platform_account_id='pdd-owner-7788'").fetchone()["total"]
                repeated_token = conn.execute("SELECT access_token_ciphertext FROM platform_auth WHERE shop_id=?", (repeated["shop_id"],)).fetchone()["access_token_ciphertext"]
            self.assertEqual(1, same_account_count)
            self.assertEqual("repeated-account-token", integration_server.decrypt_token(repeated_token))

            code, duplicate_name_auth = integration_server.build_account_auth_url("pdd", {}, "127.0.0.1:4174", self.admin)
            self.assertEqual(200, code)
            with patch.object(integration_server, "request_json_body", return_value=(200, {
                "access_token": "second-account-token",
                "refresh_token": "second-refresh-token",
                "expires_in": 2592000,
                "owner_id": "pdd-owner-9900",
                "owner_name": "新增授权测试店",
            })):
                code, second_account = integration_server.handle_platform_callback("pdd", {"code": ["second-account-code"], "state": [duplicate_name_auth["state"]]})
            self.assertEqual(200, code)
            self.assertNotEqual(callback["shop_id"], second_account["shop_id"])
            self.assertNotEqual("新增授权测试店", second_account["shop_name"])
            with integration_server.db_connect() as conn:
                second_id = conn.execute("SELECT platform_account_id FROM shops WHERE id=?", (second_account["shop_id"],)).fetchone()["platform_account_id"]
            self.assertEqual("pdd-owner-9900", second_id)
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_missing_platform_config_creates_no_oauth_attempt(self):
        original = {key: os.environ.get(key) for key in ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET"]}
        os.environ.pop("PDD_CLIENT_ID", None)
        os.environ.pop("PDD_CLIENT_SECRET", None)
        try:
            with integration_server.db_connect() as conn:
                before_attempts = conn.execute("SELECT COUNT(*) AS total FROM platform_auth_attempts").fetchone()["total"]
                before_jobs = conn.execute("SELECT COUNT(*) AS total FROM sync_jobs").fetchone()["total"]
            code, result = integration_server.build_auth_url("pdd", {"shop_id": 1, "actor": "测试管理员"}, "127.0.0.1:4174")
            self.assertEqual(200, code)
            self.assertFalse(result["ok"])
            self.assertEqual("pending_config", result["stage"])
            with integration_server.db_connect() as conn:
                after_attempts = conn.execute("SELECT COUNT(*) AS total FROM platform_auth_attempts").fetchone()["total"]
                after_jobs = conn.execute("SELECT COUNT(*) AS total FROM sync_jobs").fetchone()["total"]
            self.assertEqual(before_attempts, after_attempts)
            self.assertEqual(before_jobs, after_jobs)
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_automatic_token_refresh_uses_failure_backoff(self):
        original = {key: os.environ.get(key) for key in ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET"]}
        os.environ["PDD_CLIENT_ID"] = "test-client"
        os.environ["PDD_CLIENT_SECRET"] = "test-secret"
        try:
            expiry = (datetime.now() + timedelta(minutes=30)).strftime("%Y-%m-%d %H:%M:%S")
            code, _ = integration_server.save_shop_token("pdd", {
                "shop_id": 1,
                "access_token": "backoff-access-token",
                "refresh_token": "backoff-refresh-token",
                "expires_at": expiry,
            }, "测试管理员")
            self.assertEqual(200, code)
            with integration_server.db_connect() as conn:
                conn.execute("UPDATE platform_auth SET refresh_failures=3, last_checked_at=? WHERE shop_id=1", (integration_server.now_text(),))
            with patch.object(integration_server, "request_json_body") as mocked_request:
                results = integration_server.refresh_due_tokens()
            self.assertFalse(mocked_request.called)
            result = next(item for item in results if item["shop_id"] == 1)
            self.assertEqual("backoff", result["status"])
            self.assertEqual(4, result["retry_after_hours"])
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_oauth_exchange_failure_is_visible_without_leaking_code(self):
        original = {key: os.environ.get(key) for key in ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET"]}
        os.environ["PDD_CLIENT_ID"] = "test-client"
        os.environ["PDD_CLIENT_SECRET"] = "test-secret"
        try:
            code, auth = integration_server.build_auth_url("pdd", {"shop_id": 1, "actor": "测试管理员"}, "127.0.0.1:4174")
            self.assertEqual(200, code)
            with patch.object(integration_server, "request_json_body", return_value=(400, {"error_description": "authorization code invalid"})):
                code, callback = integration_server.handle_platform_callback("pdd", {"code": ["never-log-this-code"], "state": [auth["state"]]})
            self.assertEqual(502, code)
            self.assertEqual("token_exchange_failed", callback["stage"])
            with integration_server.db_connect() as conn:
                auth_row = conn.execute("SELECT status, last_error FROM platform_auth WHERE shop_id=1").fetchone()
                logs = "\n".join(row["detail"] for row in conn.execute("SELECT detail FROM operation_logs").fetchall())
            self.assertEqual("换Token失败", auth_row["status"])
            self.assertIn("authorization code invalid", auth_row["last_error"])
            self.assertNotIn("never-log-this-code", logs)
            summary, reminders = integration_server.authorization_summary(integration_server.list_authorizations())
            self.assertGreaterEqual(summary["failed"], 1)
            self.assertTrue(any(item["shop_id"] == 1 and item["status"] == "换Token失败" for item in reminders))
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_bulk_shop_import(self):
        code, result = integration_server.bulk_create_shops({"actor": "测试管理员", "shops": [
            {"shop_name": "测试淘宝店", "platform_key": "taobao", "owner": "王运营", "supervisor": "李主管", "team": "测试组"},
            {"shop_name": "测试淘宝店", "platform_key": "taobao", "owner": "王运营", "supervisor": "李主管", "team": "测试组"},
        ]})
        self.assertEqual(200, code)
        self.assertEqual(1, len(result["success"]))
        self.assertEqual(1, len(result["errors"]))

    def test_operator_can_add_owned_shop_within_platform_scope(self):
        code, created = voc_api.save_user(self.admin, {
            "username": "shopowner", "display_name": "自营店负责人", "role": "ops",
            "allowed_platforms": "拼多多", "allowed_shops": "PDD-日化旗舰店01",
            "password": "Password123!", "status": "active",
        })
        self.assertEqual(200, code)
        with pilot_api.connect() as conn:
            operator = dict(conn.execute("SELECT * FROM users WHERE id=?", (created["user_id"],)).fetchone())

        code, added = integration_server.create_shop({"shop_name": "负责人新增拼多多店", "platform_key": "pdd", "team": "自营测试组", "actor": operator["display_name"]}, operator)
        self.assertEqual(200, code)
        with pilot_api.connect() as conn:
            refreshed = dict(conn.execute("SELECT * FROM users WHERE id=?", (operator["id"],)).fetchone())
        self.assertIn("负责人新增拼多多店", refreshed["allowed_shops"])
        visible = integration_server.list_shops(refreshed)
        self.assertTrue(any(shop["shop_name"] == "负责人新增拼多多店" and shop["owner"] == "自营店负责人" for shop in visible))
        self.assertTrue(all(shop["platform_name"] == "拼多多" for shop in visible))

        code, denied = integration_server.create_shop({"shop_name": "越权淘宝店", "platform_key": "taobao", "actor": operator["display_name"]}, operator)
        self.assertEqual(403, code)
        self.assertIn("范围外", denied["message"])

    def test_account_without_shop_scope_can_add_first_owned_shop(self):
        code, result = voc_api.bulk_create_users(self.admin, {
            "batch_name": "只分发平台账号",
            "accounts": [{
                "display_name": "待建店运营",
                "role": "ops",
                "allowed_platforms": "拼多多",
                "allowed_shops": pilot_api.NO_SHOPS_SCOPE,
            }],
        })
        self.assertEqual(200, code)
        self.assertEqual([], result["errors"])
        with pilot_api.connect() as conn:
            operator = dict(conn.execute("SELECT * FROM users WHERE username=?", (result["credentials"][0]["username"],)).fetchone())

        self.assertEqual([], integration_server.list_shops(operator))
        code, added = integration_server.create_shop({
            "shop_name": "待建店运营首店",
            "platform_key": "pdd",
            "team": "新店组",
            "actor": operator["display_name"],
        }, operator)
        self.assertEqual(200, code)
        with pilot_api.connect() as conn:
            refreshed = dict(conn.execute("SELECT * FROM users WHERE id=?", (operator["id"],)).fetchone())
        self.assertEqual("待建店运营首店", refreshed["allowed_shops"])
        visible = integration_server.list_shops(refreshed)
        self.assertEqual(["待建店运营首店"], [shop["shop_name"] for shop in visible])

    def test_platform_config_is_persisted_without_secret_in_response(self):
        keys = ["PDD_CLIENT_ID", "PDD_CLIENT_SECRET", "PUBLIC_BASE_URL"]
        original = {key: os.environ.get(key) for key in keys}
        try:
            for key in keys:
                os.environ.pop(key, None)
            with patch.object(integration_server, "ROOT", Path(self.temp.name)):
                code, result = integration_server.save_platform_config("pdd", {
                    "app_key": "test-client-id",
                    "app_secret": "never-return-this-secret",
                    "public_base_url": "https://review.example.cn",
                }, "测试管理员")
                saved = (Path(self.temp.name) / ".env").read_text(encoding="utf-8")
            self.assertEqual(200, code)
            self.assertTrue(result["app_ready"])
            self.assertNotIn("never-return-this-secret", json.dumps(result, ensure_ascii=False))
            self.assertIn("PDD_CLIENT_SECRET=never-return-this-secret", saved)
            self.assertEqual("https://review.example.cn/api/integrations/pdd/callback", result["callback_url"])
        finally:
            for key, value in original.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

    def test_feedback_review_link_is_not_filtered_by_score_and_fake_reward_is_blocked(self):
        with pilot_api.connect() as conn:
            order_id = conn.execute("SELECT id FROM review_orders WHERE platform_order_id='JD20260710009'").fetchone()["id"]
            conn.execute("UPDATE review_orders SET review_url='https://platform.example/review/order' WHERE id=?", (order_id,))
        code, invitation = pilot_api.create_invitation(self.admin, {"order_id": order_id})
        self.assertIn(code, {200, 201})
        code, result = pilot_api.submit_feedback({
            "token": invitation["token"],
            "score": 1,
            "content": "商品破损，需要尽快处理",
            "media": [],
            "media_authorized": False,
        })
        self.assertEqual(201, code)
        self.assertEqual("售后处置", result["route"])
        self.assertEqual("https://platform.example/review/order", result["review_url"])

        with pilot_api.connect() as conn:
            reward_id = conn.execute("SELECT id FROM reward_records ORDER BY id LIMIT 1").fetchone()["id"]
        code, blocked = pilot_api.issue_reward(self.admin, reward_id)
        self.assertEqual(409, code)
        self.assertIn("真实优惠券系统", blocked["message"])


if __name__ == "__main__":
    unittest.main()
