---
name: ui-artisan
description: >-
  Dual-mode visual art-direction skill that turns any website screenshot or URL
  into either (A) blind-test-grade, de-branded, precision AI design prompt specs
  (`design_spec_prompt` / `typography` / `anti_ai_rules` — ultra low token, ideal
  for batch-upgrading all VibeDeck styles), or (B) a bespoke single-file,
  zero-dependency original HTML showcase with headless Chrome side-by-side QA
  scoring (>= 85/100). Use when the user mentions "ui-artisan", wants to capture
  the feeling/氛围/气场 of a flagship website as a prompt spec or demo page, or
  upgrades VibeDeck (采风) style prompts/previews.
---

# UI Artisan — 双模式视觉设计语言提炼与精雕技能

本技能用于把任意**官网截图或 URL**提炼为具备大厂级 **feeling（氛围、光影、构图重心与材质质感）** 的高水准资产，支持按需切换两种模式：

| 模式 | 名称 | 产出物 | Token 消耗 | 适用场景 |
| :--- | :--- | :--- | :--- | :--- |
| **模式 A（推荐默认）** | **`prompt-spec` · 盲测级高精提示词模式** | 可直接让没看过原图的 AI 一次性还原 85%+ 神韵的工程级 `design_spec_prompt`（及校准 `typography`、`anti_ai_rules`） | **极低**（相比 HTML 省 80%+） | **全站 49～67 套风格批量升级**、把任意官网视觉反译为精准提示词 |
| **模式 B（按需精雕）** | **`demo-html` · 精雕样板模式** | 单文件、零依赖、原创 HTML/CSS/SVG 样板 + 无头 Chrome 截图对比打分 QA（≥ 85 分） | 较高 | 为站内**少数招牌热门风格**制作 `web/demos/<id>.html` 镇站标杆 |

> **如何选择模式**：如果用户说“写提示词 / 批量升级 styles.json / 省额度”，自动走 **模式 A**；只有用户明确要求“做 HTML 样板 / 精雕 demo / 截图对比 QA”，才走 **模式 B**。

---

## 一、核心原则与合规红线（两种模式通用）

1. **100% 原创去品牌化**：
   - 只提炼**设计语言、构图坐标、光影配方、色彩权重与材质工艺**，绝不复刻第三方源码、商标、Logo、原画立绘或受版权保护素材。
   - 若涉及 `Z:\agent调用\ui-prompt-hub` 仓库，必须零命中 `compliance/guardrails.json` 中的 `banned_brand_terms`。
2. **禁止空洞形容词**：
   - 严禁只写“大气、高级、炫酷、有科技感、现代简约”等 AI 废话；必须落到**具体比例、方位坐标、HEX 色域、渐变走向、圆角上限、描边粗细、材质做法与避坑硬规则**。
3. **忠实还原原图明暗基调**：
   - 禁止无视原图真实光感把页面默认涂成死黑底或纯平色块。

---

## 二、模式 A：`prompt-spec`（盲测级高精提示词模式 · 批量升级首选）

### 核心验收标准：「盲测精度标准（Blind-Test Precision Standard）」
> **把每个提示词当成给“从未看过原官网截图的另一个 AI”下发的施工图**：如果对方仅凭你写的 `design_spec_prompt`，不追问、不看图，就能一次性还原出原站 **85% 以上**的构图重心、光影层次、字号节奏、圆角/描边/材质质感，才算合格。

### 执行流程
1. **看图提取实测参数**：
   - 有参考截图（如 `web/screenshots/<id>.png`）：用 `read_file`（`MediaResolution: "medium"` 或 `"high"`）查看真实画面；
   - 仅有 URL：先用无头 Chrome 截取 `1280×960` 参考图再看图。
2. **按 6 段正向工程蓝图模板输出 `design_spec_prompt`（总长约 650～950 字；所有负面禁令统一归口至 `anti_ai_rules`，避免与导出时的 `Things to avoid` 重复稀释指令）**：
   1. **【画布与明暗基调】**：视口布局模式（全出血首屏/分栏/Bento/杂志网格）、明暗定调、主/辅/强调/文字精确 HEX 与大致面积占比。
   2. **【背景光影配方】**：主光源方位坐标（百分比）、多层 `radial-gradient` / `linear-gradient` 色标走向、抽象氛围层（斜向光束/远山烟岚/网格/噪点）与文字区托底对比层做法。
   3. **【精确构图与区块坐标】**：列出每个核心区块的锚点位置、宽高比例、对齐方式与层级关系（以 `1280×960` 为基准给出百分比或像素区间，如顶栏高 `72px`、左下主视觉区 `left: 5%; bottom: 4.5%`、右下悬浮卡 `right: 5%; bottom: 6%; 220×286px`）。
   4. **【逐组件材质与尺寸规格】**：逐项写清顶栏、主标题/副标、主/次按钮、悬浮卡/徽标的字号比、字重、字距、圆角上限（若有例外如“仅胶囊按钮与圆形符号允许圆角”，必须显式写清）、描边粗细与颜色、内高光/投影与特殊工艺（漆面暗光/拉丝金/毛玻璃/纸感/SVG 滤镜）。
   5. **【动效与交互约束】**：克制微动效（及 `prefers-reduced-motion`）、首屏默认干净无弹窗遮挡、兼容窄屏/4:3 弹窗的缩放断点策略。
   6. **【通用工具组件映射】**（80～120 字，防长页面下半截破功）：明确写死该风格下 **输入框、主/次按钮（均写明圆角值）、数据卡片、表格/列表、标签激活态** 的底色、边框粗细/颜色与圆角上限；确保套入博客、多视图或长表单工具时首屏以下不退化成默认浏览器或 AI 模板样式。
3. **盲测自检清单（6 项全过才准写入）**：
   - [ ] **光影不模糊**：是否给出了光源方位百分比 + 渐变色标走向？
   - [ ] **构图可定位**：每个核心模块是否都有锚点、比例或像素区间（没看过图的人能摆对位置）？
   - [ ] **材质与圆角无歧义**：按钮、边框、标题肌理是否写清了圆角数值及例外、描边粗细与 CSS/SVG 工艺？
   - [ ] **多屏不破功**：是否补齐了【通用工具组件映射】，并避免把 `body` 锁死 `overflow: hidden` 吞掉用户后续表单？
   - [ ] **零重复与去品牌化**：负面禁令是否仅放在 `anti_ai_rules`（避免与导出 `Things to avoid` 重复），且 0 空洞形容词、0 第三方品牌词？
   - [ ] **防翻车到位**：`anti_ai_rules` 是否明确写出了该风格最容易被 AI 写崩的 3～5 条硬禁令？
   - [ ] **微操去 AI 味到位**：若涉及 Dashboard/SaaS/后台/数据卡片类风格，是否已在 `anti_ai_rules` 与对应区块规范中显式融入下方「五、微操去 AI 味 6 条硬检查项」？
4. **配套字段校准（写入 `data/styles.json` 时）**：
   - `typography`：按真实视觉气质更新 `heading`、`body`、`scale`；
   - `anti_ai_rules`：提炼 3～5 条与该站高度相关的具体禁令；
   - `design_spec_prompt`：填入上述 6 段工程级提示词（结尾无需手写合规声明，`prompt_engine.py` 会自动附加 `mandatory_prompt_footer`）。
5. **合规自检**：
   - 修改 `data/styles.json` 后运行：`python Z:\agent调用\ui-prompt-hub\compliance\validator.py Z:\agent调用\ui-prompt-hub\data\styles.json`，确保返回 `Styles are valid.`。

### 标杆示例（`wuxia-ink-motion` · 模式 A 盲测级工程蓝图）
> 【画布与明暗基调】100vw×100vh 全出血首屏海报（`overflow: hidden`，基准画布 `1280×960`），整体炽亮暖金主调（非暗黑）：暖米金云雾约占 60%（`#fffdf2 → #f8cf76`），右侧赤橙烈焰场约 25%（`#e45a18 → #b02a0c`），顶部深酒红通栏与朱红按钮占 10%（`#160304 → #6a0a0d`），鎏金（`#d9a04a`）仅作细线与角饰点缀（≤5%）。  
> 【背景光影配方】严禁纯平底或死黑底。底层叠加：`radial-gradient(ellipse 62% 66% at 30% 24%, #fffdf2 0%, #fff1be 22%, #f8cf76 48%, transparent 78%)` 主光源 + `radial-gradient(ellipse 56% 74% at 84% 58%, rgba(228,90,24,0.94) 0%, rgba(176,42,12,0.78) 40%, transparent 78%)` 右侧烈焰场；叠层用模糊内联 SVG 铺斜向破空剑气光束、远山烟岚剪影、右侧缓慢旋转的虚实弧笔气旋轮；左下标题区下方仅克制垫入 `radial-gradient(ellipse 56% 42% at 24% 84%, rgba(62,24,10,0.32) 0%, transparent 70%)` 焦茶托底确保白字锐利。  
> 【精确构图与区块坐标】① 顶部通栏导航 `height: 72px; top: 0`；② 导航正下方右侧挂社交图标条 `top: 84px; right: 26px`，5 枚 `34×34px` 间距 `8px`；③ 左下非对称核心海报区 `left: 5% (64px); bottom: 4.5% (42px)`，宽约 `680px`，自上而下依次为飞白大标题+右下篆印、细线副标、主按钮与方徽标并排行、底部居中两条次级文字链；④ 右下悬浮体验卡 `right: 5.3% (68px); bottom: 6.5% (62px)`，尺寸 `222×286px`，与左下主视觉形成对角线平衡。  
> 【逐组件材质与尺寸规格】① 顶栏：`linear-gradient(90deg, #160304 0%, #2d0507 18%, #6a0a0d 72%, #500709 100%)`，左端 `152×46px` 白色飞白书法 Logo + 微型朱红方印，中右单行排列 9–10 项 `14px` 暖白衬线/宋体导航（重点项右上 `top:-5px; right:-13px` 挂 `15px` 高红底白字微角标「热/新/火」），最右 `60×30px` 暖白实心方角登录按钮（`border-radius: 2px`、酒红字 `#5b090c`）；② 主标题：三字紧凑排布，高张力白色飞白毛笔大字（可用 SVG `feTurbulence`+`feDisplacementMap` 模拟宣纸干笔边缘与白墨溅点），右下紧贴 `42×58px` 朱红镂空篆刻印章（`#d41e1d → #9e0e10`）；③ 副标：`560px` 宽，左右两侧 `1.5px` 白色渐隐横线夹持 `32px` 宽字距（`0.28em`）粗衬线白字；④ 主按钮：`472×102px`，`border-radius: 2px`，`1.5px solid #d9a04a` 鎏金外框 + `inset 4px` 暗金内线，背景用多层赤红径向漆面暗光渐变（`#5d0507 → #bf1012 → #640507`）配左侧纯白下载书签 SVG 与 `32px` 白字；右侧 `gap: 18px` 并排 `100×126px` 适龄式方徽标（`border-radius: 10px`、黑框白底、上琥珀金 `16+` 下黑字提示）；⑤ 次级链：居中于主按钮下方 `margin-top: 18px`，两枚 `20px` 带下划线 `»` 文字链接，间距 `34px`；⑥ 右下悬浮卡：深朱红竖向渐变（`#6b0608 → #830b0f → #590406`）+ `1px solid rgba(236,200,136,0.78)` 细金框 + 外扩 `7px` 四角雕花金线与顶底菱芒 SVG；内含 `96×62px` 纯白祥云 SVG、`19px` 标题、`14.5px` 副文与 `158×36px` 横向拉丝金矩形按钮（`#986b24 → #ebd082 → #8d601e`）。  
> 【动效与交互约束】仅保留缓慢旋转虚实弧轮（54s–78s）、约 22 颗柔和上升鎏金余烬微粒、主按钮悬停斜向扫光与 ≤10px 轻量鼠标视差；严格响应 `prefers-reduced-motion: reduce`。首屏默认关闭所有弹窗与 Toast，保持海报纯净；`<=1080px` 与 `<=780px` 断点等比缩放左下与右下锚点防重叠。  
> 【硬禁令与防翻车红线】① 严禁退回通用居中四行卡片模板；② 严禁使用冷调赛博蓝紫渐变或死黑底；③ 严禁把主按钮做成大圆角软气泡或铺设廉价密集斜条纹；④ 严禁用规整几何椭圆拼贴冒充水墨刀气；⑤ 严禁保留第三方品牌词、原画立绘或外链 CDN。

---

## 三、模式 B：`demo-html`（精雕样板模式 · 招牌风格按需使用）

### 3 步闭环
1. **第 1 步：视觉拆解蓝图**：按模式 A 的 6 段工程蓝图先写出规格。
2. **第 2 步：独立精雕单文件 HTML**：
   - 全部 HTML / CSS / SVG / JS 内联在单个 `.html` 文件，零外链图片/字体/CDN。
   - 同时适配 **`1280×960` 全屏** 与 **`~600×450`（4:3 弹窗 iframe）** 缩放不崩、无滚动条。
   - 首屏初始状态干净（弹窗/Toast 默认关闭），尊重 `prefers-reduced-motion`；涉及导航/数据/列表组件时，编码阶段直接对照下方「五、微操去 AI 味 6 条硬检查项」自检。
3. **第 3 步：合规自检 + 无头 Chrome 截图对比打分 QA（≥ 85 分门禁）**：

   > Windows PowerShell 5.1 提醒：不要使用 `&&` 或 `||`，使用 `;` 分隔命令。

   ```powershell
   $htmlPath = '<目标 HTML 绝对路径>'
   $content = Get-Content -Raw -Encoding UTF8 $htmlPath
   $guardPath = 'Z:\agent调用\ui-prompt-hub\compliance\guardrails.json'
   if (Test-Path $guardPath) {
     $guard = Get-Content -Raw -Encoding UTF8 $guardPath | ConvertFrom-Json
     $hits = @($guard.banned_brand_terms | Where-Object { $content.Contains($_) })
     Write-Output ("BANNED_HITS=" + ($hits -join ','))
   }
   $extLinks = [regex]::Matches($content, 'https?://[^\s"''>]+') | ForEach-Object { $_.Value }
   Write-Output ("EXT_LINKS=" + ($extLinks -join ','))
   ```

   ```powershell
   $chrome = 'C:\Program Files\Google\Chrome\Application\chrome.exe'
   $html = '<目标 HTML 绝对路径>'
   $png = '<QA 输出 PNG 绝对路径>'
   $uri = ([System.Uri]$html).AbsoluteUri
   Start-Process -FilePath $chrome -ArgumentList @('--headless=new','--disable-gpu','--hide-scrollbars','--no-first-run','--window-size=1280,960','--virtual-time-budget=3000',"--screenshot=$png",$uri) -Wait -NoNewWindow
   Get-Item $png | Select-Object FullName, Length, LastWriteTime
   ```

   用 `read_file`（`MediaResolution: "high"`）并排对比参考图与 QA 截图，按 5 维打分（各 20 分，总分 100）：
   - **构图重心（20）**：导航密度、主视觉偏置比例、悬浮卡/徽标位置
   - **光影层次（20）**：明暗基调、主光源方向、色彩过渡自然度
   - **字体气场（20）**：标题体量、字距节奏、装饰线/印章气质
   - **按钮与边框材质（20）**：漆面/描边/内高光、角饰、次级按钮材质
   - **原创合规度（20）**：100% 原创品牌文案与内联 SVG、零违禁词、零外链

   **门禁**：总分 `< 85` 或存在遮挡/折行/发灰/廉价纹理，必须自我精修并重新截图复核，达标（≥ 85）后再交付。

---

## 四、反模式清单（两种模式通用）

- 禁止退回通用 4 行 `mini` 卡片骨架描述或实现。
- 禁止无视参考图明暗基调硬套暗黑背景。
- 禁止只写“高级感/科技感/大气”等空洞形容词而不给具体色彩比例、光影方位坐标、圆角描边数值与材质做法。
- 禁止在主按钮上铺设廉价密集斜条纹，或用规整几何椭圆拼贴冒充水墨/光效。
- 禁止保留任何第三方品牌词、原画 URL 或外部 CDN。

---

## 五、微操去 AI 味 6 条硬检查项（组件级精修，两种模式通用）

> 宏观层靠上方 6 段蓝图定氛围与构图，微观层（尤其是 Dashboard / SaaS / 后台 / 数据卡片 / 列表页）必须额外过这 6 条硬检：

1. **跨区基线与间距纪律**：侧栏品牌/标题与主内容顶栏/面包屑保持同一水平基线，一级图标与文字左边界严格贴齐垂直网格线；清除多余的折叠按钮与重复分组。
2. **图标降噪与色彩克制**：禁止花哨彩色圆角方块图标与装饰 Emoji（`📁 / 🔥 / 🏠 / 🛒`）混搭；一级导航统一单色 1px 线框图标，二级缩进子项彻底取消图标只靠缩进表层级；高饱和色仅留给语义状态（红点提醒、正负涨跌、逾期/完成标签）。
3. **导航扁平化与去计数噪音**：用不可折叠的静态大写宽字距分组标签（如 `TRANSACTIONS / ACCOUNTS`）替代多余手风琴；移除每行挂满数字的角标噪音，仅保留父级汇总数与可操作待办数；侧栏与面包屑命名严格一致。
4. **删假图表，换真实信息密度**：严禁无坐标轴、无日期、无数值的“呼吸灯点阵/纯装饰假柱图”；改为具体 KPI 拆解列（如收入/支出/结余）并强制为涨跌指标补齐对比基准（如 `+8.2% vs last month`）。
5. **组件形态做减法**：删掉冗余的模块二级大标题，用极简水平文字 Tab + 单条锐利底部下划线替代笨重的边框胶囊切换按钮。
6. **真实业务颗粒度与符号严谨**：卡片/列表数据必须带真实业务锚点（流水号如 `TXN-041`、明确正负号如 `-$128.00`、明确到期日或周期如 `Due Apr 2 / Weekly` 及清晰状态胶囊），拒绝像假 Demo 一样漏符号、漏日期的空壳数据。
