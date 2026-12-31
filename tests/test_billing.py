"""Tests for SQLite auth, per-user credit ledger, redeem codes, and admin chxz unlimited quota."""
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

import server as server_mod


SAMPLE_HTML = (
    "<!DOCTYPE html><html><head><title>Test</title><style>body{color:#111;}</style></head>"
    "<body><h1>你好世界</h1><p>这是一个完整的单文件测试页面，包含足够多的可见中文内容以通过门禁。</p></body></html>"
)


class BillingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        styles_file = root / "styles.json"
        styles_file.write_text(
            json.dumps(
                {
                    "styles": [
                        {
                            "id": "demo",
                            "name": "测试风格",
                            "category": "效率与 SaaS",
                            "vibes": ["极简"],
                            "color_group": "neutral",
                            "frameworks": ["html"],
                            "summary": "用于账单与权限测试。",
                            "layout_archetype": "bento",
                            "palette": {
                                "bg": "#ffffff",
                                "surface": "#f8f8f8",
                                "text": "#111111",
                                "muted": "#666666",
                                "accent": "#ea4c89",
                                "border": "#e5e5e5",
                            },
                            "typography": {"heading": "Sans", "body": "Sans", "scale": "16px"},
                            "anti_ai_rules": ["no neon"],
                            "design_spec_prompt": "clean layout",
                            "preview_mockup": {"brand": "Demo"},
                            "references": [],
                        }
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        web_dir = Path(__file__).resolve().parent.parent / "web"
        self.httpd = server_mod.create_server(
            "127.0.0.1",
            0,
            data_file=styles_file,
            web_dir=web_dir,
            feedback_file=root / "feedback.jsonl",
            engagement_file=root / "engagement.json",
            billing_db=root / "billing.db",
        )
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        raw = resp.read()
        set_cookie = resp.getheader("Set-Cookie")
        conn.close()
        data = None
        ctype = resp.getheader("Content-Type", "")
        if "application/json" in ctype:
            data = json.loads(raw.decode("utf-8"))
        else:
            data = raw.decode("utf-8", errors="replace")
        return resp.status, data, set_cookie

    @staticmethod
    def cookie_pair(set_cookie):
        return set_cookie.split(";", 1)[0] if set_cookie else None

    def test_pricing_page_and_plans(self):
        status, html, _ = self.request("GET", "/pricing")
        self.assertEqual(status, 200)
        self.assertIn("额度与充值中心", html)
        status, data, _ = self.request("GET", "/api/billing/plans")
        self.assertEqual(status, 200)
        self.assertEqual(len(data["plans"]), 3)

    def test_admin_chxz_unlimited_and_user_credit_lifecycle(self):
        # 1. Register admin chxz
        status, reg_admin, sc_admin = self.request(
            "POST",
            "/api/auth/register",
            {"username": "chxz", "password": "secret-admin-pass"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(reg_admin["user"]["is_admin"])
        self.assertTrue(reg_admin["user"]["unlimited"])
        admin_cookie = self.cookie_pair(sc_admin)

        # 2. Register regular user alice (gets 3 free credits)
        status, reg_user, sc_user = self.request(
            "POST",
            "/api/auth/register",
            {"username": "alice", "password": "alice-password"},
        )
        self.assertEqual(status, 201)
        self.assertFalse(reg_user["user"]["is_admin"])
        self.assertEqual(reg_user["user"]["credits"], 3)
        alice_cookie = self.cookie_pair(sc_user)

        # 3. Non-admin forbidden from admin endpoints
        status, _, _ = self.request("GET", "/api/admin/overview", cookie=alice_cookie)
        self.assertEqual(status, 403)
        status, _, _ = self.request("POST", "/api/admin/codes", {"plan_id": "starter", "count": 1}, cookie=alice_cookie)
        self.assertEqual(status, 403)

        # 4. Admin generates redeem code
        status, code_res, _ = self.request(
            "POST",
            "/api/admin/codes",
            {"plan_id": "starter", "count": 1},
            cookie=admin_cookie,
        )
        self.assertEqual(status, 201)
        code = code_res["codes"][0]["code"]
        self.assertTrue(code.startswith("VD-"))

        # 5. Alice redeems code -> +30 credits (total 33); reusing fails
        status, redeem_res, _ = self.request(
            "POST",
            "/api/billing/redeem",
            {"code": code},
            cookie=alice_cookie,
        )
        self.assertEqual(status, 200)
        self.assertEqual(redeem_res["user"]["credits"], 33)
        status, _, _ = self.request(
            "POST",
            "/api/billing/redeem",
            {"code": code},
            cookie=alice_cookie,
        )
        self.assertEqual(status, 400)

        # 6. Admin manual grant
        status, grant_res, _ = self.request(
            "POST",
            "/api/admin/grant",
            {"username": "alice", "credits": 2, "pro_days": 7},
            cookie=admin_cookie,
        )
        self.assertEqual(status, 200)
        self.assertEqual(grant_res["user"]["credits"], 35)
        self.assertTrue(grant_res["user"]["pro_active"])

        # 7. Studio generation: admin free & bypasses rate limit; failure does not deduct alice
        with mock.patch.object(
            server_mod,
            "generate_studio_html",
            return_value={"html": SAMPLE_HTML, "provider": "deepseek", "duration_sec": 0.1},
        ):
            for _ in range(25):
                status, gen_admin, _ = self.request(
                    "POST",
                    "/api/studio/generate-html",
                    {"style_id": "demo", "project_goal": "后台测试"},
                    cookie=admin_cookie,
                )
                self.assertEqual(status, 200)
                self.assertTrue(gen_admin["quota"]["unlimited"])

            status, gen_alice, _ = self.request(
                "POST",
                "/api/studio/generate-html",
                {"style_id": "demo", "project_goal": "测试扣点"},
                cookie=alice_cookie,
            )
            self.assertEqual(status, 200)
            self.assertEqual(gen_alice["quota"]["credits"], 34)

        with mock.patch.object(server_mod, "generate_studio_html", side_effect=RuntimeError("mock upstream error")):
            status, _, _ = self.request(
                "POST",
                "/api/studio/generate-html",
                {"style_id": "demo", "project_goal": "模拟失败不扣点"},
                cookie=alice_cookie,
            )
            self.assertEqual(status, 502)

        status, me_alice, _ = self.request("GET", "/api/auth/me", cookie=alice_cookie)
        self.assertEqual(status, 200)
        self.assertEqual(me_alice["user"]["credits"], 34)

        # 8. Logout invalidates session
        status, _, _ = self.request("POST", "/api/auth/logout", cookie=alice_cookie)
        self.assertEqual(status, 200)
        status, me_after, _ = self.request("GET", "/api/auth/me", cookie=alice_cookie)
        self.assertIsNone(me_after["user"])

    def test_zero_credit_user_gets_402(self):
        _, _, sc = self.request(
            "POST",
            "/api/auth/register",
            {"username": "bob", "password": "bob-password"},
        )
        bob_cookie = self.cookie_pair(sc)
        with mock.patch.object(
            server_mod,
            "generate_studio_html",
            return_value={"html": SAMPLE_HTML, "provider": "deepseek", "duration_sec": 0.1},
        ):
            for expected_left in (2, 1, 0):
                status, res, _ = self.request(
                    "POST",
                    "/api/studio/generate-html",
                    {"style_id": "demo", "project_goal": "扣完测试"},
                    cookie=bob_cookie,
                )
                self.assertEqual(status, 200)
                self.assertEqual(res["quota"]["credits"], expected_left)
            status, blocked, _ = self.request(
                "POST",
                "/api/studio/generate-html",
                {"style_id": "demo", "project_goal": "应拦截"},
                cookie=bob_cookie,
            )
            self.assertEqual(status, 402)
            self.assertEqual(blocked["code"], "INSUFFICIENT_CREDITS")

    def test_payment_notice_idempotency_and_concurrent_approve(self):
        # 1. Guest must login before creating payment notice
        status, _, _ = self.request(
            "POST",
            "/api/billing/payment-notice",
            {"plan_id": "creator", "idempotency_key": "PAY-GUEST-1"},
        )
        self.assertEqual(status, 401)

        _, _, sc_admin = self.request("POST", "/api/auth/register", {"username": "chxz", "password": "admin-password"})
        admin_cookie = self.cookie_pair(sc_admin)
        _, reg_u, sc_u = self.request("POST", "/api/auth/register", {"username": "carol", "password": "carol-password"})
        carol_cookie = self.cookie_pair(sc_u)
        self.assertEqual(reg_u["user"]["credits"], 3)

        # 2. Same idempotency_key returns the exact same pending order
        status1, r1, _ = self.request(
            "POST",
            "/api/billing/payment-notice",
            {"plan_id": "creator", "idempotency_key": "PAY-CAROL-001"},
            cookie=carol_cookie,
        )
        status2, r2, _ = self.request(
            "POST",
            "/api/billing/payment-notice",
            {"plan_id": "creator", "idempotency_key": "PAY-CAROL-001"},
            cookie=carol_cookie,
        )
        self.assertEqual(status1, 201)
        self.assertFalse(r1["duplicate"])
        self.assertEqual(status2, 200)
        self.assertTrue(r2["duplicate"])
        self.assertEqual(r1["order"]["order_id"], r2["order"]["order_id"])

        oid = r1["order"]["order_id"]

        # 3. 10 concurrent approve calls credit carol strictly ONCE (+120 -> 123)
        results = []
        lock = threading.Lock()

        def approve_worker():
            st, data, _ = self.request("POST", f"/api/admin/orders/{oid}/approve", {}, cookie=admin_cookie)
            with lock:
                results.append((st, data.get("already_approved")))

        threads = [threading.Thread(target=approve_worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertTrue(all(st == 200 for st, _ in results))
        self.assertEqual(sum(1 for _, already in results if already is False), 1)
        _, me_carol, _ = self.request("GET", "/api/auth/me", cookie=carol_cookie)
        self.assertEqual(me_carol["user"]["credits"], 123)

        # 4. Admin manual grant with same idempotency_key only grants ONCE (+10 -> 133)
        self.request(
            "POST",
            "/api/admin/grant",
            {"username": "carol", "credits": 10, "pro_days": 0, "idempotency_key": "GRANT-ONCE-1"},
            cookie=admin_cookie,
        )
        self.request(
            "POST",
            "/api/admin/grant",
            {"username": "carol", "credits": 10, "pro_days": 0, "idempotency_key": "GRANT-ONCE-1"},
            cookie=admin_cookie,
        )
        _, me_carol2, _ = self.request("GET", "/api/auth/me", cookie=carol_cookie)
        self.assertEqual(me_carol2["user"]["credits"], 133)

    def test_concurrent_redeem_and_studio_reserve_refund(self):
        _, _, sc_admin = self.request("POST", "/api/auth/register", {"username": "chxz", "password": "admin-password"})
        admin_cookie = self.cookie_pair(sc_admin)
        _, _, sc_u = self.request("POST", "/api/auth/register", {"username": "dave", "password": "dave-password"})
        dave_cookie = self.cookie_pair(sc_u)

        # 1. 10 concurrent redeem attempts on 1 code -> strictly 1 succeeds
        _, code_res, _ = self.request("POST", "/api/admin/codes", {"plan_id": "starter", "count": 1}, cookie=admin_cookie)
        code = code_res["codes"][0]["code"]
        redeem_statuses = []
        lock = threading.Lock()

        def redeem_worker():
            st, _, _ = self.request("POST", "/api/billing/redeem", {"code": code}, cookie=dave_cookie)
            with lock:
                redeem_statuses.append(st)

        threads = [threading.Thread(target=redeem_worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(redeem_statuses.count(200), 1)
        self.assertEqual(redeem_statuses.count(400), 9)
        _, me_dave, _ = self.request("GET", "/api/auth/me", cookie=dave_cookie)
        self.assertEqual(me_dave["user"]["credits"], 33)

        # 2. Drain to 1 credit, then verify failure refunds atomically & 2 concurrent calls allow only 1
        _, _, sc_e = self.request("POST", "/api/auth/register", {"username": "eve", "password": "eve-password"})
        eve_cookie = self.cookie_pair(sc_e)
        with mock.patch.object(server_mod, "generate_studio_html", return_value={"html": SAMPLE_HTML, "provider": "deepseek", "duration_sec": 0.1}):
            self.request("POST", "/api/studio/generate-html", {"style_id": "demo", "project_goal": "1"}, cookie=eve_cookie)
            self.request("POST", "/api/studio/generate-html", {"style_id": "demo", "project_goal": "2"}, cookie=eve_cookie)
        _, me_e, _ = self.request("GET", "/api/auth/me", cookie=eve_cookie)
        self.assertEqual(me_e["user"]["credits"], 1)

        with mock.patch.object(server_mod, "generate_studio_html", side_effect=RuntimeError("boom")):
            st_fail, _, _ = self.request("POST", "/api/studio/generate-html", {"style_id": "demo", "project_goal": "fail"}, cookie=eve_cookie)
            self.assertEqual(st_fail, 502)
        _, me_e2, _ = self.request("GET", "/api/auth/me", cookie=eve_cookie)
        self.assertEqual(me_e2["user"]["credits"], 1)

        def slow_gen(**_kwargs):
            import time as _t
            _t.sleep(0.15)
            return {"html": SAMPLE_HTML, "provider": "deepseek", "duration_sec": 0.15}

        gen_statuses = []
        with mock.patch.object(server_mod, "generate_studio_html", side_effect=slow_gen):
            def gen_worker():
                st, _, _ = self.request("POST", "/api/studio/generate-html", {"style_id": "demo", "project_goal": "race"}, cookie=eve_cookie)
                with lock:
                    gen_statuses.append(st)

            t1 = threading.Thread(target=gen_worker)
            t2 = threading.Thread(target=gen_worker)
            t1.start()
            t2.start()
            t1.join()
            t2.join()
        self.assertEqual(sorted(gen_statuses), [200, 402])
        _, me_e3, _ = self.request("GET", "/api/auth/me", cookie=eve_cookie)
        self.assertEqual(me_e3["user"]["credits"], 0)


if __name__ == "__main__":
    unittest.main()
