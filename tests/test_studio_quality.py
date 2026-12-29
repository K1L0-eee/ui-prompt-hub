"""TDD regression tests for AI Design Studio HTML output quality & truncation."""
from __future__ import annotations

import json
import unittest
from io import BytesIO
from unittest.mock import MagicMock, patch

from prompt_engine import BRIDGE_RULE, generate_prompt
from studio_engine import _build_prompts, compact_html_for_reskin, generate_studio_html, validate_generated_html


SAMPLE_STYLE = {
    "id": "dark-myth-cinema",
    "name": "暗黑古金映画神话风",
    "summary": "暗黑电影感东方奇幻风格",
    "palette": {
        "bg": "#0b0b0c",
        "surface": "#161619",
        "text": "#f1eee6",
        "muted": "#9c9689",
        "accent": "#caa467",
        "border": "#2a2722",
    },
    "typography": {"heading": "衬线大标题", "body": "克制无衬线", "scale": "1.3"},
    "anti_ai_rules": ["禁止霓虹紫蓝渐变"],
    "design_spec_prompt": "暗黑古金留白电影感排版",
}

GOOD_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head><meta charset="utf-8"><style>body{background:#0b0b0c;color:#f1eee6}</style></head>
<body>
  <header><h1>山海长卷 · 东方神话档案</h1></header>
  <main>
    <p>以沉稳墨黑与古铜金构筑的沉浸式世界观展示页面，包含章节浏览与图鉴索引。</p>
    <svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="10"/></svg>
  </main>
</body>
</html>"""


class _FakeResponse:
    def __init__(self, payload: dict):
        self._buf = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def read(self) -> bytes:
        return self._buf

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class StudioQualityTests(unittest.TestCase):
    def test_rejects_max_tokens_truncation_from_real_incident(self):
        truncated = (
            '<!DOCTYPE html><html><head><style>body{background:#0b0b0c}</style></head>'
            '<body><div class="stage"><div class="hero">'
            '<svg class="hero-svg" viewBox="0 0 900 620"><defs>'
            '<linearGradient id="gGold"><stop offset="0%" stop-color="#caa467"/>'
            '<stop offset="100%" stop'
        )
        errors = validate_generated_html(truncated, stop_reason="max_tokens")
        self.assertTrue(any("truncated" in e for e in errors), f"expected truncation error, got {errors}")

        fake_api = {
            "model": "deepseek-chat",
            "stop_reason": "max_tokens",
            "usage": {"input_tokens": 700, "output_tokens": 8192},
            "content": [{"type": "text", "text": truncated}],
        }
        with patch("studio_engine._read_env", side_effect=lambda k: "sk-test" if "KEY" in k else ""), patch(
            "studio_engine.urllib.request.urlopen", return_value=_FakeResponse(fake_api)
        ):
            with self.assertRaises(RuntimeError) as ctx:
                generate_studio_html(SAMPLE_STYLE, mode="describe", project_goal="神话官网", user_input="做个展示站")
        self.assertIn("truncated", str(ctx.exception))

    def test_rejects_unclosed_style_tag(self):
        broken = "<!DOCTYPE html><html><head><style>body{background:#0b0b0c;color:#fff}</head><body><h1>很多可见标题文字在这里测试是否被吞掉</h1></body></html>"
        errors = validate_generated_html(broken, stop_reason="end_turn")
        self.assertTrue(any("unclosed <style>" in e for e in errors), f"expected unclosed <style>, got {errors}")

    def test_rejects_unclosed_svg_and_missing_html_close(self):
        broken = "<!DOCTYPE html><html><body><h1>足够长的测试标题文字用于验证闭合标签校验逻辑</h1><svg viewBox='0 0 10 10'><circle cx='5' cy='5' r='4'/></body>"
        errors = validate_generated_html(broken, stop_reason="end_turn")
        self.assertTrue(any("unclosed <svg>" in e for e in errors), f"expected unclosed <svg>, got {errors}")
        self.assertTrue(any("missing </html>" in e for e in errors), f"expected missing </html>, got {errors}")

    def test_rejects_blank_visible_body(self):
        blank = "<!DOCTYPE html><html><head><style>body{background:#000}</style></head><body><script>console.log('hi')</script><svg><rect width='10' height='10'/></svg><div>hi</div></body></html>"
        errors = validate_generated_html(blank, stop_reason="end_turn")
        self.assertTrue(any("visible body text too short" in e for e in errors), f"expected short body error, got {errors}")

    def test_accepts_complete_valid_html_and_mocked_generate(self):
        self.assertEqual(validate_generated_html(GOOD_HTML, stop_reason="end_turn"), [])

        fake_api = {
            "model": "deepseek-chat",
            "stop_reason": "end_turn",
            "usage": {"input_tokens": 500, "output_tokens": 900},
            "content": [{"type": "text", "text": GOOD_HTML}],
        }
        with patch("studio_engine._read_env", side_effect=lambda k: "sk-test" if "KEY" in k else ""), patch(
            "studio_engine.urllib.request.urlopen", return_value=_FakeResponse(fake_api)
        ):
            res = generate_studio_html(SAMPLE_STYLE, mode="describe", project_goal="神话官网", user_input="做个展示站")
        self.assertEqual(res["provider"], "deepseek")
        self.assertIn("山海长卷", res["html"])

    def test_compact_html_for_reskin_strips_base64_and_styles(self):
        big_img = "data:image/png;base64," + ("A" * 18000)
        big_css = "body { color: red; }\n" * 1500
        raw = (
            f"<!DOCTYPE html><html><head><style>{big_css}</style></head>"
            f"<body><!-- 冗长注释 --><img src='{big_img}'/>"
            "<main><h1>保留完整核心标题与正文结构</h1><p>这是一段超过旧 6000 字符限制但必须完整保留的业务文案。</p></main>"
            "</body></html>"
        )
        self.assertGreater(len(raw), 24000)
        compacted = compact_html_for_reskin(raw, max_chars=24000)
        self.assertLessEqual(len(compacted), 24000)
        self.assertIn("保留完整核心标题与正文结构", compacted)
        self.assertIn("必须完整保留的业务文案", compacted)
        self.assertNotIn("A" * 200, compacted)
        self.assertNotIn("color: red", compacted)

    def test_compact_html_strips_svg_and_inline_style(self):
        big_svg = "<svg viewBox='0 0 100 100'>" + ("<path d='M0 0L10 10'/>" * 1200) + "</svg>"
        inline = ' style="color: blue; background: yellow; padding: 10px; margin: 20px; border: 1px solid #000;"'
        raw = f"<!DOCTYPE html><html><body>{big_svg}<h1{inline}>保留语义标题</h1><p>核心正文内容完整保留。</p></body></html>"
        compacted = compact_html_for_reskin(raw, max_chars=24000)
        self.assertIn("保留语义标题", compacted)
        self.assertIn("核心正文内容完整保留。", compacted)
        self.assertNotIn("<path", compacted)
        self.assertNotIn("background: yellow", compacted)

    def test_bridge_rule_and_component_mapping_in_prompt_and_studio(self):
        full_style = {
            **SAMPLE_STYLE,
            "category": "游戏与娱乐",
            "vibes": ["暗黑", "电影感"],
            "color_group": "obsidian",
            "frameworks": ["html"],
            "layout_archetype": "museum-dark",
            "preview_mockup": {"brand": "山海"},
            "references": [],
        }
        # 1. prompt_engine fallback mapping + bridge rule for style missing explicit mapping
        res = generate_prompt(full_style, "个人工具站", mode="reskin", framework="html", existing_notes="<main><h1>Test</h1></main>")
        self.assertIn("多内容延展规则", res["prompt"])
        self.assertIn("通用工具组件映射", res["prompt"])
        self.assertIn("严禁在 body 上锁死 overflow: hidden", res["prompt"])
        self.assertIn("严禁把多页面硬塞进首屏", res["prompt"])
        self.assertIn("微操去 AI 味 6 条硬检查项", res["prompt"])

        # 2. Inline 【硬禁令与防翻车红线】 must be stripped when exported (kept once in Things to avoid)
        dup_style = {
            **full_style,
            "design_spec_prompt": "【画布】暖白底\n【硬禁令与防翻车红线】① 禁止圆角\n【通用工具组件映射】① 输入框直角",
        }
        res_dedup = generate_prompt(dup_style, "个人工具站", mode="reskin", framework="html", existing_notes="<main><h1>Test</h1></main>")
        self.assertNotIn("【硬禁令与防翻车红线】", res_dedup["prompt"])
        self.assertIn("【通用工具组件映射】① 输入框直角", res_dedup["prompt"])

        # 3. studio_engine reskin mode must NOT carry conflicting 4000-5500 cap
        sys_p, usr_p = _build_prompts(
            style=dup_style,
            mode="reskin",
            project_goal="个人工具站",
            user_input="<main><h1>Test</h1></main>",
            preserve_copy=True,
            previous_html="",
            refine_instruction="",
            footer="合规红线",
        )
        self.assertNotIn("4000–5500", sys_p)
        self.assertNotIn("【硬禁令与防翻车红线】", usr_p)
        self.assertIn("多内容延展规则", sys_p)
        self.assertIn("微操去 AI 味 6 条硬检查项", sys_p)
        self.assertIn("【通用工具组件映射】① 输入框直角", usr_p)


if __name__ == "__main__":
    unittest.main()
