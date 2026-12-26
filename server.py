"""Threaded standard-library HTTP server for UI Prompt Hub."""
import argparse
import json
import os
import tempfile
import re
import threading
import time
from collections import defaultdict, deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from compliance.validator import load_guardrails
from prompt_engine import generate_prompt
from ingest_site import ingest_url
from starter_html import render_starter_html
from studio_engine import generate_studio_html

ROOT = Path(__file__).resolve().parent
MAX_BODY = 1024 * 1024
SCREENSHOT_RE = re.compile(r"^[a-zA-Z0-9._-]+\.(png|jpg|jpeg|webp)$")
DEMO_RE = re.compile(r"^[a-zA-Z0-9_-]+\.html$")
SCREENSHOT_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


def create_server(host, port, data_file=None, web_dir=None, feedback_file=None, engagement_file=None):
    data_path = Path(data_file) if data_file is not None else ROOT / "data" / "styles.json"
    backlog_path = data_path.parent / "backlog_urls.json"
    web_root = (Path(web_dir) if web_dir is not None else ROOT / "web").resolve()
    feedback_path = Path(feedback_file) if feedback_file is not None else ROOT / "data" / "feedback.jsonl"
    feedback_lock = threading.Lock()
    engagement_path = Path(engagement_file) if engagement_file is not None else ROOT / "data" / "engagement.json"
    engagement_lock = threading.Lock()
    studio_rate_lock = threading.Lock()
    studio_hits = defaultdict(deque)
    STUDIO_LIMIT_PER_HOUR = 20

    def read_engagement():
        try:
            with engagement_path.open(encoding="utf-8") as stream:
                data = json.load(stream)
        except FileNotFoundError:
            return {}
        if not isinstance(data, dict) or any(
            not isinstance(value, dict) or any(
                type(value.get(key)) is not int or value[key] < 0 for key in ("likes", "views")
            ) for value in data.values()
        ):
            raise ValueError("invalid engagement database")
        return data

    def write_engagement(data):
        engagement_path.parent.mkdir(parents=True, exist_ok=True)
        temp_name = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=engagement_path.parent,
                                             delete=False) as stream:
                temp_name = stream.name
                json.dump(data, stream, ensure_ascii=False)
            os.replace(temp_name, engagement_path)
        finally:
            if temp_name is not None:
                Path(temp_name).unlink(missing_ok=True)

    class Handler(BaseHTTPRequestHandler):
        def json_response(self, status, value):
            data = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def error_json(self, status, message):
            self.json_response(status, {"error": message})

        def read_styles(self):
            with data_path.open(encoding="utf-8") as stream:
                data = json.load(stream)
            if not isinstance(data, dict) or not isinstance(data.get("styles"), list):
                raise ValueError("invalid style database")
            return data["styles"]

        def read_body(self):
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdigit():
                raise ValueError("valid Content-Length required")
            length = int(lengths[0])
            if length <= 0 or length > MAX_BODY:
                raise ValueError("invalid Content-Length")
            if self.headers.get("Transfer-Encoding"):
                raise ValueError("Transfer-Encoding is not supported")
            content = self.rfile.read(length)
            if len(content) != length:
                raise ValueError("incomplete request body")
            try:
                body = json.loads(content.decode("utf-8"))
            except (UnicodeDecodeError, ValueError) as exc:
                raise ValueError("invalid JSON body") from exc
            if not isinstance(body, dict):
                raise ValueError("JSON body must be an object")
            return body

        def do_GET(self):
            parts = urlsplit(self.path)
            path = unquote(parts.path)
            static = {"/": ("index.html", "text/html"),
                      "/studio": ("studio.html", "text/html"),
                      "/styles.css": ("styles.css", "text/css"),
                      "/app.js": ("app.js", "text/javascript")}
            if path in static:
                name, mime = static[path]
                file = (web_root / name).resolve()
                if not file.is_relative_to(web_root) or not file.is_file():
                    return self.error_json(404, "Not found")
                try:
                    data = file.read_bytes()
                except OSError:
                    return self.error_json(404, "Not found")
                self.send_response(200)
                self.send_header("Content-Type", mime + "; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path.startswith("/screenshots/"):
                filename = path[len("/screenshots/"):]
                if not SCREENSHOT_RE.match(filename) or ".." in filename:
                    return self.error_json(404, "Not found")
                shots_root = (web_root / "screenshots").resolve()
                file = (shots_root / filename).resolve()
                if not file.is_relative_to(shots_root) or not file.is_file():
                    return self.error_json(404, "Not found")
                try:
                    data = file.read_bytes()
                except OSError:
                    return self.error_json(404, "Not found")
                mime = SCREENSHOT_MIME.get(file.suffix.lower(), "application/octet-stream")
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(data)
                return
            if path.startswith("/demos/"):
                filename = path[len("/demos/"):]
                if not DEMO_RE.match(filename) or ".." in filename:
                    return self.error_json(404, "Not found")
                demos_root = (web_root / "demos").resolve()
                file = (demos_root / filename).resolve()
                if not file.is_relative_to(demos_root) or not file.is_file():
                    return self.error_json(404, "Not found")
                try:
                    data = file.read_bytes()
                except OSError:
                    return self.error_json(404, "Not found")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-cache")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; font-src data:;",
                )
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/backlog":
                try:
                    if backlog_path.exists():
                        with backlog_path.open(encoding="utf-8") as stream:
                            backlog = json.load(stream)
                        items = backlog.get("items") if isinstance(backlog, dict) else None
                        if not isinstance(items, list):
                            raise ValueError("invalid backlog")
                    else:
                        items = []
                except (OSError, ValueError):
                    return self.error_json(500, "Backlog unavailable")
                published = sum(isinstance(item, dict) and item.get("status") == "published" for item in items)
                pending = sum(isinstance(item, dict) and item.get("status") == "pending" for item in items)
                return self.json_response(200, {"items": items, "counts": {"total": len(items), "published": published, "pending": pending}})
            if path == "/api/health":
                try:
                    styles = self.read_styles()
                except (OSError, ValueError):
                    return self.error_json(500, "Style database unavailable")
                shots_count = sum(1 for s in styles if isinstance(s, dict) and s.get("screenshot"))
                return self.json_response(200, {
                    "status": "ok",
                    "styles_count": len(styles),
                    "screenshots_count": shots_count,
                })
            if path == "/api/compliance":
                policy = load_guardrails()
                return self.json_response(200, {k: policy[k] for k in
                    ("policy_name", "mandatory_prompt_footer", "site_disclaimer")})
            if path == "/api/styles" or path.startswith("/api/styles/"):
                try:
                    styles = self.read_styles()
                except (OSError, ValueError):
                    return self.error_json(500, "Style database unavailable")
                if path != "/api/styles":
                    style_id = path[len("/api/styles/"):]
                    starter = style_id.endswith("/starter-html")
                    if starter:
                        style_id = style_id[:-len("/starter-html")]
                    style = next((s for s in styles if isinstance(s, dict) and s.get("id") == style_id), None)
                    if starter:
                        if style is None:
                            return self.error_json(404, "Style not found")
                        params = parse_qs(parts.query, keep_blank_values=True)
                        data = render_starter_html(style, params.get("goal", [""])[0]).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        if params.get("download", [""])[0] == "1":
                            safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", style_id) or "style"
                            self.send_header("Content-Disposition", f'attachment; filename="{safe_id}-starter.html"')
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    return self.json_response(200, {"style": style}) if style is not None else self.error_json(404, "Style not found")
                params = parse_qs(parts.query, keep_blank_values=True)
                def matches(style):
                    if not isinstance(style, dict):
                        return False
                    q = params.get("q", [""])[0].casefold()
                    if q and q not in json.dumps(style, ensure_ascii=False).casefold():
                        return False
                    for param, field in (("category", "category"), ("color", "color_group"),
                                         ("vibe", "vibes"), ("framework", "frameworks")):
                        value = params.get(param, [""])[0]
                        item = style.get(field, "")
                        if value and (value not in item if isinstance(item, list) else value != item):
                            return False
                    return True
                facets = {}
                for name, field in (("categories", "category"), ("colors", "color_group"),
                                    ("vibes", "vibes"), ("frameworks", "frameworks")):
                    values = set()
                    for style in styles:
                        if not isinstance(style, dict):
                            continue
                        value = style.get(field)
                        if isinstance(value, str) and value:
                            values.add(value)
                        elif isinstance(value, list):
                            values.update(x for x in value if isinstance(x, str) and x)
                    facets[name] = sorted(values)
                try:
                    with engagement_lock:
                        engagement = read_engagement()
                except (OSError, ValueError):
                    return self.error_json(500, "Engagement database unavailable")
                results = [{**s, **engagement.get(s.get("id"), {"likes": 0, "views": 0})}
                           for s in styles if matches(s)]
                if params.get("sort", [""])[0] == "popular":
                    results.sort(key=lambda s: (s["likes"], s["views"]), reverse=True)
                return self.json_response(200, {"styles": results, "facets": facets})
            return self.error_json(404, "Not found")

        def do_POST(self):
            path = unquote(urlsplit(self.path).path)
            interaction = re.fullmatch(r"/api/styles/([^/]+)/(like|view)", path)
            if interaction:
                style_id, action = interaction.groups()
                try:
                    styles = self.read_styles()
                except (OSError, ValueError):
                    return self.error_json(500, "Style database unavailable")
                if not any(isinstance(s, dict) and s.get("id") == style_id for s in styles):
                    return self.error_json(404, "Style not found")
                delta = 1
                if action == "like":
                    lengths = self.headers.get_all("Content-Length", [])
                    if self.headers.get("Transfer-Encoding") or (lengths and lengths != ["0"]):
                        try:
                            body = self.read_body()
                        except ValueError as exc:
                            self.close_connection = True
                            return self.error_json(400, str(exc))
                        delta = body.get("delta", 1)
                    if type(delta) is not int or delta not in (1, -1):
                        return self.error_json(400, "Invalid delta")
                try:
                    with engagement_lock:
                        engagement = read_engagement()
                        counts = engagement.setdefault(style_id, {"likes": 0, "views": 0})
                        field = "likes" if action == "like" else "views"
                        counts[field] = max(0, counts[field] + delta)
                        write_engagement(engagement)
                        count = counts[field]
                except (OSError, ValueError):
                    return self.error_json(500, "Engagement database unavailable")
                return self.json_response(200, {"id": style_id, field: count})
            if path not in ("/api/generate-prompt", "/api/feedback", "/api/ingest", "/api/studio/generate-html"):
                return self.error_json(404, "Not found")
            try:
                body = self.read_body()
            except ValueError as exc:
                self.close_connection = True
                return self.error_json(400, str(exc))
            if path == "/api/studio/generate-html":
                client_ip = self.client_address[0] if self.client_address else "unknown"
                now = time.monotonic()
                with studio_rate_lock:
                    bucket = studio_hits[client_ip]
                    while bucket and now - bucket[0] > 3600:
                        bucket.popleft()
                    if len(bucket) >= STUDIO_LIMIT_PER_HOUR:
                        return self.error_json(429, "Rate limit exceeded (max 20 studio generations per hour)")
                    bucket.append(now)
                style_id = body.get("style_id")
                if not isinstance(style_id, str) or not style_id:
                    return self.error_json(400, "style_id is required")
                try:
                    styles = self.read_styles()
                except (OSError, ValueError):
                    return self.error_json(500, "Style database unavailable")
                style = next((s for s in styles if isinstance(s, dict) and s.get("id") == style_id), None)
                if style is None:
                    return self.error_json(404, "Style not found")
                project_goal = str(body.get("project_goal") or "").strip()
                user_input = str(body.get("user_input") or "").strip()
                previous_html = str(body.get("previous_html") or "").strip()
                refine_instruction = str(body.get("refine_instruction") or "").strip()
                if not (previous_html and refine_instruction) and not project_goal and not user_input:
                    return self.error_json(400, "请先填写项目定位或口述/粘贴页面内容")
                try:
                    result = generate_studio_html(
                        style=style,
                        mode=str(body.get("mode") or "describe").strip(),
                        project_goal=project_goal,
                        user_input=user_input,
                        preserve_copy=bool(body.get("preserve_copy", True)),
                        provider=str(body.get("provider") or "deepseek").strip(),
                        previous_html=previous_html,
                        refine_instruction=refine_instruction,
                    )
                except ValueError as exc:
                    return self.error_json(400, str(exc))
                except RuntimeError as exc:
                    return self.error_json(502, str(exc))
                return self.json_response(200, result)
            if path == "/api/ingest":
                try:
                    style, existed = ingest_url(body.get("url"), data_path, body.get("use_ai", False))
                except (ValueError, OSError) as exc:
                    return self.error_json(400, str(exc))
                return self.json_response(200 if existed else 201, {"style": style, "already_existed": existed})
            if path == "/api/feedback":
                if (body.get("type") not in ("takedown", "suggestion") or
                    not isinstance(body.get("message"), str) or not body["message"].strip() or
                    any(not isinstance(body.get(k, ""), str) for k in ("style_id", "contact"))):
                    return self.error_json(400, "Invalid feedback")
                try:
                    with feedback_lock:
                        feedback_path.parent.mkdir(parents=True, exist_ok=True)
                        with feedback_path.open("a", encoding="utf-8", newline="\n") as stream:
                            stream.write(json.dumps(body, ensure_ascii=False) + "\n")
                except OSError:
                    return self.error_json(500, "Unable to save feedback")
                return self.json_response(201, {"received": True})
            style_id = body.get("style_id")
            if not isinstance(style_id, str) or not style_id:
                return self.error_json(400, "style_id is required")
            try:
                styles = self.read_styles()
            except (OSError, ValueError):
                return self.error_json(500, "Style database unavailable")
            style = next((s for s in styles if isinstance(s, dict) and s.get("id") == style_id), None)
            if style is None:
                return self.error_json(404, "Style not found")
            try:
                result = generate_prompt(style, body.get("project_goal"), body.get("mode", "new"),
                                         body.get("framework", "html"), body.get("existing_notes", ""),
                                         body.get("use_ai", False))
            except ValueError as exc:
                return self.error_json(400, str(exc))
            return self.json_response(200, result)

    return ThreadingHTTPServer((host, port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args()
    server = create_server(args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
