"""Local prompt composition with optional DeepSeek rewriting."""
import json
import os
import threading
import time
import urllib.request
from collections import deque

from compliance.validator import load_guardrails, validate_style, validate_text

_REQUESTS = deque()
_LOCK = threading.Lock()
_LIMIT = 10


def _api_key():
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if key or os.name != "nt":
        return key
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as env:
            return str(winreg.QueryValueEx(env, "DEEPSEEK_API_KEY")[0]).strip()
    except (OSError, ImportError):
        return ""


def _rewrite(prompt, key):
    with _LOCK:
        now = time.monotonic()
        while _REQUESTS and now - _REQUESTS[0] >= 60:
            _REQUESTS.popleft()
        if len(_REQUESTS) >= _LIMIT:
            raise RuntimeError("rate limit reached")
        _REQUESTS.append(now)
    payload = {"model": "deepseek-chat", "messages": [
        {"role": "system", "content": "Rewrite the UI design prompt as precise actionable instructions. Preserve all requirements and do not add brand names."},
        {"role": "user", "content": prompt}], "temperature": 0.3}
    request = urllib.request.Request("https://api.deepseek.com/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        result = json.load(response)
    content = result["choices"][0]["message"]["content"]
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty API response")
    return content.strip()


def generate_prompt(style, project_goal, mode="new", framework="html", existing_notes="", use_ai=False, guardrails=None):
    policy = guardrails if guardrails is not None else load_guardrails()
    errors = validate_style(style, policy)
    if errors:
        raise ValueError("; ".join(errors))
    if not isinstance(project_goal, str) or not project_goal.strip():
        raise ValueError("project_goal is required")
    if not isinstance(existing_notes, str):
        raise ValueError("existing_notes must be a string")
    if mode not in ("new", "reskin") or framework not in ("html", "tailwind", "react"):
        raise ValueError("invalid mode or framework")
    if not isinstance(use_ai, bool):
        raise ValueError("use_ai must be a boolean")
    violations = validate_text(project_goal + "\n" + existing_notes, policy)
    if violations:
        raise ValueError("; ".join(violations))
    mode_instruction = ("Build a complete runnable prototype from scratch with original content." if mode == "new" else
                        "Preserve existing HTML, copy and functionality; change visual styling only.")
    stack = {"html": "Use semantic HTML, CSS and vanilla JavaScript.",
             "tailwind": "Use HTML and Tailwind CSS with vanilla JavaScript interactions.",
             "react": "Use React components and provide the necessary styles."}[framework]
    body = (f"Project goal: {project_goal.strip()}\nMode: {mode}; {mode_instruction}\n"
            f"Technology: {framework}; {stack}\nDesign specification: {style['design_spec_prompt']}\n"
            f"Palette tokens: {json.dumps(style['palette'], ensure_ascii=False)}\n"
            f"Typography: {json.dumps(style['typography'], ensure_ascii=False)}\n"
            f"Things to avoid: {json.dumps(style['anti_ai_rules'], ensure_ascii=False)}\n"
            f"Existing content and notes: {existing_notes.strip() or 'None'}\n"
            "Deliver complete runnable code with clear visual hierarchy, responsive layout, accessible contrast, keyboard support and interactive states.")
    footer = policy["mandatory_prompt_footer"]
    engine = "template"
    reason = None
    if use_ai:
        key = _api_key()
        if not key:
            reason = "DeepSeek API key is not configured"
        else:
            try:
                rewritten = _rewrite(body, key)
                if validate_text(rewritten, policy):
                    raise ValueError("API response failed compliance validation")
                body = rewritten
                engine = "deepseek"
            except Exception:
                reason = "DeepSeek unavailable or response failed validation"
    prompt = body.rstrip() + "\n\n" + footer
    violations = validate_text(prompt, policy)
    if violations:
        raise ValueError("; ".join(violations))
    result = {"prompt": prompt, "engine": engine, "compliance_checked": True,
              "est_tokens": 0 if engine == "template" else (len(body) + 3) // 4}
    if reason:
        result["fallback_reason"] = reason
    return result
