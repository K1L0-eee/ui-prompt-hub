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


if __name__ == "__main__":
    unittest.main()
