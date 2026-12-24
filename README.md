# 采风 · VibeDeck

面向 AI 开发者的 **真实网站 UI 风格画廊 + 原创类似设计样板 + 90 分精炼提示词库 + 单文件 HTML 骨架生成器**。

> 核心闭环：**找风格（真实官网高清实拍） → 逛原站 / 看同风格原创 UI 样板 → 一键生成专属提示词或下载 HTML 骨架**。

---

## 核心特性

- **Dribbble 风格明亮浅色画廊**：纯白画布、胶囊搜索（支持中文 IME 防抖、快捷键 `/` 聚焦）、横向分类 Tab、可展开多维筛选抽屉（Vibe 标签 / 8 色主色卡 / 技术框架）。
- **42 套精选风格（24 张 `1280×960` 真实官网实拍置顶）**：每条均包含精确 6 色 HEX 色板、排版要点、反 AI 味禁令、90 分精炼设计规范提示词与安全外链。
- **三步详情页体验**：
  1. 真实官网预览 + **`跳转原网站体验 ↗`**
  2. 同风格类似设计 UI 样板（100% 原创实时渲染）
  3. **两段式专属提示词生成器**（`从零生成原型` / `给已有 HTML 换皮`，默认零 Token 模板秒出；可选 DeepSeek 深度改写）
- **V4 效率套件**：收藏夹（`localStorage` 持久化）、`仅看实拍` 筛选、双风格并排对比、**单文件 HTML 骨架下载/复制**、**待发布储备库**（64 个去重网站，30 已发布 / 34 待发布）。
- **合规护城河**：机器可读红线规则（`compliance/guardrails.json`）+ 自动校验器（`compliance/validator.py`），每条生成提示词自动附带原创合规红线，页面底部提供免责声明与反馈下架通道。

---

## 快速启动

### Windows 一键启动
双击根目录 **`start.bat`**，会自动启动本地服务并在浏览器打开 `http://127.0.0.1:8766`。

### 命令行启动
```powershell
python server.py --host 127.0.0.1 --port 8766
```

### 常用维护命令
```powershell
# 校验风格库与合规红线
python compliance/validator.py data/styles.json

# 运行单元测试（15 项）
python -m unittest discover -s tests -v

# 批量抓取真实官网 1280x960 截图
python capture_screenshots.py

# 命令行收录新网站（默认零 Token 自动规则分类，加 --use-ai 启用 DeepSeek）
python ingest_site.py https://example.com
```

---

## REST API 概览

| 方法 | 路径 | 说明 |
| :--- | :--- | :--- |
| `GET` | `/api/health` | 健康检查与风格/实拍统计 |
| `GET` | `/api/styles` | 列表检索（`?q=&category=&color=&vibe=&framework=`） |
| `GET` | `/api/styles/<id>` | 单条风格详情 |
| `GET` | `/api/styles/<id>/starter-html` | 单文件 HTML 骨架（`?goal=&download=1`） |
| `POST` | `/api/generate-prompt` | 自适应提示词生成（零 Token / 可选 DeepSeek） |
| `POST` | `/api/ingest` | URL 自动抓取、SSRF 防护、自动分类与合规入库 |
| `GET` | `/api/backlog` | 查看 64 个去重储备网址与发布状态 |
| `GET` | `/api/compliance` | 获取合规政策、红线尾注与免责声明 |
| `POST` | `/api/feedback` | 反馈与权利人下架申请（写入 `data/feedback.jsonl`） |

---

## Docker 部署

```bash
docker build -t vibedeck .
docker run -d --name vibedeck -p 8766:8766 -e DEEPSEEK_API_KEY="可选" vibedeck
```

> 若需对外商用上线，建议在反向代理（Nginx / Caddy）前配置 HTTPS、限流及必要的登录校验。
