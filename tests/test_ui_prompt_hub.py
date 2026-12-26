import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from compliance.validator import load_guardrails, validate_style, validate_styles_file, validate_text
from prompt_engine import generate_prompt
from server import create_server
from starter_html import render_starter_html, ARCHETYPES
from ingest_site import fetch_site_signals, classify_site, ingest_url, _extract


def sample_style():
    return {
        "id": "demo", "name": "example", "category": "example", "vibes": ["example"],
        "color_group": "ink", "frameworks": ["html", "react"], "summary": "example",
        "layout_archetype": "editorial",
        "palette": dict(zip(("bg", "surface", "text", "muted", "accent", "border"),
                            ("#112233", "#223344", "#eeeeee", "#888888", "#ffaa00", "#444444"))),
        "typography": {"heading": "example", "body": "example", "scale": "1.2"},
        "anti_ai_rules": ["example"], "design_spec_prompt": "example",
        "preview_mockup": {"headline": "example"}, "references": []
    }


class ValidatorTests(unittest.TestCase):
    def test_valid_and_invalid(self):
        policy = load_guardrails()
        self.assertEqual(validate_style(sample_style()), [])
        self.assertEqual(validate_text("example"), [])
        self.assertTrue(validate_text(policy["banned_brand_terms"][0]))
        bad = sample_style()
        bad["palette"]["bg"] = "#123"
        bad["summary"] = policy["banned_brand_terms"][0]
        del bad["name"]
        self.assertGreaterEqual(len(validate_style(bad)), 3)

    def test_file_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "styles.json"
            path.write_text(json.dumps({"styles": [sample_style()]}, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(validate_styles_file(path), 0)
            path.write_text('{"styles": [{}]}', encoding="utf-8")
            self.assertEqual(validate_styles_file(path), 1)
            path.write_text("{", encoding="utf-8")
            self.assertEqual(validate_styles_file(path), 1)


class PromptTests(unittest.TestCase):
    def test_template_modes_and_footer(self):
        for mode in ("new", "reskin"):
            result = generate_prompt(sample_style(), "example", mode, "react", "example")
            self.assertEqual(result["engine"], "template")
            self.assertEqual(result["est_tokens"], 0)
            for text in ("example", "react", "example", "#112233", "example", "example", "example"):
                self.assertIn(text, result["prompt"])
            self.assertIn("Build a complete runnable prototype" if mode == "new" else "Preserve existing HTML", result["prompt"])
            self.assertTrue(result["prompt"].endswith(load_guardrails()["mandatory_prompt_footer"]))
            self.assertEqual(validate_text(result["prompt"]), [])

    def test_ai_fallback_and_validation(self):
        with patch("prompt_engine._api_key", return_value=""):
            result = generate_prompt(sample_style(), "example", use_ai=True)
        self.assertEqual(result["engine"], "template")
        self.assertIn("fallback_reason", result)
        with patch("prompt_engine._api_key", return_value="key"), patch("prompt_engine._rewrite", side_effect=OSError()):
            self.assertEqual(generate_prompt(sample_style(), "example", use_ai=True)["engine"], "template")
        with patch("prompt_engine._api_key", return_value="key"), patch("prompt_engine._rewrite", return_value="example"):
            self.assertEqual(generate_prompt(sample_style(), "example", use_ai=True)["engine"], "deepseek")
        with self.assertRaises(ValueError):
            generate_prompt(sample_style(), load_guardrails()["banned_brand_terms"][0])


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = Path(cls.tmp.name)
        cls.data = root / "styles.json"
        cls.data.write_text(json.dumps({"styles": [sample_style()]}, ensure_ascii=False), encoding="utf-8")
        cls.web = root / "web"
        cls.web.mkdir()
        for name in ("index.html", "styles.css", "app.js"):
            (cls.web / name).write_text(name, encoding="utf-8")
        cls.feedback = root / "nested" / "feedback.jsonl"
        cls.server = create_server("127.0.0.1", 0, cls.data, cls.web, cls.feedback, root / "engagement.json")
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join()
        cls.tmp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request(method, path, body, headers or {})
        response = conn.getresponse()
        data = response.read()
        status = response.status
        content_type = response.getheader("Content-Type")
        conn.close()
        return status, data, content_type

    def post(self, path, obj):
        return self.request("POST", path, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                            {"Content-Type": "application/json"})

    def test_static_and_traversal(self):
        shots = self.web / "screenshots"
        shots.mkdir(exist_ok=True)
        (shots / "demo.png").write_bytes(b"\x89PNG\r\n\x1a\n")
        for path in ("/", "/styles.css", "/app.js"):
            self.assertEqual(self.request("GET", path)[0], 200)
        status, _, mime = self.request("GET", "/screenshots/demo.png")
        self.assertEqual(status, 200)
        self.assertEqual(mime, "image/png")
        for path in ("/../styles.json", "/%2e%2e/styles.json", "/%2f..%2fstyles.json",
                     "/web/index.html", "/screenshots/../styles.json",
                     "/screenshots/%2e%2e/index.html", "/screenshots/bad.svg"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_demos_route_and_traversal(self):
        demos = self.web / "demos"
        demos.mkdir(exist_ok=True)
        (demos / "demo-sample.html").write_text(
            "<!doctype html><html><body>demo</body></html>",
            encoding="utf-8",
        )
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        conn.request("GET", "/demos/demo-sample.html")
        resp = conn.getresponse()
        body = resp.read().decode("utf-8")
        content_type = resp.getheader("Content-Type") or ""
        nosniff = resp.getheader("X-Content-Type-Options")
        csp = resp.getheader("Content-Security-Policy") or ""
        conn.close()
        self.assertEqual(resp.status, 200)
        self.assertIn("text/html", content_type)
        self.assertEqual(nosniff, "nosniff")
        self.assertIn("default-src 'none'", csp)
        self.assertIn("style-src 'unsafe-inline'", csp)
        self.assertIn("script-src 'unsafe-inline'", csp)
        self.assertIn("demo", body)
        for path in ("/demos/../styles.json", "/demos/%2e%2e/index.html",
                     "/demos/bad.js", "/demos/missing.html"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_styles_and_filters(self):
        status, data, mime = self.request("GET", "/api/styles?q=demo&category=example&color=ink&framework=react")
        self.assertEqual(status, 200)
        self.assertIn("application/json", mime)
        result = json.loads(data)
        self.assertEqual(len(result["styles"]), 1)
        self.assertEqual(result["facets"]["colors"], ["ink"])
        self.assertEqual(result["facets"]["vibes"], ["example"])
        self.assertEqual(result["facets"]["frameworks"], ["html", "react"])
        self.assertEqual(json.loads(self.request("GET", "/api/styles?vibe=missing")[1])["styles"], [])
        self.assertEqual(self.request("GET", "/api/styles/demo")[0], 200)
        self.assertEqual(self.request("GET", "/api/styles/missing")[0], 404)

    def test_health(self):
        status, data, _ = self.request("GET", "/api/health")
        self.assertEqual(status, 200)
        body = json.loads(data.decode("utf-8"))
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["styles_count"], 1)
        self.assertEqual(body["screenshots_count"], 0)

    def test_backlog(self):
        path = self.data.parent / "backlog_urls.json"
        try:
            self.assertEqual(json.loads(self.request("GET", "/api/backlog")[1]),
                             {"items": [], "counts": {"total": 0, "published": 0, "pending": 0}})
            items = [{"status": "published"}, {"status": "pending"}]
            path.write_text(json.dumps({"items": items}), encoding="utf-8")
            status, data, _ = self.request("GET", "/api/backlog")
            self.assertEqual(status, 200)
            self.assertEqual(json.loads(data), {"items": items, "counts": {"total": 2, "published": 1, "pending": 1}})
        finally:
            path.unlink(missing_ok=True)

    def test_starter_html(self):
        status, data, mime = self.request("GET", "/api/styles/demo/starter-html?goal=%3Cscript%3Ealert(1)%3C%2Fscript%3E")
        self.assertEqual(status, 200)
        self.assertEqual(mime, "text/html; charset=utf-8")
        self.assertIn(b"&lt;script&gt;alert(1)&lt;/script&gt;", data)
        self.assertNotIn(b"<script>", data)
        self.assertIn(load_guardrails()["mandatory_prompt_footer"].encode("utf-8"), data)
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            conn.request("GET", "/api/styles/demo/starter-html?download=1")
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Content-Disposition"), 'attachment; filename="demo-starter.html"')
            response.read()
        finally:
            conn.close()
        status, data, _ = self.request("GET", "/api/styles/missing/starter-html")
        self.assertEqual(status, 404)
        self.assertEqual(json.loads(data), {"error": "Style not found"})

    def test_starter_render_escaping_and_archetypes(self):
        style = sample_style()
        style["name"] = '<img src=x onerror="alert(1)">'
        style["palette"]["bg"] = '</style><script>alert(1)</script>'
        for archetype, css in ARCHETYPES.items():
            style["layout_archetype"] = archetype
            result = render_starter_html(style, "<script>'x'</script>")
            self.assertIn(css, result)
            self.assertIn('&lt;img src=x onerror=&quot;alert(1)&quot;&gt;', result)
            self.assertIn('&lt;script&gt;&#x27;x&#x27;&lt;/script&gt;', result)
            self.assertNotIn('<script>', result)
            self.assertIn('--bg: #f5f5f5;', result)

    def test_compliance_generate_and_feedback(self):
        status, data, _ = self.request("GET", "/api/compliance")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(data)["mandatory_prompt_footer"], load_guardrails()["mandatory_prompt_footer"])
        status, data, _ = self.post("/api/generate-prompt", {"style_id": "demo", "project_goal": "example"})
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(data)["compliance_checked"])
        self.assertEqual(self.post("/api/generate-prompt", {"style_id": "missing", "project_goal": "example"})[0], 404)
        self.assertEqual(self.post("/api/generate-prompt", {"style_id": "demo", "project_goal": ""})[0], 400)
        self.assertEqual(self.post("/api/generate-prompt", {"style_id": "demo", "project_goal": "example", "mode": "wrong"})[0], 400)
        self.assertEqual(self.post("/api/feedback", {"type": "suggestion", "message": "example"})[0], 201)
        self.assertEqual(json.loads(self.feedback.read_text(encoding="utf-8").splitlines()[-1])["message"], "example")
        self.assertEqual(self.post("/api/feedback", {"type": "bad", "message": "example"})[0], 400)
        self.assertEqual(self.request("POST", "/api/feedback", b"{")[0], 400)
        self.assertEqual(self.request("GET", "/unknown")[0], 404)
        self.assertEqual(self.post("/unknown", {})[0], 404)


class EngagementTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.data = root / "styles.json"
        styles = [dict(sample_style(), id=name) for name in ("first", "second", "third", "fourth")]
        self.data.write_text(json.dumps({"styles": styles}), encoding="utf-8")
        self.engagement = root / "nested" / "engagement.json"
        self.server = create_server("127.0.0.1", 0, self.data, engagement_file=self.engagement)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()
        self.tmp.cleanup()

    def request(self, method, path, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request(method, path, None if body is None else json.dumps(body))
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_like_and_view(self):
        like = "/api/styles/first/like"
        self.assertEqual(self.request("POST", like), (200, {"id": "first", "likes": 1}))
        self.assertEqual(self.request("POST", like, {}), (200, {"id": "first", "likes": 2}))
        self.assertEqual(self.request("POST", like, {"delta": -1})[1]["likes"], 1)
        self.assertEqual(self.request("POST", like, {"delta": -1})[1]["likes"], 0)
        self.assertEqual(self.request("POST", like, {"delta": -1})[1]["likes"], 0)
        for delta in (0, 2, True, 1.0, "1", None):
            self.assertEqual(self.request("POST", like, {"delta": delta})[0], 400)
        self.assertEqual(self.request("POST", "/api/styles/first/view"), (200, {"id": "first", "views": 1}))
        for action in ("like", "view"):
            self.assertEqual(self.request("POST", "/api/styles/missing/" + action),
                             (404, {"error": "Style not found"}))
        self.assertEqual(json.loads(self.engagement.read_text(encoding="utf-8")),
                         {"first": {"likes": 0, "views": 1}})

    def test_popular_sort_and_defaults(self):
        self.request("POST", "/api/styles/second/view")
        self.request("POST", "/api/styles/third/like")
        self.request("POST", "/api/styles/fourth/like")
        self.request("POST", "/api/styles/fourth/view")
        styles = self.request("GET", "/api/styles?sort=popular")[1]["styles"]
        self.assertEqual([s["id"] for s in styles], ["fourth", "third", "second", "first"])
        self.assertEqual((styles[-1]["likes"], styles[-1]["views"]), (0, 0))
        self.assertEqual([s["id"] for s in self.request("GET", "/api/styles?sort=latest")[1]["styles"]],
                         ["first", "second", "third", "fourth"])
        self.request("POST", "/api/styles/third/view")
        styles = self.request("GET", "/api/styles?sort=popular")[1]["styles"]
        self.assertEqual([s["id"] for s in styles[:2]], ["third", "fourth"])
        self.assertNotIn("likes", json.loads(self.data.read_text(encoding="utf-8"))["styles"][0])

    def test_concurrent_updates(self):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.request("POST", "/api/styles/first/view"), range(20)))
        self.assertTrue(all(status == 200 for status, _ in results))
        self.assertEqual(json.loads(self.engagement.read_text(encoding="utf-8"))["first"]["views"], 20)


class IngestTests(unittest.TestCase):
    def test_ssrf(self):
        for url in ("http://localhost", "http://127.0.0.1", "http://192.168.1.1", "file:///etc/passwd"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                fetch_site_signals(url)
        with patch("ingest_site.socket.getaddrinfo", return_value=[(2, 1, 6, "", ("8.8.8.8", 80)), (2, 1, 6, "", ("127.0.0.1", 80))]):
            with self.assertRaises(ValueError):
                fetch_site_signals("http://example.com")

    def test_extract_and_classify(self):
        signals = _extract('<title>Design studio</title><meta property="og:description" content="creative"><meta name="theme-color" content="#101010"><style>p{color:#abcdef;background:#abcdef}</style>')
        self.assertEqual(signals["title"], "Design studio")
        self.assertEqual(signals["description"], "creative")
        self.assertEqual(signals["hex_colors"][0], "#abcdef")
        self.assertTrue(signals["is_dark_hint"])
        style = classify_site("https://example.com", signals)
        self.assertEqual(style["category"], "\u521b\u610f\u4e0e\u827a\u672f")
        self.assertEqual(validate_style(style), [])
        with patch("ingest_site._api_key", return_value="key"), patch("ingest_site._rewrite", side_effect=OSError):
            self.assertEqual(validate_style(classify_site("https://example.com", signals, True)), [])

    def test_dedup_and_atomic_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "styles.json"
            path.write_text('{"version": 1, "styles": []}', encoding="utf-8")
            fetcher = lambda url: {"title": "data", "hex_colors": []}
            with patch("ingest_site.os.replace", wraps=__import__("os").replace) as replace:
                style, existed = ingest_url("https://example.com", path, fetcher=fetcher)
                self.assertFalse(existed)
                same, existed = ingest_url("https://EXAMPLE.com/", path, fetcher=fetcher)
                self.assertTrue(existed)
                self.assertEqual(style, same)
                self.assertEqual(replace.call_count, 1)
            self.assertEqual(len(json.loads(path.read_text(encoding="utf-8"))["styles"]), 1)

    def test_ingest_http(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "styles.json"
            path.write_text('{"styles": []}', encoding="utf-8")
            server = create_server("127.0.0.1", 0, path)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with patch("ingest_site.fetch_site_signals", return_value={"title": "tools"}):
                    def post(url):
                        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                        conn.request("POST", "/api/ingest", json.dumps({"url": url}), {"Content-Type": "application/json"})
                        response = conn.getresponse()
                        result = response.status, json.loads(response.read())
                        conn.close()
                        return result
                    self.assertEqual(post("https://example.com")[0], 201)
                    status, result = post("https://example.com/")
                    self.assertEqual(status, 200)
                    self.assertTrue(result["already_existed"])
                    self.assertEqual(post("file:///etc/passwd")[0], 400)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


class StudioTests(unittest.TestCase):
    def test_studio_page_and_generate_endpoint(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            data = tmp_path / "styles.json"
            web = tmp_path / "web"
            web.mkdir()
            (web / "studio.html").write_text("<!doctype html><html><body>Studio</body></html>", encoding="utf-8")
            style = {
                "id": "demo-studio",
                "name": "Demo Studio Style",
                "category": "example",
                "vibes": ["minimal"],
                "color_group": "ink",
                "frameworks": ["html"],
                "summary": "Clean test style",
                "layout_archetype": "swiss",
                "palette": {"bg": "#f8f7f9", "surface": "#ffffff", "text": "#111111", "muted": "#666666", "accent": "#ea4c89", "border": "#e7e7e9"},
                "typography": {"heading": "Sans", "body": "Sans", "scale": "1.2"},
                "anti_ai_rules": ["No neon"],
                "design_spec_prompt": "Clean swiss layout",
                "preview_mockup": {"brand": "Demo"},
                "references": [],
            }
            data.write_text(json.dumps({"version": 1, "styles": [style]}, ensure_ascii=False), encoding="utf-8")
            server = create_server("127.0.0.1", 0, data, web)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                conn.request("GET", "/studio")
                res = conn.getresponse()
                body = res.read().decode("utf-8")
                conn.close()
                self.assertEqual(res.status, 200)
                self.assertIn("Studio", body)

                def post_studio(payload):
                    c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
                    c.request("POST", "/api/studio/generate-html", json.dumps(payload), {"Content-Type": "application/json"})
                    r = c.getresponse()
                    out = r.status, json.loads(r.read())
                    c.close()
                    return out

                # 404 unknown style
                st, _ = post_studio({"style_id": "missing", "project_goal": "Demo"})
                self.assertEqual(st, 404)

                # 400 empty input
                st, _ = post_studio({"style_id": style["id"]})
                self.assertEqual(st, 400)

                # 400 banned term
                st, err = post_studio({"style_id": style["id"], "project_goal": "1:1复刻网站"})
                self.assertEqual(st, 400)
                self.assertIn("banned term", err["error"])

                # 400 invalid provider
                st, _ = post_studio({"style_id": style["id"], "project_goal": "Coffee", "provider": "unknown"})
                self.assertEqual(st, 400)

                # 200 mocked generation
                mocked = {"html": "<!doctype html><html><body>OK</body></html>", "provider": "deepseek", "model": "deepseek-chat", "duration_sec": 1.2, "usage": {}}
                with patch("server.generate_studio_html", return_value=mocked):
                    st, out = post_studio({"style_id": style["id"], "project_goal": "Coffee shop", "provider": "deepseek"})
                self.assertEqual(st, 200)
                self.assertEqual(out["provider"], "deepseek")
                self.assertIn("OK", out["html"])
            finally:
                server.shutdown()
                server.server_close()
                thread.join()


if __name__ == "__main__":
    unittest.main()

