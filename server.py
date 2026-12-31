"""Threaded standard-library HTTP server for UI Prompt Hub."""
import argparse
import json
import os
import tempfile
import re
import threading
import time
from collections import defaultdict, deque
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from billing_store import BillingStore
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


def create_server(host, port, data_file=None, web_dir=None, feedback_file=None, engagement_file=None, billing_db=None):
    data_path = Path(data_file) if data_file is not None else ROOT / "data" / "styles.json"
    backlog_path = data_path.parent / "backlog_urls.json"
    web_root = (Path(web_dir) if web_dir is not None else ROOT / "web").resolve()
    feedback_path = Path(feedback_file) if feedback_file is not None else ROOT / "data" / "feedback.jsonl"
    feedback_lock = threading.Lock()
    engagement_path = Path(engagement_file) if engagement_file is not None else ROOT / "data" / "engagement.json"
    engagement_lock = threading.Lock()
    billing_path = Path(billing_db) if billing_db is not None else data_path.parent / "billing.db"
    billing = BillingStore(billing_path)
    studio_rate_lock = threading.Lock()
    studio_hits = defaultdict(deque)
    guest_daily_hits = defaultdict(deque)
    STUDIO_LIMIT_PER_HOUR = 20
    GUEST_LIMIT_PER_DAY = 2
    SESSION_COOKIE = "vd_session"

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
        def json_response(self, status, value, set_cookie=None):
            data = json.dumps(value, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            if set_cookie:
                self.send_header("Set-Cookie", set_cookie)
            self.end_headers()
            self.wfile.write(data)

        def get_session_token(self):
            raw = self.headers.get("Cookie", "")
            if not raw:
                return None
            jar = SimpleCookie()
            try:
                jar.load(raw)
            except Exception:
                return None
            morsel = jar.get(SESSION_COOKIE)
            return morsel.value if morsel else None

        def current_user(self):
            return billing.get_user_by_session(self.get_session_token())

        def make_session_cookie(self, token):
            return f"{SESSION_COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"

        def clear_session_cookie(self):
            return f"{SESSION_COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"

        def error_json(self, status, message, extra=None):
            payload = {"error": message}
            if isinstance(extra, dict):
                payload.update(extra)
            self.json_response(status, payload)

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
                      "/pricing": ("pricing.html", "text/html"),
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
            if path == "/api/auth/me":
                user = self.current_user()
                client_ip = self.client_address[0] if self.client_address else "unknown"
                now = time.monotonic()
                with studio_rate_lock:
                    gb = guest_daily_hits[client_ip]
                    while gb and now - gb[0] > 86400:
                        gb.popleft()
                    guest_remaining = max(0, GUEST_LIMIT_PER_DAY - len(gb))
                return self.json_response(200, {
                    "user": user,
                    "guest_limit": GUEST_LIMIT_PER_DAY,
                    "guest_remaining": guest_remaining,
                })
            if path == "/api/billing/plans":
                return self.json_response(200, {"plans": billing.list_plans()})
            if path == "/api/billing/ledger":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录")
                return self.json_response(200, {"ledger": billing.get_user_ledger(user["id"])})
            if path == "/api/billing/orders":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录")
                return self.json_response(200, {"orders": billing.get_user_orders(user["id"])})
            if path == "/api/admin/overview":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录")
                if not user.get("is_admin"):
                    return self.error_json(403, "仅管理员可访问")
                return self.json_response(200, billing.admin_overview())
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
            if path == "/api/auth/logout":
                billing.logout(self.get_session_token())
                return self.json_response(200, {"ok": True}, set_cookie=self.clear_session_cookie())
            order_action = re.fullmatch(r"/api/admin/orders/([^/]+)/(approve|reject)", path)
            if order_action:
                order_id, action = order_action.groups()
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录")
                if not user.get("is_admin"):
                    return self.error_json(403, "仅管理员可审核订单")
                try:
                    if action == "approve":
                        order, target_user, already = billing.approve_order(order_id, admin_name=user["username"])
                        return self.json_response(200, {
                            "order": order,
                            "user": target_user,
                            "already_approved": already,
                        })
                    order = billing.reject_order(order_id, admin_name=user["username"])
                    return self.json_response(200, {"order": order})
                except ValueError as exc:
                    return self.error_json(400, str(exc))
            if path not in (
                "/api/generate-prompt",
                "/api/feedback",
                "/api/ingest",
                "/api/studio/generate-html",
                "/api/auth/register",
                "/api/auth/login",
                "/api/billing/redeem",
                "/api/billing/payment-notice",
                "/api/admin/codes",
                "/api/admin/grant",
            ):
                return self.error_json(404, "Not found")
            try:
                body = self.read_body()
            except ValueError as exc:
                self.close_connection = True
                return self.error_json(400, str(exc))
            if path == "/api/auth/register":
                try:
                    user, token = billing.register(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                        str(body.get("display_name") or body.get("name") or ""),
                        str(body.get("job_role") or body.get("role") or "独立开发者"),
                    )
                except ValueError as exc:
                    return self.error_json(400, str(exc))
                return self.json_response(201, {"user": user}, set_cookie=self.make_session_cookie(token))
            if path == "/api/auth/login":
                try:
                    user, token = billing.login(
                        str(body.get("username") or ""),
                        str(body.get("password") or ""),
                    )
                except ValueError as exc:
                    return self.error_json(401, str(exc))
                return self.json_response(200, {"user": user}, set_cookie=self.make_session_cookie(token))
            if path == "/api/billing/payment-notice":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录或注册账号后再提交支付通知")
                try:
                    order, duplicate = billing.create_payment_notice(
                        user_id=user["id"],
                        plan_id=str(body.get("plan_id") or "").strip(),
                        idempotency_key=body.get("idempotency_key") or self.headers.get("Idempotency-Key"),
                        remark=str(body.get("remark") or user["username"]),
                    )
                except ValueError as exc:
                    return self.error_json(400, str(exc))
                return self.json_response(200 if duplicate else 201, {"order": order, "duplicate": duplicate})
            if path == "/api/billing/redeem":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录后再兑换")
                try:
                    updated, receipt = billing.redeem_code(user["id"], str(body.get("code") or ""))
                except ValueError as exc:
                    return self.error_json(400, str(exc))
                return self.json_response(200, {"user": updated, "receipt": receipt})
            if path == "/api/admin/codes":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录")
                if not user.get("is_admin"):
                    return self.error_json(403, "仅管理员可生成卡密")
                try:
                    codes = billing.create_redeem_codes(
                        created_by=user["username"],
                        plan_id=str(body.get("plan_id") or "creator").strip(),
                        count=body.get("count", 1),
                        credits=body.get("credits"),
                        pro_days=body.get("pro_days"),
                    )
                except ValueError as exc:
                    return self.error_json(400, str(exc))
                return self.json_response(201, {"codes": codes})
            if path == "/api/admin/grant":
                user = self.current_user()
                if user is None:
                    return self.error_json(401, "请先登录")
                if not user.get("is_admin"):
                    return self.error_json(403, "仅管理员可操作")
                try:
                    updated = billing.admin_grant_credits(
                        str(body.get("username") or ""),
                        credits=body.get("credits", 0),
                        pro_days=body.get("pro_days", 0),
                        admin_name=user["username"],
                        idempotency_key=body.get("idempotency_key") or self.headers.get("Idempotency-Key"),
                    )
                except ValueError as exc:
                    return self.error_json(400, str(exc))
                return self.json_response(200, {"user": updated})
            if path == "/api/studio/generate-html":
                user = self.current_user()
                is_admin = bool(user and user.get("is_admin"))
                client_ip = self.client_address[0] if self.client_address else "unknown"
                now = time.monotonic()
                if not is_admin:
                    with studio_rate_lock:
                        bucket = studio_hits[client_ip]
                        while bucket and now - bucket[0] > 3600:
                            bucket.popleft()
                        if len(bucket) >= STUDIO_LIMIT_PER_HOUR:
                            return self.error_json(429, "Rate limit exceeded (max 20 studio generations per hour)")
                        if user is None:
                            gb = guest_daily_hits[client_ip]
                            while gb and now - gb[0] > 86400:
                                gb.popleft()
                            if len(gb) >= GUEST_LIMIT_PER_DAY:
                                return self.error_json(
                                    402,
                                    "游客今日 2 次免费体验已用完，请登录领取 3 点或前往充值",
                                    {"code": "GUEST_LIMIT_REACHED"},
                                )
                        bucket.append(now)
                if user is not None and not is_admin and not billing.has_studio_credit(user["id"]):
                    return self.error_json(
                        402,
                        "当前账户点数不足，请前往充值中心兑换卡密",
                        {"code": "INSUFFICIENT_CREDITS"},
                    )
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
                mode = str(body.get("mode") or "describe").strip()
                reserved_credit = False
                quota_user = user
                if user is not None:
                    try:
                        quota_user, reserved_credit = billing.reserve_studio_credit(user["id"], style_id=style_id, mode=mode)
                    except PermissionError as exc:
                        return self.error_json(402, str(exc), {"code": "INSUFFICIENT_CREDITS"})
                try:
                    result = generate_studio_html(
                        style=style,
                        mode=mode,
                        project_goal=project_goal,
                        user_input=user_input,
                        preserve_copy=bool(body.get("preserve_copy", True)),
                        provider=str(body.get("provider") or "deepseek").strip(),
                        previous_html=previous_html,
                        refine_instruction=refine_instruction,
                    )
                except ValueError as exc:
                    if reserved_credit:
                        billing.refund_studio_credit(user["id"], style_id=style_id, reason=str(exc)[:80])
                    return self.error_json(400, str(exc))
                except RuntimeError as exc:
                    if reserved_credit:
                        billing.refund_studio_credit(user["id"], style_id=style_id, reason=str(exc)[:80])
                    return self.error_json(502, str(exc))
                if user is not None:
                    result["quota"] = quota_user
                else:
                    with studio_rate_lock:
                        gb = guest_daily_hits[client_ip]
                        gb.append(time.monotonic())
                        guest_remaining = max(0, GUEST_LIMIT_PER_DAY - len(gb))
                    result["guest_remaining"] = guest_remaining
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
