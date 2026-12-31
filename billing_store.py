"""Zero-dependency SQLite auth, credit ledger, redeem codes, and admin store."""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

USERNAME_RE = re.compile(r"^[a-zA-Z0-9_.-]{2,32}$")
SESSION_TTL_SECONDS = 30 * 24 * 3600
SIGNUP_FREE_CREDITS = 3
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
DEFAULT_ADMIN_USERS = "chxz"

PLANS: dict[str, dict[str, Any]] = {
    "starter": {
        "id": "starter",
        "name": "体验包",
        "price_cny": 9.9,
        "credits": 30,
        "pro_days": 0,
        "badge": "",
        "description": "适合轻量试水，30 次 AI 网页生成或精修。",
        "features": ["30 点 AI 设计额度", "永久有效，不过期", "失败自动退点不扣费", "解锁全部风格模板与导出"],
    },
    "creator": {
        "id": "creator",
        "name": "创作包",
        "price_cny": 29.9,
        "credits": 120,
        "pro_days": 0,
        "badge": "最受欢迎",
        "description": "独立开发者主力包，折合约 ¥0.25/次。",
        "features": ["120 点 AI 设计额度", "支持多轮对话精修", "永久有效，可叠加兑换", "失败自动退点不扣费"],
    },
    "pro_monthly": {
        "id": "pro_monthly",
        "name": "Pro 月卡",
        "price_cny": 49.0,
        "credits": 300,
        "pro_days": 30,
        "badge": "Pro 推荐",
        "description": "高频创作与团队打样，30 天 Pro 身份 + 300 点额度。",
        "features": ["300 点 AI 设计额度", "30 天 Pro 会员标识", "多轮精修与历史版本回滚", "优先支持新风格与工作台能力"],
    },
}


def _hash_password(password: str, salt: bytes | None = None) -> str:
    if salt is None:
        salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return f"pbkdf2_sha256$120000${salt.hex()}${digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    try:
        algo, rounds_s, salt_hex, digest_hex = stored.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        rounds = int(rounds_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except (ValueError, TypeError):
        return False
    actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return hmac.compare_digest(actual, expected)


def _generate_redeem_code() -> str:
    parts = ["".join(secrets.choice(CODE_ALPHABET) for _ in range(4)) for _ in range(3)]
    return "VD-" + "-".join(parts)


def _normalize_username(username: str) -> str:
    return str(username or "").strip().lower()


def _admin_users_set() -> set[str]:
    raw = os.environ.get("ADMIN_USERS", DEFAULT_ADMIN_USERS)
    items = {_normalize_username(x) for x in str(raw).split(",") if x.strip()}
    return items or {"chxz"}


class BillingStore:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.admin_users = _admin_users_set()
        self._init_db()
        self._bootstrap_env_admin()

    @contextlib.contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL,
                    job_role TEXT NOT NULL DEFAULT '独立开发者',
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    credits INTEGER NOT NULL DEFAULT 3,
                    pro_until INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS quota_ledger (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    delta INTEGER NOT NULL,
                    reason TEXT NOT NULL,
                    meta_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS redeem_codes (
                    code TEXT PRIMARY KEY,
                    plan_id TEXT NOT NULL,
                    credits INTEGER NOT NULL,
                    pro_days INTEGER NOT NULL DEFAULT 0,
                    created_by TEXT NOT NULL,
                    used_by INTEGER,
                    used_at INTEGER,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS orders (
                    order_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    plan_id TEXT NOT NULL,
                    amount_cny REAL NOT NULL,
                    credits INTEGER NOT NULL,
                    pro_days INTEGER NOT NULL DEFAULT 0,
                    provider TEXT NOT NULL DEFAULT 'redeem_code',
                    status TEXT NOT NULL DEFAULT 'paid',
                    code TEXT,
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                """
            )

    def _bootstrap_env_admin(self) -> None:
        admin_password = os.environ.get("ADMIN_PASSWORD", "").strip()
        if not admin_password:
            return
        now = int(time.time())
        pw_hash = _hash_password(admin_password)
        with self._lock, self._connect() as conn:
            for uname in sorted(self.admin_users):
                row = conn.execute("SELECT id FROM users WHERE username = ?", (uname,)).fetchone()
                if row:
                    conn.execute(
                        "UPDATE users SET role = 'admin', password_hash = ? WHERE id = ?",
                        (pw_hash, row["id"]),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO users (username, display_name, job_role, password_hash, role, credits, pro_until, created_at)
                        VALUES (?, ?, '管理员', ?, 'admin', 999999, 0, ?)
                        """,
                        (uname, uname, pw_hash, now),
                    )

    @staticmethod
    def _serialize_user(row: sqlite3.Row) -> dict[str, Any]:
        now = int(time.time())
        is_admin = row["role"] == "admin"
        pro_until = int(row["pro_until"] or 0)
        return {
            "id": int(row["id"]),
            "username": str(row["username"]),
            "name": str(row["display_name"]),
            "display_name": str(row["display_name"]),
            "job_role": str(row["job_role"]),
            "role": str(row["role"]),
            "is_admin": is_admin,
            "unlimited": is_admin,
            "credits": int(row["credits"]),
            "pro_until": pro_until,
            "pro_active": is_admin or pro_until > now,
            "created_at": int(row["created_at"]),
        }

    def list_plans(self) -> list[dict[str, Any]]:
        return [dict(v) for v in PLANS.values()]

    def register(self, username: str, password: str, display_name: str = "", job_role: str = "独立开发者") -> tuple[dict[str, Any], str]:
        uname = _normalize_username(username)
        if not USERNAME_RE.fullmatch(uname):
            raise ValueError("用户名需为 2–32 位字母、数字、点、下划线或连字符")
        if not isinstance(password, str) or len(password) < 4 or len(password) > 128:
            raise ValueError("密码长度需在 4–128 位之间")
        disp = str(display_name or uname).strip()[:30] or uname
        jrole = str(job_role or "独立开发者").strip()[:30] or "独立开发者"
        is_admin = uname in self.admin_users
        role = "admin" if is_admin else "user"
        initial_credits = 999999 if is_admin else SIGNUP_FREE_CREDITS
        now = int(time.time())
        pw_hash = _hash_password(password)
        token = secrets.token_urlsafe(32)
        expires_at = now + SESSION_TTL_SECONDS

        with self._lock, self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM users WHERE username = ?", (uname,)).fetchone()
            if exists:
                raise ValueError("该用户名已被注册")
            cur = conn.execute(
                """
                INSERT INTO users (username, display_name, job_role, password_hash, role, credits, pro_until, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (uname, disp, jrole, pw_hash, role, initial_credits, now),
            )
            user_id = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO quota_ledger (user_id, delta, reason, meta_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (
                    user_id,
                    0 if is_admin else initial_credits,
                    "admin_init" if is_admin else "signup_bonus",
                    json.dumps({"role": role}, ensure_ascii=False),
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (token, user_id, expires_at, now),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._serialize_user(row), token

    def login(self, username: str, password: str) -> tuple[dict[str, Any], str]:
        uname = _normalize_username(username)
        if not uname or not isinstance(password, str) or not password:
            raise ValueError("请输入用户名和密码")
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            if row is None or not _verify_password(password, row["password_hash"]):
                raise ValueError("用户名或密码错误")
            if uname in self.admin_users and row["role"] != "admin":
                conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (row["id"],))
                row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            token = secrets.token_urlsafe(32)
            conn.execute(
                "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
                (token, int(row["id"]), now + SESSION_TTL_SECONDS, now),
            )
        return self._serialize_user(row), token

    def logout(self, token: str | None) -> None:
        if not token:
            return
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))

    def get_user_by_session(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.* FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token = ? AND s.expires_at > ?
                """,
                (token, now),
            ).fetchone()
            if row is None:
                return None
            if row["username"] in self.admin_users and row["role"] != "admin":
                conn.execute("UPDATE users SET role = 'admin' WHERE id = ?", (row["id"],))
                row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        return self._serialize_user(row)

    def has_studio_credit(self, user_id: int) -> bool:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT role, credits FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                return False
            return row["role"] == "admin" or int(row["credits"]) >= 1

    def consume_studio_credit(self, user_id: int, style_id: str = "", mode: str = "describe") -> dict[str, Any]:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if row is None:
                raise ValueError("用户不存在")
            if row["role"] == "admin":
                conn.execute(
                    "INSERT INTO quota_ledger (user_id, delta, reason, meta_json, created_at) VALUES (?, 0, 'studio_admin_free', ?, ?)",
                    (user_id, json.dumps({"style_id": style_id, "mode": mode}, ensure_ascii=False), now),
                )
                return self._serialize_user(row)
            cur = conn.execute(
                "UPDATE users SET credits = credits - 1 WHERE id = ? AND credits >= 1",
                (user_id,),
            )
            if cur.rowcount != 1:
                raise PermissionError("额度不足，请前往充值或兑换卡密")
            conn.execute(
                "INSERT INTO quota_ledger (user_id, delta, reason, meta_json, created_at) VALUES (?, -1, 'studio_generate', ?, ?)",
                (user_id, json.dumps({"style_id": style_id, "mode": mode}, ensure_ascii=False), now),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._serialize_user(updated)

    def get_user_ledger(self, user_id: int, limit: int = 30) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 100))
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT id, delta, reason, meta_json, created_at FROM quota_ledger WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, safe_limit),
            ).fetchall()
        result = []
        for r in rows:
            try:
                meta = json.loads(r["meta_json"] or "{}")
            except ValueError:
                meta = {}
            result.append(
                {
                    "id": int(r["id"]),
                    "delta": int(r["delta"]),
                    "reason": str(r["reason"]),
                    "meta": meta,
                    "created_at": int(r["created_at"]),
                }
            )
        return result

    def create_redeem_codes(
        self,
        created_by: str,
        plan_id: str = "creator",
        count: int = 1,
        credits: int | None = None,
        pro_days: int | None = None,
    ) -> list[dict[str, Any]]:
        if type(count) is not int or count < 1 or count > 50:
            raise ValueError("单次生成卡密数量需在 1–50 之间")
        plan = PLANS.get(plan_id)
        if plan is None and credits is None:
            raise ValueError("无效的套餐类型")
        final_credits = int(credits if credits is not None else plan["credits"])
        final_pro_days = int(pro_days if pro_days is not None else plan["pro_days"])
        if final_credits < 0 or final_credits > 100_000:
            raise ValueError("点数范围需在 0–100000 之间")
        if final_pro_days < 0 or final_pro_days > 3650:
            raise ValueError("会员天数需在 0–3650 之间")
        if final_credits == 0 and final_pro_days == 0:
            raise ValueError("点数和会员天数不能同时为 0")

        now = int(time.time())
        created: list[dict[str, Any]] = []
        with self._lock, self._connect() as conn:
            for _ in range(count):
                code = _generate_redeem_code()
                while conn.execute("SELECT 1 FROM redeem_codes WHERE code = ?", (code,)).fetchone():
                    code = _generate_redeem_code()
                conn.execute(
                    """
                    INSERT INTO redeem_codes (code, plan_id, credits, pro_days, created_by, used_by, used_at, created_at)
                    VALUES (?, ?, ?, ?, ?, NULL, NULL, ?)
                    """,
                    (code, plan_id if plan else "custom", final_credits, final_pro_days, created_by, now),
                )
                created.append(
                    {
                        "code": code,
                        "plan_id": plan_id if plan else "custom",
                        "credits": final_credits,
                        "pro_days": final_pro_days,
                        "created_by": created_by,
                        "created_at": now,
                    }
                )
        return created

    def redeem_code(self, user_id: int, raw_code: str) -> tuple[dict[str, Any], dict[str, Any]]:
        code = str(raw_code or "").strip().upper()
        if not code:
            raise ValueError("请输入兑换码")
        now = int(time.time())
        with self._lock, self._connect() as conn:
            user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            if user is None:
                raise ValueError("用户不存在")
            row = conn.execute("SELECT * FROM redeem_codes WHERE code = ?", (code,)).fetchone()
            if row is None:
                raise ValueError("兑换码不存在，请核对后重试")
            if row["used_by"] is not None:
                raise ValueError("该兑换码已被使用")

            cur = conn.execute(
                "UPDATE redeem_codes SET used_by = ?, used_at = ? WHERE code = ? AND used_by IS NULL",
                (user_id, now, code),
            )
            if cur.rowcount != 1:
                raise ValueError("该兑换码已被使用")

            add_credits = int(row["credits"])
            add_pro_days = int(row["pro_days"])
            plan_id = str(row["plan_id"])
            new_pro_until = int(user["pro_until"] or 0)
            if add_pro_days > 0:
                base = max(now, new_pro_until)
                new_pro_until = base + add_pro_days * 86400

            conn.execute(
                "UPDATE users SET credits = credits + ?, pro_until = ? WHERE id = ?",
                (add_credits, new_pro_until, user_id),
            )
            plan = PLANS.get(plan_id)
            amount_cny = float(plan["price_cny"]) if plan else 0.0
            order_id = f"ORD-{now}-{secrets.token_hex(3).upper()}"
            conn.execute(
                """
                INSERT INTO orders (order_id, user_id, plan_id, amount_cny, credits, pro_days, provider, status, code, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 'redeem_code', 'paid', ?, ?)
                """,
                (order_id, user_id, plan_id, amount_cny, add_credits, add_pro_days, code, now),
            )
            conn.execute(
                "INSERT INTO quota_ledger (user_id, delta, reason, meta_json, created_at) VALUES (?, ?, 'redeem_code', ?, ?)",
                (
                    user_id,
                    add_credits,
                    json.dumps({"code": code, "plan_id": plan_id, "pro_days": add_pro_days, "order_id": order_id}, ensure_ascii=False),
                    now,
                ),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._serialize_user(updated), {
            "order_id": order_id,
            "plan_id": plan_id,
            "credits_added": add_credits,
            "pro_days_added": add_pro_days,
        }

    def admin_grant_credits(self, target_username: str, credits: int = 0, pro_days: int = 0, admin_name: str = "admin") -> dict[str, Any]:
        uname = _normalize_username(target_username)
        if not uname:
            raise ValueError("请输入目标用户名")
        if type(credits) is not int or credits < 0 or credits > 100_000:
            raise ValueError("充值点数需在 0–100000 之间")
        if type(pro_days) is not int or pro_days < 0 or pro_days > 3650:
            raise ValueError("会员天数需在 0–3650 之间")
        if credits == 0 and pro_days == 0:
            raise ValueError("请填写要增加的点数或会员天数")
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            if row is None:
                raise ValueError(f"用户 {uname} 不存在")
            new_pro_until = int(row["pro_until"] or 0)
            if pro_days > 0:
                new_pro_until = max(now, new_pro_until) + pro_days * 86400
            conn.execute(
                "UPDATE users SET credits = credits + ?, pro_until = ? WHERE id = ?",
                (credits, new_pro_until, row["id"]),
            )
            conn.execute(
                "INSERT INTO quota_ledger (user_id, delta, reason, meta_json, created_at) VALUES (?, ?, 'admin_grant', ?, ?)",
                (
                    int(row["id"]),
                    credits,
                    json.dumps({"by": admin_name, "pro_days": pro_days}, ensure_ascii=False),
                    now,
                ),
            )
            updated = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
        return self._serialize_user(updated)

    def admin_overview(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            user_rows = conn.execute(
                "SELECT * FROM users ORDER BY id DESC LIMIT 100"
            ).fetchall()
            code_rows = conn.execute(
                """
                SELECT r.*, u.username AS used_by_username
                FROM redeem_codes r
                LEFT JOIN users u ON u.id = r.used_by
                ORDER BY r.created_at DESC, r.code DESC
                LIMIT 100
                """
            ).fetchall()
            totals = conn.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM users) AS total_users,
                    (SELECT COUNT(*) FROM redeem_codes) AS total_codes,
                    (SELECT COUNT(*) FROM redeem_codes WHERE used_by IS NULL) AS unused_codes,
                    (SELECT COUNT(*) FROM orders WHERE status = 'paid') AS total_orders
                """
            ).fetchone()
        return {
            "stats": {
                "total_users": int(totals["total_users"]),
                "total_codes": int(totals["total_codes"]),
                "unused_codes": int(totals["unused_codes"]),
                "total_orders": int(totals["total_orders"]),
            },
            "users": [self._serialize_user(r) for r in user_rows],
            "codes": [
                {
                    "code": str(r["code"]),
                    "plan_id": str(r["plan_id"]),
                    "credits": int(r["credits"]),
                    "pro_days": int(r["pro_days"]),
                    "created_by": str(r["created_by"]),
                    "used_by": r["used_by_username"],
                    "used_at": int(r["used_at"]) if r["used_at"] else None,
                    "created_at": int(r["created_at"]),
                }
                for r in code_rows
            ],
        }
