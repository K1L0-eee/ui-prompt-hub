"""Backend engine for AI Design Studio single-file HTML generation."""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any

from compliance.validator import load_guardrails
from prompt_engine import BRIDGE_RULE, MICRO_CRAFT_RULES, fallback_component_mapping, strip_inline_prohibitions

PROVIDERS: dict[str, dict[str, Any]] = {
    "deepseek": {
        "api_key_env": "DEEPSEEK_API_KEY",
        "base_url_env": "DEEPSEEK_ANTHROPIC_BASE_URL",
        "default_base_url": "https://api.deepseek.com/anthropic",
        "model_env": "DEEPSEEK_DEFAULT_MODEL",
        "default_model": "deepseek-chat",
        "max_tokens": 8192,
    },
    "minimax": {
        "api_key_env": "MINIMAX_API_KEY",
        "base_url_env": "MINIMAX_ANTHROPIC_BASE_URL",
        "default_base_url": "https://api.minimaxi.com/anthropic",
        "model_env": "MINIMAX_DEFAULT_MODEL",
        "default_model": "MiniMax-M4",
        "max_tokens": 16000,
    },
}


def _read_env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if val:
        return val
    if os.name == "nt":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Environment") as key:
                reg_val, _ = winreg.QueryValueEx(key, name)
                return str(reg_val).strip()
        except OSError:
            return ""
    return ""


def _extract_html(raw: str) -> str:
    text = raw.strip()
    fenced = re.search(r"```(?:html|htm)?\s*(.*?)```", text, flags=re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1).strip()
        if "<html" in candidate.lower() or "<!doctype html" in candidate.lower():
            return candidate
    idx_doc = text.lower().find("<!doctype html")
    idx_html = text.lower().find("<html")
    start = idx_doc if idx_doc != -1 else idx_html
    if start != -1:
        end = text.lower().rfind("</html>")
        if end != -1:
            return text[start : end + len("</html>")].strip()
        return text[start:].strip()
    return text


def validate_generated_html(html: str, stop_reason: str | None = None) -> list[str]:
    """Validate completeness and visible content of AI-generated single-file HTML."""
    errors: list[str] = []
    if stop_reason == "max_tokens":
        errors.append("output truncated (stop_reason=max_tokens)")

    lower = (html or "").lower()
    if "<html" not in lower and "<!doctype html" not in lower:
        errors.append("missing <html> or <!DOCTYPE html>")
    if "</body>" not in lower:
        errors.append("missing </body>")
    if "</html>" not in lower:
        errors.append("missing </html>")

    if len(re.findall(r"<style\b", lower)) > len(re.findall(r"</style>", lower)):
        errors.append("unclosed <style>")
    if len(re.findall(r"<svg\b", lower)) > len(re.findall(r"</svg>", lower)):
        errors.append("unclosed <svg>")

    stripped = re.sub(
        r"<(style|script|svg)\b[^>]*>.*?</\1>",
        " ",
        html or "",
        flags=re.DOTALL | re.IGNORECASE,
    )
    visible = re.sub(r"<[^>]+>", " ", stripped)
    visible = re.sub(r"\s+", "", visible)
    if len(visible) < 30:
        errors.append(f"visible body text too short ({len(visible)} chars)")

    return errors


def compact_html_for_reskin(raw: str, max_chars: int = 24000) -> str:
    """Compact large HTML inputs without losing semantic structure or copy."""
    text = (raw or "").strip()
    if len(text) <= max_chars:
        return text
    # 1. Strip base64 image blobs first (biggest source of wasted length)
    text = re.sub(r"data:image/[^\"'\s)]+", "data:image/omitted", text, flags=re.IGNORECASE)
    # 2. Strip HTML comments
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    if len(text) <= max_chars:
        return text.strip()
    # 3. Strip <style>, bloated <svg>, and verbose inline style="..." since reskin rebuilds styling
    text = re.sub(r"<style\b[^>]*>.*?</style>", "", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r"<svg\b[^>]*>.*?</svg>", "<!-- svg -->", text, flags=re.DOTALL | re.IGNORECASE)
    text = re.sub(r'\s+style="[^"]{40,}"', "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s+style='[^']{40,}'", "", text, flags=re.IGNORECASE)
    # 4. Collapse excessive whitespace runs
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].strip()


def _check_banned_terms(texts: list[str], policy: dict[str, Any]) -> None:
    banned = [t for t in policy.get("banned_brand_terms", []) if isinstance(t, str) and t.strip()]
    joined = "\n".join(t for t in texts if isinstance(t, str))
    for term in banned:
        if term in joined:
            raise ValueError(f"banned term detected: {term}")


def _build_prompts(
    style: dict[str, Any],
    mode: str,
    project_goal: str,
    user_input: str,
    preserve_copy: bool,
    previous_html: str,
    refine_instruction: str,
    footer: str,
) -> tuple[str, str]:
    palette = style.get("palette") or {}
    typo = style.get("typography") or {}
    rules = "\n".join(f"- {r}" for r in (style.get("anti_ai_rules") or []))
    spec = strip_inline_prohibitions(str(style.get("design_spec_prompt") or ""))
    if "【通用工具组件映射】" not in spec:
        spec = spec.rstrip() + "\n" + fallback_component_mapping(style)

    length_rule = (
        "7. 篇幅控制：完整保留用户语义文案与板块，精简冗余 CSS/SVG，确保完整闭合 </body></html> 且不触发 max_tokens 截断。\n"
        if mode == "reskin"
        else "7. 篇幅控制：内联 SVG 保持极简（每个不超过 25 行），总代码精炼在 4500–6500 字符内，确保完整闭合 </body></html> 且绝不触发 max_tokens 截断。\n"
    )
    system_prompt = (
        "你是顶级前端视觉工程师与界面设计师。\n"
        "请只输出一份完整、自包含、无需构建的单文件 HTML5 代码（所有 CSS、JS、SVG 图标与线条插画均内联）。\n"
        "硬性要求：\n"
        "1. 不要输出任何解释文字、前言或后记，只输出完整 HTML（以 <!DOCTYPE html> 开头，以 </html> 结尾）。\n"
        "2. 禁止引用任何外链图片、外链 CSS 或外链字体 CDN；图形与图标全部用简洁优雅的内联 SVG 或纯 CSS 实现。\n"
        "3. 严格执行下列视觉令牌、排版层级、通用工具组件映射与反 AI 味禁令，拒绝廉价紫蓝渐变与模板化卡片堆砌。\n"
        "4. 必须包含真实可用的轻量前端交互（如按钮反馈、Tab/筛选切换、平滑滚动或弹窗演示）。\n"
        "5. 做好桌面端、平板和手机端（390px）的响应式适配。\n"
        "6. 使用自然、有品味的原创中文文案。\n"
        f"{length_rule}"
        "8. 沙箱安全：预览环境运行在 sandbox=\"allow-scripts\"（无 allow-same-origin）中，严禁直接调用 localStorage 或 sessionStorage。\n"
        f"9. {BRIDGE_RULE}\n"
        f"10. {MICRO_CRAFT_RULES}\n"
        f"{footer}"
    )

    style_block = (
        f"【选定视觉风格】{style.get('name', '')}\n"
        f"【风格概述】{style.get('summary', '')}\n"
        f"【六色设计令牌】\n"
        f"- 背景 bg: {palette.get('bg', '#f8f7f9')}\n"
        f"- 面板 surface: {palette.get('surface', '#ffffff')}\n"
        f"- 正文 text: {palette.get('text', '#111111')}\n"
        f"- 次要 muted: {palette.get('muted', '#666666')}\n"
        f"- 强调 accent: {palette.get('accent', '#3370ff')}\n"
        f"- 描边 border: {palette.get('border', '#e5e7eb')}\n"
        f"【排版要点】标题：{typo.get('heading', '')}；正文：{typo.get('body', '')}；层级：{typo.get('scale', '')}\n"
        f"【设计规范】{spec}\n"
        f"【反 AI 味禁令】\n{rules}\n"
    )

    if previous_html and refine_instruction:
        user_prompt = (
            f"{style_block}\n"
            "【任务：基于当前 HTML 版本进行增量精修】\n"
            f"用户的修改意见：{refine_instruction}\n\n"
            "请在不破坏整体风格令牌与现有可用结构的前提下，精准落实用户的修改意见，并重新输出完整单文件 HTML。\n\n"
            "【当前 HTML】\n"
            f"{previous_html[:18000]}"
        )
    elif mode == "reskin":
        preserve_note = (
            "严格保留用户提供的全部原始文案、导航项与板块结构，只彻底重构视觉风格、排版、配色与交互质感。"
            if preserve_copy
            else "保留用户的核心业务与主要信息结构，可适当润色文案与组件排版以更契合该风格。"
        )
        user_prompt = (
            f"{style_block}\n"
            "【任务：已有页面视觉换皮重构】\n"
            f"项目目标：{project_goal or '按用户提供内容重构'}\n"
            f"要求：{preserve_note}\n\n"
            "【用户提供的 HTML / CSS 框架或页面文本】\n"
            f"{compact_html_for_reskin(user_input, max_chars=24000)}"
        )
    else:
        user_prompt = (
            f"{style_block}\n"
            "【任务：从零构思并生成完整网页原型】\n"
            f"项目名称/定位：{project_goal or '原创品牌官网'}\n"
            f"用户口述的页面内容需求：\n{user_input[:4000]}\n\n"
            "请严格按照上述风格语言，把用户口述的每个内容模块都落地为精致、有真实细节与交互的完整网页。"
        )

    return system_prompt, user_prompt


def generate_studio_html(
    style: dict[str, Any],
    mode: str = "describe",
    project_goal: str = "",
    user_input: str = "",
    preserve_copy: bool = True,
    provider: str = "deepseek",
    previous_html: str = "",
    refine_instruction: str = "",
    timeout: int = 110,
) -> dict[str, Any]:
    """Generate or refine a self-contained HTML page matching a style specification."""
    if mode not in ("describe", "reskin"):
        raise ValueError("mode must be 'describe' or 'reskin'")
    provider_key = str(provider or "deepseek").strip().lower()
    cfg = PROVIDERS.get(provider_key)
    if not cfg:
        raise ValueError(f"unsupported provider: {provider_key}")

    policy = load_guardrails()
    _check_banned_terms([project_goal, user_input, refine_instruction], policy)

    api_key = _read_env(cfg["api_key_env"])
    if not api_key:
        raise RuntimeError(f"未检测到环境变量 {cfg['api_key_env']}，请先配置 API Key。")

    base_url = _read_env(cfg["base_url_env"]) or cfg["default_base_url"]
    model = _read_env(cfg["model_env"]) or cfg["default_model"]
    endpoint = base_url.rstrip("/") + "/v1/messages"

    footer = str(policy.get("mandatory_prompt_footer") or "").strip()
    sys_prompt, usr_prompt = _build_prompts(
        style=style,
        mode=mode,
        project_goal=project_goal,
        user_input=user_input,
        preserve_copy=preserve_copy,
        previous_html=previous_html,
        refine_instruction=refine_instruction,
        footer=footer,
    )

    payload = {
        "model": model,
        "max_tokens": int(cfg["max_tokens"]),
        "system": sys_prompt,
        "messages": [{"role": "user", "content": usr_prompt}],
    }
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
        },
    )

    start = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw_resp = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"{provider_key} HTTP {exc.code}: {detail}") from exc
    except Exception as exc:
        raise RuntimeError(f"{provider_key} 调用失败: {exc}") from exc

    elapsed = round(time.monotonic() - start, 2)
    data = json.loads(raw_resp)
    blocks = data.get("content") or []
    text_parts = [
        str(b.get("text", ""))
        for b in blocks
        if isinstance(b, dict) and b.get("type") == "text"
    ]
    combined = "\n".join(text_parts).strip()
    html_code = _extract_html(combined)
    validation_errors = validate_generated_html(html_code, stop_reason=data.get("stop_reason"))
    if validation_errors:
        raise RuntimeError(f"{provider_key} 生成的 HTML 未通过质量校验: {'; '.join(validation_errors)}")

    return {
        "html": html_code,
        "provider": provider_key,
        "model": data.get("model") or model,
        "duration_sec": elapsed,
        "usage": data.get("usage") or {},
    }
