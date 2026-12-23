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
        cls.server = create_server("127.0.0.1", 0, cls.data, cls.web, cls.feedback)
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
        for path in ("/", "/styles.css", "/app.js"):
            self.assertEqual(self.request("GET", path)[0], 200)
        for path in ("/../styles.json", "/%2e%2e/styles.json", "/%2f..%2fstyles.json", "/web/index.html"):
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


if __name__ == "__main__":
    unittest.main()

