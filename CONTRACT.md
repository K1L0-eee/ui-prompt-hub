# UI Prompt Hub — MVP 接口契约（CONTRACT.md）

面向 AI 开发者的 **去品牌化 UI 风格灵感库 + 90 分精炼提示词 + 自适应换皮生成器**。

---

## 1. 数据规范：`data/styles.json`

UTF-8 JSON 对象：
```json
{
  "version": 1,
  "styles": [
    {
      "id": "tactical-hud",
      "name": "工业战术机能风",
      "category": "游戏与娱乐",
      "vibes": ["暗黑", "硬朗", "高对比", "网格"],
      "color_group": "yellow-dark",
      "frameworks": ["html", "tailwind", "react"],
      "summary": "冷灰与深炭底色搭配高饱和警戒色、细线坐标网格与等宽编号，适合科幻/策略类官网与工具控制台。",
      "layout_archetype": "tactical",
      "palette": {
        "bg": "#111316",
        "surface": "#1a1e24",
        "text": "#eef1f5",
        "muted": "#8e98a6",
        "accent": "#f5c518",
        "border": "#2d343e"
      },
      "typography": {
        "heading": "无衬线重磅几何体，紧字距",
        "body": "现代黑体 + 等宽数字编号",
        "scale": "1.25 大层级对比"
      },
      "anti_ai_rules": [
        "严禁使用蓝紫渐变发光背景",
        "严禁堆砌大圆角霓虹玻璃卡片"
      ],
      "design_spec_prompt": "视觉基调：...（精炼、无废话、可执行的设计令牌、布局骨架与交互规范，控制在 180-350 字）",
      "preview_mockup": {
        "brand": "代号：极昼",
        "headline": "重构前线指挥体验",
        "subtitle": "战术情报与多维演算终端",
        "cta": "进入档案",
        "nav": ["概览", "档案", "日志"],
        "metrics": [
          {"label": "同步率", "value": "98.4%"},
          {"label": "节点", "value": "12"}
        ],
        "cards": [
          {"tag": "SEC-01", "title": "实时演算模块", "desc": "低延迟战局状态映射"},
          {"tag": "SEC-02", "title": "任务编排面板", "desc": "多通道指令协同"}
        ]
      },
      "references": [
        {"title": "Linear 官方设计参考", "url": "https://linear.app", "note": "感受高密度暗色层级与微弱边框"}
      ]
    }
  ]
}
```

### 字段枚举建议
- `category`：`游戏与娱乐` / `工具与SaaS` / `创意与艺术` / `阅读与内容` / `电商与品牌` / `数据与金融`
- `color_group`：`yellow-dark` / `obsidian` / `warm-paper` / `acid-green` / `ocean-blue` / `ink-neutral` / `terracotta` / `pastel-light`
- `layout_archetype`：`tactical` / `obsidian` / `editorial` / `ink` / `paper` / `brutal` / `swiss` / `glass` / `pixel` / `terminal` / `botanical` / `bento`
- **合规铁律**：严禁出现 `compliance/guardrails.json` 中 `banned_brand_terms` 的任何禁用词；所有 `preview_mockup` 文案必须为 100% 原创虚构中文。

---

## 2. REST API 契约（`server.py`，纯 Python 3.11 标准库）

- 静态资源白名单（严防路径穿越）：
  - `GET /` -> `web/index.html`
  - `GET /styles.css` -> `web/styles.css`
  - `GET /app.js` -> `web/app.js`
- JSON 接口（统一 `application/json; charset=utf-8`）：
  1. `GET /api/styles`
     - 可选查询参数：`?q=<关键字>&category=<类别>&color=<color_group>&vibe=<标签>&framework=<html|tailwind|react>`
     - 返回 `200`: `{"styles": [...], "facets": {"categories": [...], "colors": [...], "vibes": [...], "frameworks": [...]}}`
  2. `GET /api/styles/<id>`
     - 返回 `200`: `{"style": {...}}`；不存在返回 `404 {"error": "..."}`
  3. `POST /api/generate-prompt`
     - 请求体：`{"style_id": "...", "project_goal": "我要做什么网站", "mode": "new" | "reskin", "framework": "html" | "tailwind" | "react", "existing_notes": "可选已有内容或HTML片段", "use_ai": false}`
     - 默认 `use_ai: false`（零 Token 智能变量融合引擎，成本为 ¥0）；若 `use_ai: true` 则尝试调用 DeepSeek API（需读取 `DEEPSEEK_API_KEY`，支持内存限流；若未配置或调用失败则返回清晰的降级提示或 JSON 错误）。
     - **所有返回提示词末尾必须附加 `compliance/guardrails.json` 中的 `mandatory_prompt_footer`** 并经合规校验。
     - 返回 `200`: `{"prompt": "...", "engine": "template" | "deepseek", "compliance_checked": true, "est_tokens": 0}`
  4. `GET /api/compliance`
     - 返回 `200`: `{"policy_name": "...", "mandatory_prompt_footer": "...", "site_disclaimer": "..."}`
  5. `POST /api/feedback`
     - 请求体：`{"type": "takedown" | "suggestion", "style_id": "", "contact": "", "message": "..."}`
     - 追加写入 `data/feedback.jsonl`（UTF-8），返回 `201`: `{"received": true}`

---

## 3. 文件边界（三路并行 Worktree）

- **`hub-data`（DeepSeek）**：仅创建 `data/styles.json`（12 套高质量去品牌化风格库）。
- **`hub-backend`（Codex）**：仅创建 `compliance/validator.py`、`prompt_engine.py`、`server.py`、`tests/test_ui_prompt_hub.py`。
- **`hub-frontend`（MiniMax）**：仅创建 `web/index.html`、`web/styles.css`、`web/app.js`。
