"""Local prompt composition with optional DeepSeek rewriting."""
import json
import os
import re
import threading
import time
import urllib.request
from collections import deque

from compliance.validator import load_guardrails, validate_style, validate_text

_REQUESTS = deque()
_LOCK = threading.Lock()
_LIMIT = 10

BRIDGE_RULE = (
    "【多内容延展规则】首屏严格按上述构图作为顶部视觉区（严禁在 body 上锁死 overflow: hidden）；"
    "若原 HTML 或需求包含多视图、长表单或数据面板，在首屏下方沿用同一配色、网格与【通用工具组件映射】自然延展，"
    "严禁把多页面硬塞进首屏或删减原有功能与文案。"
)

MICRO_CRAFT_RULES = (
    "【微操去 AI 味 6 条硬检查项】① 跨区基线与间距：侧栏标题与主区顶栏/面包屑保持同一水平基线，一级图标与文字左边界严格对齐，清除多余折叠与重复分组；"
    "② 图标降噪与配色克制：禁彩色圆角方块图标与装饰 Emoji（📁/🔥/🏠/🛒）混搭，一级导航统一单色 1px 线框图标，二级缩进子项不加图标，高饱和色仅留给语义状态；"
    "③ 导航扁平化与去计数噪音：用静态大写宽字距分组标签替代多余手风琴，移除每行数字角标噪音（仅保留父级汇总与待办数），侧栏与面包屑命名严格一致；"
    "④ 删假图表换真实信息密度：禁无坐标轴/无日期/无数值的装饰假柱图或点阵，改用具体 KPI 拆解列并为涨跌补齐对比基准（如 +8.2% vs last month）；"
    "⑤ 组件减法：删冗余二级大标题，用极简水平文字 Tab + 单条锐利底线替代边框胶囊切换钮；"
    "⑥ 真实业务颗粒度：卡片与列表携带真实业务锚点（如流水号 TXN-041、明确正负号 -$128.00、到期日/周期及清晰状态胶囊）。"
)


def strip_inline_prohibitions(spec_text):
    """Remove inline 【硬禁令与防翻车红线】 block so negative rules only live in Things to avoid."""
    cleaned = re.sub(
        r"(?:\r?\n)?【硬禁令与防翻车红线】.*?(?=(?:\r?\n【|$))",
        "",
        str(spec_text or ""),
        flags=re.DOTALL,
    )
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def fallback_component_mapping(style):
    """Build a concrete 3-line component mapping from style tokens when missing."""
    p = style.get("palette") if isinstance(style.get("palette"), dict) else {}
    bg = p.get("bg", "#f8f7f9")
    surface = p.get("surface", "#ffffff")
    text = p.get("text", "#111111")
    muted = p.get("muted", "#666666")
    accent = p.get("accent", "#2563eb")
    border = p.get("border", "#e5e7eb")
    arch = str(style.get("layout_archetype") or "")
    sharp = arch in ("tactical", "swiss", "swiss-editorial", "brutal", "retro-os", "wuxia", "ink", "museum-dark", "terminal", "pixel")
    radius = "2px" if sharp else "10px"
    card_radius = "2px" if sharp else "14px"
    return (
        "【通用工具组件映射】"
        f"① 输入框：{surface} 底、1px solid {border}、圆角 {radius}，聚焦切 {accent}；"
        f"② 主/次按钮：主 {accent} 实心，次 {surface} 描边 1px solid {border}、圆角 {radius}；"
        f"③ 数据卡片与表格列表：卡片 {surface} 底 1px solid {border} 圆角 {card_radius}，列表项底边 1px solid {border}、次要文字 {muted}、正文 {text}；"
        f"④ 激活态：高亮 {accent} 文字或底部/左侧 2px 指示条，整体底色延续 {bg}。"
    )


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
    spec_text = strip_inline_prohibitions(style["design_spec_prompt"])
    if "【通用工具组件映射】" not in spec_text:
        spec_text = spec_text.rstrip() + "\n" + fallback_component_mapping(style)
    body = (f"Project goal: {project_goal.strip()}\nMode: {mode}; {mode_instruction}\n"
            f"Technology: {framework}; {stack}\n{BRIDGE_RULE}\n{MICRO_CRAFT_RULES}\nDesign specification: {spec_text}\n"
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
