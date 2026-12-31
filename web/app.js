/* UI Prompt Hub — vanilla ES6 frontend (no build step, no innerHTML) */
(() => {
  'use strict';

  /* ------------------------------------------------------------ Constants */
  const PALETTE_KEYS = ['bg', 'surface', 'text', 'muted', 'accent', 'border'];
  const PALETTE_LABELS = { bg: '背景', surface: '面板', text: '正文', muted: '次要', accent: '强调', border: '描边' };
  const PALETTE_FALLBACK = { bg: '#111316', surface: '#1a1e24', text: '#eef1f5', muted: '#8e98a6', accent: '#f5c518', border: '#2d343e' };
  const ARCH_LABELS = {
    tactical: ['战术网格', 'TACTICAL'], obsidian: ['工程控制台', 'OBSIDIAN'], editorial: ['杂志编排', 'EDITORIAL'],
    ink: ['水墨卷轴', 'INK'], paper: ['纸感卡片', 'PAPER'], brutal: ['粗野冲击', 'BRUTAL'],
    swiss: ['国际网格', 'SWISS'], glass: ['毛玻璃', 'GLASS'], pixel: ['像素街机', 'PIXEL'],
    terminal: ['终端数据', 'TERMINAL'], botanical: ['植物手作', 'BOTANICAL'], bento: ['便当模块', 'BENTO'],
    sketch: ['手绘简笔', 'SKETCH'], 'retro-os': ['复古桌面', 'RETRO OS'],
    'poster-dark': ['暗黑海报', 'POSTER'], handheld: ['潮玩掌机', 'HANDHELD'],
    'museum-dark': ['数字展馆', 'MUSEUM'],
    'sidebar-dark': ['暗黑悬浮侧栏', 'SIDEBAR'],
    'cloud-bento': ['云雾看板', 'BENTO'],
    'swiss-editorial': ['瑞士画册', 'SWISS ED'],
  };
  const COLOR_LABELS = {
    'yellow-dark': '警戒黄', obsidian: '黑曜石', 'warm-paper': '暖纸', 'acid-green': '酸性绿',
    'ocean-blue': '深海蓝', 'ink-neutral': '墨灰', terracotta: '陶土', 'pastel-light': '柔彩',
  };
  const COLOR_FALLBACK = {
    'yellow-dark': '#f5c518', obsidian: '#6ee7b7', 'warm-paper': '#c2410c', 'acid-green': '#ff3d00',
    'ocean-blue': '#38bdf8', 'ink-neutral': '#e63329', terracotta: '#b5562d', 'pastel-light': '#e25744',
  };
  const FW_LABELS = { html: 'HTML', tailwind: 'Tailwind', react: 'React' };
  const CATEGORY_TABS = ['游戏与娱乐', '工具与SaaS', '创意与艺术', '阅读与内容', '电商与品牌', '数据与金融'];
  const ALL_TAB_LABEL = '全部发现';
  const FALLBACK_MESSAGES = {
    'DeepSeek API key is not configured': '未检测到 DeepSeek API Key，已使用零 Token 模板引擎生成。',
    'DeepSeek unavailable or response failed validation': 'DeepSeek 暂时不可用或返回内容未通过合规校验，已降级为零 Token 模板引擎。',
    'rate limit reached': 'AI 改写请求过于频繁，已降级为零 Token 模板引擎。',
  };
  const HEX_RE = /^#[0-9a-fA-F]{6}$/;
  const prefersReduced = () => window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const state = {
    q: '', category: '', vibe: '', framework: '', color: '',
    styles: [], catalog: [], facets: null,
    reqId: 0, controller: null,
    vibesExpanded: false, drawerOpen: false,
    detail: null, lastPrompt: '', copyTimer: null,
    ingestBusy: false,
  };

  const FAV_KEY = 'ui_prompt_hub_favs_v1';
  try { const saved = JSON.parse(localStorage.getItem(FAV_KEY) || '[]'); state.favorites = new Set(safeArray(saved).map(strValue => String(strValue))); } catch (err) { state.favorites = new Set(); }
  const USER_KEY = 'vibedeck_user_v1', LIKES_KEY = 'vibedeck_likes_v1';
  try { state.user = JSON.parse(localStorage.getItem(USER_KEY) || 'null'); } catch (_) { state.user = null; }
  try { state.likes = new Set(safeArray(JSON.parse(localStorage.getItem(LIKES_KEY) || '[]')).map(String)); } catch (_) { state.likes = new Set(); }
  state.view = 'popular';
  state.favoritesOnly = false;
  state.shotOnly = false;
  state.compare = [];
  state.backlog = [];
  state.backlogFilter = 'pending';

  /* -------------------------------------------------------------- Helpers */
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const str = (v) => (v === null || v === undefined ? '' : String(v));

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function safeHex(v, fallback) {
    return typeof v === 'string' && HEX_RE.test(v) ? v : fallback;
  }

  function safeExternalUrl(raw) {
    if (typeof raw !== 'string' || !raw.trim()) return null;
    try {
      const url = new URL(raw.trim());
      return url.protocol === 'https:' || url.protocol === 'http:' ? url.href : null;
    } catch (err) {
      return null;
    }
  }

  function normalizeSiteUrl(raw) {
    const value = str(raw).trim();
    if (!value || /\s/.test(value)) return null;
    const withScheme = /^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(value) ? value : `https://${value}`;
    const href = safeExternalUrl(withScheme);
    if (!href) return null;
    try {
      const parsed = new URL(href);
      return parsed.hostname && parsed.hostname.includes('.') ? href : null;
    } catch (err) {
      return null;
    }
  }

  function firstRefUrl(style) {
    const refs = safeArray(style && style.references);
    for (let i = 0; i < refs.length; i += 1) {
      const ref = refs[i];
      if (ref && typeof ref === 'object') {
        const href = safeExternalUrl(ref.url);
        if (href) return href;
      }
    }
    return null;
  }

  function archOf(code) {
    return ARCH_LABELS[code] || ['实验版式', 'CUSTOM'];
  }

  function safeArray(v) {
    return Array.isArray(v) ? v : [];
  }

  function formatFrameworks(list) {
    return safeArray(list).map((f) => FW_LABELS[f] || str(f)).filter(Boolean).join(' / ') || '—';
  }

  async function api(path, options = {}) {
    const init = { method: options.method || 'GET', signal: options.signal };
    if (options.body !== undefined) {
      init.headers = { 'Content-Type': 'application/json' };
      init.body = options.body;
    }
    const res = await fetch(path, init);
    let data = null;
    try { data = await res.json(); } catch (err) { data = null; }
    if (!res.ok) {
      const message = data && typeof data.error === 'string' && data.error.trim()
        ? data.error.trim() : `请求失败（HTTP ${res.status}）`;
      throw new Error(message);
    }
    if (data === null) {
      throw new Error('服务端返回了无效的 JSON 响应');
    }
    return data;
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (err) { /* fall through to legacy path */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '0';
      ta.style.left = '0';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      ta.setSelectionRange(0, text.length);
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (err) {
      return false;
    }
  }

  function toast(message) {
    const openDialog = $('dialog[open]');
    let region = $('#toastRegion');
    if (openDialog) {
      let dlgRegion = $('.dialog-toast-region', openDialog);
      if (!dlgRegion) {
        dlgRegion = el('div', 'toast-region dialog-toast-region');
        dlgRegion.setAttribute('aria-live', 'polite');
        dlgRegion.setAttribute('aria-atomic', 'true');
        openDialog.append(dlgRegion);
      }
      region = dlgRegion;
    }
    while (region.children.length >= 3) region.firstElementChild.remove();
    const node = el('div', 'toast', message);
    region.appendChild(node);
    window.setTimeout(() => {
      node.classList.add('is-out');
      window.setTimeout(() => node.remove(), 240);
    }, 3200);
  }

  function showDialog(dlg) {
    if (!dlg) return;
    if (typeof dlg.showModal === 'function') {
      if (!dlg.open) dlg.showModal();
    } else {
      dlg.setAttribute('open', '');
    }
  }

  function closeDialog(dlg) {
    if (!dlg) return;
    if (typeof dlg.close === 'function' && dlg.open) dlg.close();
    else dlg.removeAttribute('open');
  }

  /* ------------------------------------------------- Live micro-UI preview */
  // Builds the mockup purely with createElement/textContent; CSS (data-arch)
  // gives each layout archetype its own geometry, type and surface treatment.
  function renderPreview(style) {
    const arch = ARCH_LABELS[style && style.layout_archetype] ? style.layout_archetype : 'swiss';
    const palette = (style && style.palette) || {};
    const mock = (style && style.preview_mockup) || {};
    const root = el('div', 'mini');
    root.dataset.arch = arch;
    root.setAttribute('aria-hidden', 'true');
    PALETTE_KEYS.forEach((key) => root.style.setProperty(`--p-${key}`, safeHex(palette[key], PALETTE_FALLBACK[key])));

    if (arch === 'sidebar-dark') {
      const wrap = el('div', 'sb-stage');

      // Left expanded dark sidebar
      const left = el('div', 'sb-panel sb-expanded');
      const brand = el('div', 'sb-brand');
      const logo = el('span', 'sb-logo');
      logo.append(el('i'));
      brand.append(logo, el('span', 'sb-brand-name', str(mock.brand) || '协同台'));
      const switcher = el('div', 'sb-switcher');
      switcher.append(el('span', '', str(mock.cta) || '任务管理'), el('span', 'sb-caret', '⇅'));

      const navList = el('div', 'sb-nav');
      const navItems = safeArray(mock.nav).length ? safeArray(mock.nav).slice(0, 3) : ['概览', '消息', '日程'];
      const navIcons = ['▦', '◉', '▤'];
      navItems.forEach((label, idx) => {
        const row = el('div', 'sb-nav-row');
        row.append(el('span', 'sb-ico', navIcons[idx] || '•'), el('span', 'sb-label', str(label)));
        if (idx === 1) row.append(el('span', 'sb-badge', '99+'));
        navList.append(row);
      });

      const group = el('div', 'sb-group');
      const groupHead = el('div', 'sb-group-head');
      groupHead.append(el('span', '', '任务分组'), el('span', 'sb-caret', '⌃'));
      const tree = el('div', 'sb-tree');
      const statusRows = [
        { cls: 'is-cyan', shape: '●', label: '进行中', count: '' },
        { cls: 'is-violet', shape: '▲', label: '已暂停', count: '' },
        { cls: 'is-red is-active', shape: '■', label: '缺陷修复', count: '12' },
        { cls: 'is-lime', shape: '★', label: '已完成', count: '' },
      ];
      statusRows.forEach((item) => {
        const r = el('div', `sb-tree-row${item.cls.includes('is-active') ? ' is-active' : ''}`);
        r.append(el('span', `sb-status ${item.cls}`, item.shape), el('span', 'sb-label', item.label));
        if (item.count) r.append(el('span', 'sb-badge', item.count));
        tree.append(r);
      });
      group.append(groupHead, tree);
      left.append(brand, switcher, navList, el('div', 'sb-divider'), group);

      // Right collapsed icon rail + animated floating project popover
      const right = el('div', 'sb-right');
      const rail = el('div', 'sb-panel sb-rail');
      const railLogo = el('span', 'sb-logo sb-logo-sm');
      railLogo.append(el('i'));
      rail.append(railLogo, el('div', 'sb-rail-switch', '⇅'));
      [
        { icon: '▦', dot: '' },
        { icon: '◉', dot: 'is-violet' },
        { icon: '▤', dot: '' },
        { icon: '☰', dot: '' },
        { icon: '◫', dot: 'is-cyan', active: true },
        { icon: '⚙', dot: '' },
      ].forEach((b) => {
        const btn = el('div', `sb-rail-btn${b.active ? ' is-active' : ''}`, b.icon);
        if (b.dot) btn.append(el('span', `sb-dot ${b.dot}`));
        rail.append(btn);
      });

      const pop = el('div', 'sb-popover');
      const projects = [
        { color: '#7c6af7', glyph: '◆', name: '云链工作台', sub: '协作 · 界面规范' },
        { color: '#f25c54', glyph: '◈', name: '研发套件', sub: '工程 · 组件体系' },
        { color: '#2cc5f6', glyph: '◎', name: '空间构筑', sub: '建筑 · 网页构建' },
        { color: '#ec5fa7', glyph: '▟', name: '增长实验室', sub: '咨询 · 视觉插画' },
      ];
      projects.forEach((p, idx) => {
        const row = el('div', `sb-pop-row sb-pop-row-${idx + 1}`);
        const grip = el('span', 'sb-grip', '⋮⋮');
        const ava = el('span', 'sb-avatar', p.glyph);
        ava.style.background = p.color;
        const meta = el('span', 'sb-pop-meta');
        meta.append(el('span', 'sb-pop-name', p.name), el('span', 'sb-pop-sub', p.sub));
        row.append(grip, ava, meta);
        pop.append(row);
      });

      right.append(rail, pop);
      wrap.append(left, right);
      root.append(wrap);
      return root;
    }

    if (arch === 'cloud-bento') {
      const stage = el('div', 'cb-stage');
      const navBar = el('div', 'cb-nav');
      const brandEl = el('div', 'cb-brand');
      brandEl.append(el('i'), el('span', '', str(mock.brand) || '轻序'));
      const links = el('div', 'cb-links');
      (safeArray(mock.nav).length ? safeArray(mock.nav).slice(0, 4) : ['首页', '功能', '定价', '帮助'])
        .forEach((t) => links.append(el('span', '', str(t))));
      navBar.append(brandEl, links, el('span', 'cb-login', '登录'));

      const heroBox = el('div', 'cb-hero');
      heroBox.append(el('span', 'cb-tag', '✦ 智能日程编排'));
      const h1 = el('h3', 'cb-h1');
      h1.append('轻盈协作，', el('em', '', '掌控每一天'));
      heroBox.append(h1, el('span', 'cb-cta', str(mock.cta) || '免费开始体验'));

      const bento = el('div', 'cb-bento');
      const board = el('div', 'cb-board');
      [
        { title: '待办', count: '2', items: [{ cls: 'blue', tag: '产品', text: '整理首页结构' }, { cls: 'pink', tag: '设计', text: '输出图标规范' }] },
        { title: '进行中', count: '1', items: [{ cls: 'blue', tag: '研发', text: '联调状态看板' }] },
        { title: '已完成', count: '1', items: [{ cls: 'mint', tag: '发布', text: '完成体验验收' }] },
      ].forEach((c) => {
        const col = el('div', 'cb-col');
        const ch = el('div', 'cb-col-h');
        ch.append(el('span', '', c.title), el('span', '', c.count));
        col.append(ch);
        c.items.forEach((it) => {
          const card = el('div', 'cb-task');
          card.append(el('span', `cb-chip ${it.cls}`, it.tag), el('div', '', it.text));
          col.append(card);
        });
        board.append(col);
      });

      const metric = el('div', 'cb-metric');
      const ringWrap = el('div', 'cb-ring-wrap');
      const svgNS = 'http://www.w3.org/2000/svg';
      const svg = document.createElementNS(svgNS, 'svg');
      svg.setAttribute('class', 'cb-ring');
      svg.setAttribute('viewBox', '0 0 100 100');
      const cBg = document.createElementNS(svgNS, 'circle');
      cBg.setAttribute('class', 'cb-bg'); cBg.setAttribute('cx', '50'); cBg.setAttribute('cy', '50'); cBg.setAttribute('r', '42');
      const cFg = document.createElementNS(svgNS, 'circle');
      cFg.setAttribute('class', 'cb-fg'); cFg.setAttribute('cx', '50'); cFg.setAttribute('cy', '50'); cFg.setAttribute('r', '42');
      svg.append(cBg, cFg);
      ringWrap.append(svg, el('span', 'cb-ring-num', '68%'));
      metric.append(ringWrap, el('span', 'cb-metric-lbl', '本周目标进度'));

      bento.append(board, metric);
      stage.append(navBar, heroBox, bento);
      root.append(stage);
      return root;
    }

    if (arch === 'swiss-editorial') {
      const stage = el('div', 'sw-stage');
      const topBar = el('div', 'sw-top');
      const c1 = el('div', 'sw-cell'); c1.append(el('span', 'sw-logo', str(mock.brand) || '®素集'));
      const c2 = el('div', 'sw-cell sw-note', 'CURATED IDEAS & VISUAL OBJECTS · 01');
      const c3 = el('div', 'sw-cell sw-menu', '≡');
      topBar.append(c1, c2, c3);

      const mid = el('div', 'sw-mid');
      const left = el('div', 'sw-left');
      left.append(el('span', 'sw-poster-mark', '26'));
      const floatCard = el('div', 'sw-float-card');
      floatCard.append(el('p', '', '打破常规比例，用网格与纸感呈现独立视觉季刊。'), el('span', 'sw-pill-btn', '浏览本期 →'));
      const bigLeft = el('h3', 'sw-big-left');
      bigLeft.append('观念、', el('span', '', '廓形'), document.createElement('br'), '与日常表达');
      left.append(floatCard, bigLeft);

      const right = el('div', 'sw-right');
      const manifesto = el('div', 'sw-manifesto');
      const metaRow = el('div', 'sw-meta-row');
      metaRow.append(el('span', '', '[INDEX / 04]'), el('span', 'sw-reg', '®'));
      const mBody = el('div');
      const h2 = el('h4', 'sw-h2');
      h2.append(el('span', 'pk', '专注'), document.createElement('br'), '是唯一穿越', document.createElement('br'), el('span', 'muted', '周期的风格'));
      const rowPlus = el('div', 'sw-row-plus');
      rowPlus.append(el('span', 'sw-note', 'ISSUE 2026'), el('span', 'sw-plus', '+'));
      mBody.append(h2, rowPlus);
      manifesto.append(metaRow, mBody);

      const darkBand = el('div', 'sw-dark-band');
      const dLeft = el('div');
      dLeft.append(el('div', 'sw-dark-title', '当代空间特展'), el('div', 'sw-dark-sub', '12.17 — 01.24 · 10:00–20:00'));
      darkBand.append(dLeft, el('span', 'sw-dark-cta', '预约观展 →'));
      right.append(manifesto, darkBand);

      mid.append(left, right);
      const foot = el('div', 'sw-foot');
      foot.append(el('span', '', '©2026 素集视觉出版'), el('span', '', 'SWISS GRID EDITION'));
      stage.append(topBar, mid, foot);
      root.append(stage);
      return root;
    }

    const brandText = str(mock.brand);

    const top = el('header', 'mini-top');
    const brand = el('div', 'mini-brand');
    const mark = el('span', 'mini-mark');
    if (arch === 'ink' && brandText) mark.textContent = brandText.slice(0, 1);
    brand.append(mark, el('span', 'mini-brand-text', brandText));
    top.append(brand);

    const nav = el('nav', 'mini-nav');
    safeArray(mock.nav).slice(0, 4).forEach((item, i) => {
      nav.append(el('span', `mini-nav-item${i === 0 ? ' is-active' : ''}`, str(item)));
    });
    top.append(nav);

    const hero = el('div', 'mini-hero');
    const copy = el('div', 'mini-copy');
    copy.append(
      el('div', 'mini-h', str(mock.headline)),
      el('div', 'mini-sub', str(mock.subtitle))
    );
    const actions = el('div', 'mini-actions');
    actions.append(
      el('span', 'mini-cta', str(mock.cta)),
      el('span', 'mini-cta-ghost', str(safeArray(mock.nav)[0]))
    );
    copy.append(actions);
    hero.append(copy);

    const metrics = el('div', 'mini-metrics');
    safeArray(mock.metrics).slice(0, 3).forEach((m) => {
      const item = (m && typeof m === 'object') ? m : {};
      const cell = el('div', 'mini-metric');
      cell.append(el('span', 'mini-metric-v', str(item.value) || '—'), el('span', 'mini-metric-l', str(item.label)));
      metrics.append(cell);
    });

    const cards = el('div', 'mini-cards');
    safeArray(mock.cards).slice(0, 3).forEach((c) => {
      const item = (c && typeof c === 'object') ? c : {};
      const card = el('div', 'mini-card');
      card.append(
        el('span', 'mini-tag', str(item.tag)),
        el('span', 'mini-ct', str(item.title)),
        el('span', 'mini-cd', str(item.desc))
      );
      cards.append(card);
    });

    const inner = el('div', 'mini-inner');
    inner.append(top, hero, metrics, cards);
    root.append(el('div', 'mini-deco'), inner);
    return root;
  }

  /* ------------------------------------------------------------ Facets/UI */
  function hasActiveFilters() {
    return Boolean(state.q || state.category || state.vibe || state.framework || state.color || state.favoritesOnly);
  }

  function activeDrawerCount() {
    return [state.vibe, state.framework, state.color].filter(Boolean).length;
  }

  function syncFilterUI() {
    const searchInput = $('#searchInput');
    syncProfile();
    $('#clearFilters').hidden = !hasActiveFilters();
    $('#clearSearch').hidden = !searchInput.value;

    const count = activeDrawerCount();
    const badge = $('#filterCount');
    badge.hidden = count === 0;
    badge.textContent = String(count);

    const toggle = $('#filterToggle');
    toggle.setAttribute('aria-expanded', state.drawerOpen ? 'true' : 'false');
    toggle.classList.toggle('is-open', state.drawerOpen);

    const drawer = $('#filterDrawer');
    drawer.classList.toggle('is-open', state.drawerOpen);
    const inner = $('#filterDrawerInner');
    if (inner) {
      if (state.drawerOpen) inner.removeAttribute('inert');
      else inner.setAttribute('inert', '');
    }

    const reset = $('#resetFilters');
    if (reset) reset.disabled = !(state.vibe || state.framework || state.color);
  }

  function swatchForColorGroup(group) {
    const pool = state.catalog.length ? state.catalog : state.styles;
    const found = pool.find((s) => s && s.color_group === group && s.palette);
    const fallback = COLOR_FALLBACK[group] || '#8b8d93';
    return found ? safeHex(found.palette.accent, fallback) : fallback;
  }

  function makeChip(label, active, onClick, extraClass) {
    const btn = el('button', `chip${extraClass ? ` ${extraClass}` : ''}`);
    btn.type = 'button';
    btn.setAttribute('aria-pressed', active ? 'true' : 'false');
    if (extraClass === 'chip-fw') btn.append(el('span', '', label));
    else btn.textContent = label;
    btn.addEventListener('click', onClick);
    return btn;
  }

  function orderVibes(vibes) {
    const freq = new Map();
    const pool = state.catalog.length ? state.catalog : state.styles;
    pool.forEach((s) => safeArray(s && s.vibes).forEach((v) => freq.set(v, (freq.get(v) || 0) + 1)));
    return vibes.slice().sort((a, b) => (freq.get(b) || 0) - (freq.get(a) || 0) || a.localeCompare(b, 'zh-Hans-CN'));
  }

  function renderTabs() {
    const wrap = $('#categoryTabs');
    if (!wrap) return;
    wrap.replaceChildren();

    const cats = CATEGORY_TABS.slice();
    if (state.facets) {
      safeArray(state.facets.categories).forEach((c) => {
        const name = str(c);
        if (name && !cats.includes(name)) cats.push(name);
      });
    }

    const makeTab = (label, value) => {
      const btn = el('button', 'cat-tab', label);
      btn.type = 'button';
      const active = state.category === value;
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      btn.addEventListener('click', () => {
        if (state.category === value) return;
        state.category = value;
        applyFilters();
      });
      return btn;
    };

    wrap.append(makeTab(ALL_TAB_LABEL, ''));
    cats.forEach((cat) => wrap.append(makeTab(cat, cat)));
  }

  function renderFacets() {
    const facets = state.facets;
    const vibeWrap = $('#filterVibe');
    const fwWrap = $('#filterFramework');
    const colorWrap = $('#filterColor');
    [vibeWrap, fwWrap, colorWrap].forEach((w) => w.replaceChildren());
    if (!facets) return;

    let vibes = orderVibes(safeArray(facets.vibes).map(str).filter(Boolean));
    const LIMIT = 12;
    if (!state.vibesExpanded && vibes.length > LIMIT) {
      const visible = vibes.slice(0, LIMIT);
      if (state.vibe && !visible.includes(state.vibe)) visible.push(state.vibe);
      vibes = visible;
    }
    vibes.forEach((vibe) => {
      vibeWrap.append(makeChip(vibe, state.vibe === vibe, () => {
        state.vibe = state.vibe === vibe ? '' : vibe;
        applyFilters();
      }));
    });
    const allVibes = safeArray(facets.vibes).length;
    if (allVibes > LIMIT) {
      const toggle = el('button', 'chip chip-more', state.vibesExpanded ? '收起标签' : `展开全部 ${allVibes} 个标签`);
      toggle.type = 'button';
      toggle.setAttribute('aria-expanded', state.vibesExpanded ? 'true' : 'false');
      toggle.addEventListener('click', () => {
        state.vibesExpanded = !state.vibesExpanded;
        renderFacets();
      });
      vibeWrap.append(toggle);
    }

    safeArray(facets.frameworks).forEach((fw) => {
      fwWrap.append(makeChip(str(FW_LABELS[fw] || fw), state.framework === fw, () => {
        state.framework = state.framework === fw ? '' : fw;
        applyFilters();
      }, 'chip-fw'));
    });

    safeArray(facets.colors).forEach((group) => {
      const active = state.color === group;
      const btn = el('button', 'chip chip-color');
      btn.type = 'button';
      btn.setAttribute('aria-pressed', active ? 'true' : 'false');
      const dot = el('span', 'chip-dot');
      dot.style.background = swatchForColorGroup(group);
      dot.setAttribute('aria-hidden', 'true');
      btn.append(dot, el('span', '', COLOR_LABELS[group] || str(group)));
      btn.addEventListener('click', () => {
        state.color = state.color === group ? '' : group;
        applyFilters();
      });
      colorWrap.append(btn);
    });
  }

  function applyFilters() {
    renderTabs();
    renderFacets();
    syncFilterUI();
    loadStyles();
  }

  function clearAllFilters() {
    state.q = ''; state.category = ''; state.vibe = ''; state.framework = ''; state.color = ''; state.favoritesOnly = false; state.shotOnly = false; state.view = 'popular'; $('#viewLabel').textContent = '热门精选';
    $('#searchInput').value = '';
    applyFilters();
  }

  function resetDrawerFilters() {
    state.vibe = ''; state.framework = ''; state.color = '';
    applyFilters();
  }

  function refreshLibrary() {
    state.q = ''; state.category = ''; state.vibe = ''; state.framework = ''; state.color = '';
    const searchInput = $('#searchInput');
    if (searchInput) searchInput.value = '';
    state.catalog = [];
    state.drawerOpen = false;
    applyFilters();
  }

  /* --------------------------------------------------------- Data loading */
  function renderSkeletons() {
    const grid = $('#styleGrid');
    $('#stateBox').hidden = true;
    grid.hidden = false;
    grid.replaceChildren();
    for (let i = 0; i < 8; i += 1) {
      const card = el('div', 'skeleton-card');
      card.setAttribute('aria-hidden', 'true');
      card.append(
        el('div', 'sk sk-preview'),
        el('div', 'sk sk-line mid'),
        el('div', 'sk sk-line short')
      );
      grid.append(card);
    }
  }

  async function loadStyles() {
    if (state.controller) state.controller.abort();
    const controller = new AbortController();
    state.controller = controller;
    const seq = ++state.reqId;

    const params = new URLSearchParams();
    if (state.q.trim()) params.set('q', state.q.trim());
    if (state.category) params.set('category', state.category);
    if (state.vibe) params.set('vibe', state.vibe);
    if (state.framework) params.set('framework', state.framework);
    if (state.color) params.set('color', state.color);
    params.set('sort', state.view === 'latest' ? 'latest' : 'popular');
    const qs = params.toString();
    const isInitial = !state.catalog.length && !state.q && !state.category && !state.vibe && !state.framework && !state.color;

    if (isInitial) {
      renderSkeletons();
      $('#resultsCount').textContent = '正在载入风格库…';
    } else {
      $('#resultsCount').textContent = '正在检索…';
    }

    try {
      const data = await api(`/api/styles${qs ? `?${qs}` : ''}`, { signal: controller.signal });
      if (seq !== state.reqId) return;
      const styles = safeArray(data && data.styles).filter((s) => s && typeof s === 'object');
      state.styles = styles;
      if (data && data.facets && typeof data.facets === 'object') state.facets = data.facets;
      if (isInitial) {
        state.catalog = styles.slice();
        onCatalogReady(styles, state.facets);
      }
      renderTabs();
      renderFacets();
      syncFilterUI();
      renderGrid();
    } catch (err) {
      if (err && err.name === 'AbortError') return;
      if (seq !== state.reqId) return;
      renderError(err);
    }
  }

  function onCatalogReady(styles) {
    const select = $('#fbStyle');
    if (select) {
      safeArray($$('option', select)).slice(1).forEach((o) => o.remove());
      styles.forEach((s) => {
        const opt = el('option', '', `${str(s.name)} · ${str(s.category)}`);
        opt.value = str(s.id);
        select.append(opt);
      });
    }
  }

  function renderError(err) {
    const grid = $('#styleGrid');
    grid.hidden = true;
    grid.replaceChildren();
    $('#resultsCount').textContent = '载入失败';
    const box = $('#stateBox');
    box.hidden = false;
    box.replaceChildren();
    box.append(
      el('span', 'state-mark', '⌁'),
      el('h3', '', '风格库暂时无法载入'),
      el('p', '', err && err.message ? `服务返回：${err.message}。请确认本地服务已启动后重试。` : '请确认本地服务已启动后重试。')
    );
    const retry = el('button', 'btn btn-primary btn-pill', '重新载入');
    retry.type = 'button';
    retry.addEventListener('click', () => loadStyles());
    box.append(retry);
  }

  /* ------------------------------------------------------------ Card grid */
  function renderGrid() {
    const grid = $('#styleGrid');
    const box = $('#stateBox');
    grid.replaceChildren();
    let styles = state.favoritesOnly ? state.styles.filter((style) => state.favorites.has(str(style.id))) : state.styles;
    if (state.view === 'likes') styles = styles.filter((style) => state.likes.has(str(style.id)));
    if (state.shotOnly) {
      styles = styles.filter((style) => Boolean(safeScreenshotUrl(style)));
    }

    if (!styles.length) {
      grid.hidden = true;
      box.hidden = false;
      box.replaceChildren();
      box.append(
        el('span', 'state-mark', '∅'),
        el('h3', '', '没有匹配的风格'),
        el('p', '', '试试更换关键词，或减少一两个筛选条件——风格画廊里还有更多原创微缩样板等着你。')
      );
      if (hasActiveFilters()) {
        const clear = el('button', 'btn btn-primary btn-pill', '清除全部筛选');
        clear.type = 'button';
        clear.addEventListener('click', clearAllFilters);
        box.append(clear);
      }
      $('#resultsCount').textContent = '共 0 套风格';
      return;
    }

    box.hidden = true;
    grid.hidden = false;
    $('#resultsCount').textContent = `共 ${styles.length} 套风格${hasActiveFilters() ? ' · 已筛选' : ''}`;

    const frag = document.createDocumentFragment();
    styles.forEach((style, index) => frag.append(buildCard(style, index)));
    grid.append(frag);
  }

  function safeScreenshotUrl(style) {
    const raw = style && typeof style.screenshot === 'string' ? style.screenshot.trim() : '';
    if (!raw || !/^\/screenshots\/[a-zA-Z0-9._-]+\.(png|jpg|jpeg|webp)$/.test(raw) || raw.includes('..')) {
      return '';
    }
    return raw;
  }

  function safeDemoUrl(style) {
    const raw = style && typeof style.custom_demo === 'string' ? style.custom_demo.trim() : '';
    if (!raw || !/^\/demos\/[a-zA-Z0-9_-]+\.html$/.test(raw) || raw.includes('..')) {
      return '';
    }
    return raw;
  }

  function buildCard(style, index) {
    const card = el('article', 'style-card');
    card.style.setProperty('--i', String(Math.min(index, 8)));

    const preview = el('div', 'card-preview');
    const shotUrl = safeScreenshotUrl(style);
    if (shotUrl) {
      const img = document.createElement('img');
      img.className = 'shot-photo';
      img.src = shotUrl;
      img.alt = `${str(style.name) || '风格'} 真实官网预览截图`;
      img.loading = 'lazy';
      img.addEventListener('error', () => {
        img.replaceWith(renderPreview(style));
      }, { once: true });
      preview.append(img);
    } else {
      preview.append(renderPreview(style));
    }

    const hit = el('button', 'card-hit');
    hit.type = 'button';
    hit.setAttribute('aria-label', `查看 ${str(style.name) || '该风格'} 详情`);
    hit.addEventListener('click', () => openDetail(style));
    preview.append(hit);

    const overlay = el('div', 'card-overlay');
    const favorite = makeFavoriteButton(style, 'card-favorite');
    const title = el('h3', 'overlay-title', str(style.name) || '未命名风格');
    const actions = el('div', 'overlay-actions');
    const promptBtn = el('button', 'overlay-btn overlay-btn-primary', '生成提示词');
    promptBtn.type = 'button';
    promptBtn.setAttribute('aria-label', `为 ${str(style.name) || '该风格'} 生成提示词`);
    promptBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      openDetail(style, { focusGenerator: true });
    });
    const compareBtn = el('button', 'overlay-btn overlay-btn-ghost', state.compare.some((item) => str(item.id) === str(style.id)) ? '已对比 ✓' : '对比');
    compareBtn.type = 'button';
    compareBtn.setAttribute('aria-pressed', String(state.compare.some((item) => str(item.id) === str(style.id))));
    compareBtn.addEventListener('click', (e) => { e.stopPropagation(); toggleCompare(style); });
    actions.append(promptBtn, compareBtn);

    const href = firstRefUrl(style);
    if (href) {
      const link = el('a', 'overlay-btn overlay-btn-ghost', '原站 ↗');
      link.href = href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.setAttribute('aria-label', `打开 ${str(style.name) || '该风格'} 的参考网站（在新窗口打开）`);
      link.addEventListener('click', (e) => e.stopPropagation());
      actions.append(link);
    }
    overlay.append(favorite, title, actions);
    preview.append(overlay);

    const info = el('div', 'card-info');
    const left = el('span', 'card-info-left');
    const dots = el('span', 'pal-dots');
    dots.setAttribute('role', 'img');
    const palette = style.palette || {};
    const names = [];
    ['bg', 'surface', 'accent'].forEach((key) => {
      const hex = safeHex(palette[key], PALETTE_FALLBACK[key]);
      const dot = el('span', 'pal-dot');
      dot.style.background = hex;
      names.push(`${PALETTE_LABELS[key]} ${hex}`);
      dots.append(dot);
    });
    dots.setAttribute('aria-label', `配色：${names.join('，')}`);
    left.append(dots, el('span', 'card-name', str(style.name) || '未命名风格'));
    if (shotUrl) left.append(el('span', 'shot-badge', '实拍'));
    const right = el('span', 'card-stats');
    const like = el('button', 'like-button', `♥ ${Number(style.likes) || 0}`);
    like.type = 'button'; like.classList.toggle('is-active', state.likes.has(str(style.id)));
    like.setAttribute('aria-pressed', String(state.likes.has(str(style.id))));
    like.setAttribute('aria-label', `${state.likes.has(str(style.id)) ? '取消点赞' : '点赞'} ${str(style.name)}`);
    like.addEventListener('click', (event) => { event.stopPropagation(); toggleLike(style, like); });
    right.append(like, el('span', 'view-count', `◉ ${Number(style.views) || 0}`));
    info.append(left, right);

    card.append(preview, info);
    card.addEventListener('click', (e) => {
      if (e.target.closest('button, a')) return;
      openDetail(style);
    });
    return card;
  }

  /* ---------------------------------------------------------- Detail modal */
  function openDetail(style, opts = {}) {
    if (!style) return;
    state.detail = style;
    recordView(style);
    const dlg = $('#detailDialog');

    $('#detailCat').textContent = str(style.category);
    const arch = archOf(style.layout_archetype);
    $('#detailArch').textContent = `${arch[0]} · ${arch[1]}`;
    $('#detailFw').textContent = formatFrameworks(style.frameworks);
    $('#detailTitle').textContent = str(style.name) || '未命名风格';
    const studioBtn = $('#openStudioBtn');
    if (studioBtn) studioBtn.href = `/studio?style=${encodeURIComponent(str(style.id))}`;
    syncFavoriteButton($('#detailFavorite'), style);

    const shotBlock = $('#detailShotBlock');
    const shotImg = $('#detailShotImg');
    const visitBtn = $('#detailVisitBtn');
    const shotUrl = safeScreenshotUrl(style);
    const refUrl = firstRefUrl(style);
    if (shotBlock && shotImg && shotUrl) {
      shotImg.src = shotUrl;
      shotImg.alt = `${str(style.name) || '风格'} 真实官网截图`;
      if (visitBtn) {
        if (refUrl) {
          visitBtn.href = refUrl;
          visitBtn.hidden = false;
        } else {
          visitBtn.removeAttribute('href');
          visitBtn.hidden = true;
        }
      }
      shotBlock.hidden = false;
    } else if (shotBlock) {
      shotBlock.hidden = true;
      if (shotImg) shotImg.removeAttribute('src');
    }

    $('#detailSummary').textContent = str(style.summary);
    renderPalette(style);
    renderTypography(style);
    renderRules(style);
    $('#detailSpec').textContent = str(style.design_spec_prompt);
    renderReferences(style);
    resetGenerator();
    syncStarterPreview();

    showDialog(dlg);
    const body = $('.detail-body', dlg);
    if (body) body.scrollTop = 0;

    if (opts && opts.focusGenerator) {
      window.requestAnimationFrame(() => {
        const goal = $('#genGoal');
        if (!goal) return;
        const right = goal.closest('.detail-right');
        if (right && right.scrollIntoView) {
          right.scrollIntoView({ block: 'start', behavior: prefersReduced() ? 'auto' : 'smooth' });
        }
        goal.focus({ preventScroll: true });
      });
    }
  }

  function renderPalette(style) {
    const wrap = $('#detailPalette');
    wrap.replaceChildren();
    const palette = style.palette || {};
    PALETTE_KEYS.forEach((key) => {
      const hex = safeHex(palette[key], PALETTE_FALLBACK[key]);
      const btn = el('button', 'swatch');
      btn.type = 'button';
      btn.title = `复制 ${hex}`;
      btn.setAttribute('aria-label', `复制${PALETTE_LABELS[key]}色值 ${hex}`);
      const chip = el('span', 'swatch-chip');
      chip.style.background = hex;
      const info = el('span', 'swatch-info');
      info.append(
        el('span', 'swatch-key', `${key.toUpperCase()} · ${PALETTE_LABELS[key]}`),
        el('span', 'swatch-hex', hex)
      );
      btn.append(chip, info);
      btn.addEventListener('click', async () => {
        const ok = await copyText(hex);
        if (!ok) { toast('复制失败，请手动选择色值'); return; }
        const hexEl = $('.swatch-hex', btn);
        btn.classList.add('is-copied');
        if (hexEl) hexEl.textContent = '已复制 ✓';
        toast(`已复制 ${key.toUpperCase()} ${hex}`);
        window.setTimeout(() => {
          btn.classList.remove('is-copied');
          if (hexEl) hexEl.textContent = hex;
        }, 1400);
      });
      wrap.append(btn);
    });
  }

  function renderTypography(style) {
    const list = $('#detailTypo');
    list.replaceChildren();
    const typo = style.typography || {};
    [['标题字体', typo.heading], ['正文字体', typo.body], ['层级比例', typo.scale]].forEach(([label, value]) => {
      const row = el('div', 'typo-row');
      row.append(el('dt', '', label), el('dd', '', str(value) || '—'));
      list.append(row);
    });
  }

  function renderRules(style) {
    const list = $('#detailRules');
    list.replaceChildren();
    const rules = safeArray(style.anti_ai_rules).filter((r) => str(r).trim());
    if (!rules.length) rules.push('保持克制，避免套用通用模板化视觉。');
    rules.forEach((rule) => list.append(el('li', '', str(rule))));
  }

  function renderReferences(style) {
    const list = $('#detailRefs');
    list.replaceChildren();
    const refs = safeArray(style.references).filter((r) => r && typeof r === 'object');
    if (!refs.length) {
      list.append(el('li', 'ref-item', '本风格暂无外部参考链接。'));
      return;
    }
    refs.forEach((ref) => {
      const item = el('li', 'ref-item');
      const info = el('div', 'ref-info');
      info.append(
        el('p', 'ref-title', str(ref.title) || '外部参考'),
        el('p', 'ref-note', str(ref.note))
      );
      const href = safeExternalUrl(ref.url);
      if (href) {
        const link = el('a', 'link-btn', '访问外部参考网站 ↗');
        link.href = href;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.setAttribute('aria-label', `访问外部参考网站：${str(ref.title) || href}（在新窗口打开）`);
        item.append(info, link);
      } else {
        item.append(info, el('span', 'ref-disabled', '链接不可用'));
      }
      list.append(item);
    });
  }

  /* ---------------------------------------------------------- Prompt engine */
  function resetGenerator() {
    const form = $('#genForm');
    if (form) form.reset();
    clearFieldError($('#genGoal'), $('#genGoalError'));
    $('#genNotesCount').textContent = '0 / 50000';
    $('#genEmpty').hidden = false;
    $('#genResult').hidden = true;
    $('#genError').hidden = true;
    $('#fallbackNote').hidden = true;
    $('#promptOut').textContent = '';
    $('#genGoal').removeAttribute('aria-invalid');
    state.lastPrompt = '';
    resetCopyButton();
    syncStarterPreview();
    setLoading($('#genSubmit'), $('#genSubmitText'), false, '生成专属提示词');
  }

  function clearFieldError(input, errorEl) {
    if (input) input.removeAttribute('aria-invalid');
    if (errorEl) { errorEl.hidden = true; errorEl.textContent = ''; }
  }

  function showFieldError(input, errorEl, message) {
    if (input) input.setAttribute('aria-invalid', 'true');
    if (errorEl) { errorEl.textContent = message; errorEl.hidden = false; }
  }

  function setLoading(btn, textEl, loading, label) {
    if (!btn) return;
    btn.disabled = loading;
    btn.classList.toggle('is-loading', loading);
    if (textEl) textEl.textContent = label;
  }

  function resetCopyButton() {
    if (state.copyTimer) { clearTimeout(state.copyTimer); state.copyTimer = null; }
    const btn = $('#copyPromptBtn');
    if (!btn) return;
    btn.classList.remove('is-copied');
    btn.textContent = '一键复制提示词';
    btn.disabled = false;
  }

  function explainFallback(reason) {
    const raw = str(reason).trim();
    if (FALLBACK_MESSAGES[raw]) return FALLBACK_MESSAGES[raw];
    return raw ? `AI 改写未生效（${raw}），已降级为零 Token 模板引擎。` : 'AI 改写未生效，已降级为零 Token 模板引擎。';
  }

  async function onGenerate(e) {
    e.preventDefault();
    const style = state.detail;
    if (!style) return;
    const form = $('#genForm');
    const goalInput = $('#genGoal');
    const goalError = $('#genGoalError');
    const goal = goalInput.value.trim();
    if (!goal) {
      showFieldError(goalInput, goalError, '请先填写你要做的网站或软件，例如「独立游戏介绍官网」。');
      goalInput.focus();
      return;
    }
    clearFieldError(goalInput, goalError);

    const modeInput = $('input[name="mode"]:checked', form);
    const fwInput = $('input[name="framework"]:checked', form);
    const useAi = $('#genUseAi').checked === true;
    const payload = {
      style_id: str(style.id),
      project_goal: goal,
      mode: modeInput ? modeInput.value : 'new',
      framework: fwInput ? fwInput.value : 'html',
      existing_notes: $('#genNotes').value,
      use_ai: useAi,
    };

    const submitBtn = $('#genSubmit');
    const submitText = $('#genSubmitText');
    const errorBox = $('#genError');
    errorBox.hidden = true;
    errorBox.textContent = '';
    $('#genResult').hidden = true;
    $('#genEmpty').hidden = false;
    setLoading(submitBtn, submitText, true, useAi ? 'AI 改写中…' : '正在生成…');

    try {
      const data = await api('/api/generate-prompt', { method: 'POST', body: JSON.stringify(payload) });
      if (state.detail !== style) return;
      showPromptResult(data);
    } catch (err) {
      if (state.detail !== style && state.detail !== null) return;
      let message = err && err.message ? err.message : '生成失败，请稍后重试。';
      if (message.includes('banned term')) message = `输入内容触发原创合规红线（${message}），请修改项目目标或补充文案后重试。`;
      errorBox.textContent = `生成失败：${message}`;
      errorBox.hidden = false;
      $('#genEmpty').hidden = false;
    } finally {
      setLoading(submitBtn, submitText, false, '生成专属提示词');
    }
  }

  function showPromptResult(data) {
    const result = data && typeof data === 'object' ? data : {};
    const prompt = typeof result.prompt === 'string' ? result.prompt : '';
    state.lastPrompt = prompt;

    const engine = result.engine === 'deepseek' ? 'deepseek' : 'template';
    const engineBadge = $('#engineBadge');
    engineBadge.textContent = engine === 'deepseek' ? 'DeepSeek AI 改写' : '零 Token 模板引擎';
    engineBadge.classList.toggle('is-ai', engine === 'deepseek');

    $('#complianceBadge').hidden = result.compliance_checked !== true;
    const tokens = Number(result.est_tokens);
    $('#tokenNote').textContent = engine === 'deepseek'
      ? `预计约 ${Number.isFinite(tokens) ? tokens : 0} tokens`
      : '预计 0 tokens · 即点即出';

    const fallback = $('#fallbackNote');
    if (result.fallback_reason) {
      fallback.textContent = `ⓘ 已自动降级：${explainFallback(result.fallback_reason)}`;
      fallback.hidden = false;
    } else {
      fallback.hidden = true;
      fallback.textContent = '';
    }

    $('#promptOut').textContent = prompt;
    resetCopyButton();
    $('#copyPromptBtn').disabled = !prompt;
    $('#genEmpty').hidden = true;
    $('#genError').hidden = true;
    $('#genResult').hidden = false;

    const resultEl = $('#genResult');
    if (resultEl.scrollIntoView) {
      resultEl.scrollIntoView({ block: 'nearest', behavior: prefersReduced() ? 'auto' : 'smooth' });
    }
  }

  async function onCopyPrompt() {
    if (!state.lastPrompt) return;
    const ok = await copyText(state.lastPrompt);
    if (!ok) {
      toast('自动复制失败，请手动选择提示词文本复制');
      return;
    }
    const btn = $('#copyPromptBtn');
    btn.textContent = '已复制 ✓ 可粘贴到 AI 工具';
    btn.classList.add('is-copied');
    toast('提示词已复制到剪贴板');
    if (state.copyTimer) clearTimeout(state.copyTimer);
    state.copyTimer = window.setTimeout(() => {
      btn.textContent = '一键复制提示词';
      btn.classList.remove('is-copied');
      state.copyTimer = null;
    }, 2200);
  }

  /* ---------------------------------------------------------- Ingest modal */
  function openIngest(url) {
    const dlg = $('#ingestDialog');
    const form = $('#ingestForm');
    if (form) form.reset();
    if (typeof url === 'string') $('#ingestUrl').value = url;
    clearFieldError($('#ingestUrl'), $('#ingestUrlError'));
    const errorBox = $('#ingestError');
    if (errorBox) { errorBox.hidden = true; errorBox.textContent = ''; }
    setLoading($('#ingestSubmit'), $('#ingestSubmitText'), false, '收录并分析网站');
    showDialog(dlg);
    window.setTimeout(() => {
      const input = $('#ingestUrl');
      if (input) input.focus();
    }, 40);
  }

  async function onIngestSubmit(e) {
    e.preventDefault();
    if (state.ingestBusy) return;
    const input = $('#ingestUrl');
    const errEl = $('#ingestUrlError');
    const url = normalizeSiteUrl(input.value);
    if (!url) {
      showFieldError(input, errEl, '请输入有效的公开网站网址，例如 https://example.com');
      input.focus();
      return;
    }
    clearFieldError(input, errEl);

    const errorBox = $('#ingestError');
    errorBox.hidden = true;
    errorBox.textContent = '';
    const useAi = $('#ingestUseAi').checked === true;
    const submitBtn = $('#ingestSubmit');
    const submitText = $('#ingestSubmitText');
    state.ingestBusy = true;
    setLoading(submitBtn, submitText, true, useAi ? 'AI 深度分类中…' : '正在分析网站…');

    try {
      const result = await api('/api/ingest', {
        method: 'POST',
        body: JSON.stringify({ url, use_ai: useAi }),
      });
      const payload = (result && typeof result === 'object') ? result : {};
      let nested = payload;
      ['style', 'data', 'result', 'item', 'ingested'].some((key) => {
        if (payload[key] && typeof payload[key] === 'object' && !Array.isArray(payload[key])) {
          nested = payload[key];
          return true;
        }
        return false;
      });
      const name = str(nested.name || payload.name).trim();
      const category = str(nested.category || payload.category).trim();
      const vibes = safeArray(nested.vibes || payload.vibes || payload.tags)
        .map((v) => str(v).trim()).filter(Boolean);
      const duplicate = payload.duplicate === true || payload.created === false;

      closeDialog($('#ingestDialog'));

      const bits = [];
      if (name) bits.push(`「${name}」`);
      if (category) bits.push(`类别：${category}`);
      if (vibes.length) bits.push(`标签：${vibes.slice(0, 4).map((v) => `#${v}`).join(' ')}`);
      let message;
      if (duplicate) message = `该网站已在风格库中${category ? ` · 类别：${category}` : ''}`;
      else message = bits.length ? `已收录 ${bits.join(' · ')}` : '网站已收录，风格库已刷新';
      toast(message);

      refreshLibrary();
    } catch (err) {
      errorBox.textContent = `收录失败：${err && err.message ? err.message : '请稍后重试。'}`;
      errorBox.hidden = false;
    } finally {
      state.ingestBusy = false;
      setLoading(submitBtn, submitText, false, '收录并分析网站');
    }
  }

  /* -------------------------------------------------------------- Feedback */
  function openFeedback() {
    const dlg = $('#feedbackDialog');
    const form = $('#fbForm');
    form.reset();
    form.hidden = false;
    $('#fbSuccess').hidden = true;
    $('#fbError').hidden = true;
    clearFieldError($('#fbMessage'), $('#fbMessageError'));
    setLoading($('#fbSubmit'), $('#fbSubmitText'), false, '提交反馈');
    showDialog(dlg);
  }

  async function onFeedbackSubmit(e) {
    e.preventDefault();
    const form = $('#fbForm');
    const msgInput = $('#fbMessage');
    const msgError = $('#fbMessageError');
    const message = msgInput.value.trim();
    if (!message) {
      showFieldError(msgInput, msgError, '请填写反馈内容，以便我们核实与处理。');
      msgInput.focus();
      return;
    }
    clearFieldError(msgInput, msgError);

    const typeInput = $('input[name="fbtype"]:checked', form);
    const payload = {
      type: typeInput && typeInput.value === 'suggestion' ? 'suggestion' : 'takedown',
      style_id: $('#fbStyle').value || '',
      contact: $('#fbContact').value.trim(),
      message,
    };
    const errorBox = $('#fbError');
    errorBox.hidden = true;
    errorBox.textContent = '';
    setLoading($('#fbSubmit'), $('#fbSubmitText'), true, '正在提交…');

    try {
      const result = await api('/api/feedback', { method: 'POST', body: JSON.stringify(payload) });
      if (!result || result.received !== true) {
        throw new Error('服务端未确认接收反馈，请稍后重试。');
      }
      form.hidden = true;
      $('#fbSuccess').hidden = false;
      toast('反馈已提交，感谢你的来信');
    } catch (err) {
      errorBox.textContent = `提交失败：${err && err.message ? err.message : '请稍后重试。'}`;
      errorBox.hidden = false;
    } finally {
      setLoading($('#fbSubmit'), $('#fbSubmitText'), false, '提交反馈');
    }
  }

  /* ------------------------------------------------------------- Compliance */
  async function loadCompliance() {
    const disclaimer = $('#siteDisclaimer');
    try {
      const data = await api('/api/compliance');
      const text = data && typeof data.site_disclaimer === 'string' ? data.site_disclaimer.trim() : '';
      disclaimer.textContent = text || '合规声明暂不可用，请稍后刷新页面重试。';
      if (data && typeof data.policy_name === 'string' && data.policy_name.trim()) {
        const label = $('#policyName');
        label.textContent = data.policy_name.trim();
        label.title = data.policy_name.trim();
      }
      if (data && typeof data.mandatory_prompt_footer === 'string') {
        state.complianceFooter = data.mandatory_prompt_footer.trim();
      }
    } catch (err) {
      disclaimer.textContent = '合规声明暂时无法加载，请确认服务正常运行后刷新页面。';
    }
  }

  /* ---------------------------------------------------------- V4 tools */
  function syncFavoriteButton(button, style) {
    const active = state.favorites.has(str(style.id));
    button.textContent = active ? '♥' : '♡';
    button.classList.toggle('is-active', active);
    button.setAttribute('aria-pressed', String(active));
    button.setAttribute('aria-label', `${active ? '取消收藏' : '收藏'} ${str(style.name)}`);
  }

  function makeFavoriteButton(style, className) {
    const button = el('button', `favorite-btn ${className}`);
    button.type = 'button';
    syncFavoriteButton(button, style);
    button.addEventListener('click', (event) => { event.stopPropagation(); toggleFavorite(style); });
    return button;
  }

  function toggleFavorite(style) {
    if (!style) return;
    const id = str(style.id);
    if (state.favorites.has(id)) state.favorites.delete(id); else state.favorites.add(id);
    try { localStorage.setItem(FAV_KEY, JSON.stringify([...state.favorites])); } catch (err) { toast('收藏无法保存到本地'); }
    syncFilterUI();
    if (state.detail && str(state.detail.id) === id) syncFavoriteButton($('#detailFavorite'), style);
    renderGrid();
  }

  function toggleCompare(style) {
    const index = state.compare.findIndex((item) => str(item.id) === str(style.id));
    if (index >= 0) state.compare.splice(index, 1);
    else if (state.compare.length < 2) state.compare.push(style);
    else { toast('最多选择两套风格进行对比'); return; }
    syncCompare(); renderGrid();
  }

  function syncCompare() {
    $('#compareBar').hidden = !state.compare.length;
    $('#compareNames').textContent = state.compare.map((item) => str(item.name)).join('  /  ');
    $('#startCompare').textContent = `开始对比 (${state.compare.length}/2)`;
  }

  function openCompare() {
    const columns = $('#compareColumns');
    columns.replaceChildren();
    state.compare.forEach((style) => {
      const col = el('section', 'compare-column');
      col.append(el('h3', '', str(style.name) || '未命名风格'));
      const visual = el('div', 'compare-visual');
      const url = safeScreenshotUrl(style);
      if (url) {
        const img = el('img', 'shot-photo'); img.src = url; img.alt = `${str(style.name)} 官网截图`;
        img.addEventListener('error', () => img.replaceWith(renderPreview(style)), { once: true }); visual.append(img);
      } else visual.append(renderPreview(style));
      col.append(visual, el('h4', '', '六色色卡'));
      const colors = el('div', 'compare-colors');
      PALETTE_KEYS.forEach((key) => { const hex = safeHex((style.palette || {})[key], PALETTE_FALLBACK[key]); const item = el('span', 'compare-color'); const chip = el('i'); chip.style.background = hex; item.append(chip, el('span', '', hex)); colors.append(item); });
      col.append(colors, el('h4', '', '排版要点'));
      const typo = style.typography || {};
      col.append(el('p', 'compare-copy', `标题：${str(typo.heading) || '—'} · 正文：${str(typo.body) || '—'} · 层级：${str(typo.scale) || '—'}`), el('h4', '', '反 AI 味禁令'));
      const rules = el('ul', 'rule-list');
      const entries = safeArray(style.anti_ai_rules).filter((rule) => str(rule).trim());
      (entries.length ? entries : ['保持克制，避免套用通用模板化视觉。']).forEach((rule) => rules.append(el('li', '', str(rule))));
      const button = el('button', 'btn btn-primary btn-pill', '打开生成器'); button.type = 'button';
      button.addEventListener('click', () => { closeDialog($('#compareDialog')); openDetail(style, { focusGenerator: true }); });
      col.append(rules, button); columns.append(col);
    });
    if (state.compare.length === 1) columns.append(el('div', 'compare-placeholder', '再选择一套风格，即可并排比较'));
    showDialog($('#compareDialog'));
  }

  function buildCssVariables(style) {
    const p = (style && style.palette) || {};
    const lines = [`:root {`, `  /* ${str(style.name) || str(style.id)} */`];
    PALETTE_KEYS.forEach((key) => {
      lines.push(`  --color-${key}: ${safeHex(p[key], PALETTE_FALLBACK[key])};`);
    });
    lines.push(`}`);
    return lines.join('\n');
  }

  function buildTailwindConfig(style) {
    const p = (style && style.palette) || {};
    const typo = (style && style.typography) || {};
    return [
      `// ${str(style.name) || str(style.id)} — tailwind.config.js theme.extend`,
      `theme: {`,
      `  extend: {`,
      `    colors: {`,
      `      bg: '${safeHex(p.bg, PALETTE_FALLBACK.bg)}',`,
      `      surface: '${safeHex(p.surface, PALETTE_FALLBACK.surface)}',`,
      `      text: '${safeHex(p.text, PALETTE_FALLBACK.text)}',`,
      `      muted: '${safeHex(p.muted, PALETTE_FALLBACK.muted)}',`,
      `      accent: '${safeHex(p.accent, PALETTE_FALLBACK.accent)}',`,
      `      border: '${safeHex(p.border, PALETTE_FALLBACK.border)}',`,
      `    },`,
      `    fontFamily: {`,
      `      display: ['system-ui', 'PingFang SC', 'Microsoft YaHei', 'sans-serif'], // ${str(typo.heading) || '标题字体'}`,
      `      body: ['system-ui', 'PingFang SC', 'Microsoft YaHei', 'sans-serif'], // ${str(typo.body) || '正文字体'}`,
      `    },`,
      `  },`,
      `}`,
    ].join('\n');
  }

  function buildDesignMarkdown(style, goal) {
    const p = (style && style.palette) || {};
    const typo = (style && style.typography) || {};
    const rules = safeArray(style && style.anti_ai_rules).filter((r) => str(r).trim());
    const table = PALETTE_KEYS.map((key) => {
      const hex = safeHex(p[key], PALETTE_FALLBACK[key]);
      return `| \`--color-${key}\` | ${PALETTE_LABELS[key]} | \`${hex}\` |`;
    }).join('\n');
    const footer = state.complianceFooter || '仅借鉴通用设计语言与排版层级，所有文案、图标与图形必须围绕用户自身业务原创生成。';
    return [
      `# DESIGN.md — ${str(style.name) || str(style.id)}`,
      ``,
      `> 项目目标：${str(goal).trim() || str(style.summary) || '按当前风格构建原创界面'}`,
      ``,
      `## 1. 色彩令牌（Design Tokens）`,
      ``,
      `| CSS 变量 | 语义角色 | 色值 |`,
      `| :--- | :--- | :--- |`,
      table,
      ``,
      `\`\`\`css`,
      buildCssVariables(style),
      `\`\`\``,
      ``,
      `## 2. 排版层级（Typography）`,
      ``,
      `- **标题字体**：${str(typo.heading) || '—'}`,
      `- **正文字体**：${str(typo.body) || '—'}`,
      `- **层级比例**：${str(typo.scale) || '—'}`,
      ``,
      `## 3. 版式与动效规范（Layout & Motion）`,
      ``,
      str(style.design_spec_prompt) || str(style.summary) || '—',
      ``,
      `## 4. 反 AI 味禁令（Anti-Slop Rules）`,
      ``,
      ...(rules.length ? rules.map((r) => `- ${str(r)}`) : ['- 保持克制，避免套用通用模板化视觉。']),
      ``,
      `## 5. 原创合规红线`,
      ``,
      footer,
      ``,
    ].join('\n');
  }

  function downloadTextFile(filename, content, mimeType) {
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.append(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    toast(`已下载 ${filename}`);
  }

  function starterUrl(download) {
    const params = new URLSearchParams({ goal: $('#genGoal').value.trim() });
    if (download) params.set('download', '1');
    return `/api/styles/${encodeURIComponent(str(state.detail.id))}/starter-html?${params}`;
  }

  function syncStarterPreview() {
    const link = $('#previewStarter');
    if (!link) return;
    if (state.detail) {
      link.href = starterUrl(false);
    } else {
      link.removeAttribute('href');
    }
  }

  async function copyStarter() {
    if (!state.detail) return;
    const button = $('#copyStarter'); button.disabled = true;
    try {
      const response = await fetch(starterUrl(false));
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      if (!await copyText(await response.text())) throw new Error('剪贴板不可用');
      toast('HTML 骨架已复制');
    } catch (err) { toast(`复制 HTML 骨架失败：${err.message}`); }
    finally { button.disabled = false; }
  }

  async function openBacklog() {
    state.backlogFilter = 'pending';
    $('#backlogCounts').textContent = '';
    $('#backlogTabs').replaceChildren();
    $('#backlogList').textContent = '正在加载储备库…';
    showDialog($('#backlogDialog'));
    try {
      const data = await api('/api/backlog');
      state.backlog = safeArray(Array.isArray(data) ? data : data.items).filter((item) => item && typeof item === 'object');
      renderBacklog();
    } catch (err) { $('#backlogList').textContent = `储备库加载失败：${err.message}`; }
  }

  function renderBacklog() {
    const items = state.backlog;
    const published = items.filter((item) => item.status === 'published').length;
    $('#backlogCounts').textContent = `总计 ${items.length}  /  已发布 ${published}  /  待发布 ${items.length - published}`;
    const tabs = $('#backlogTabs'); tabs.replaceChildren();
    [['pending', '待发布'], ['published', '已发布'], ['all', '全部']].forEach(([value, label]) => {
      const button = el('button', 'backlog-tab', label); button.type = 'button';
      button.classList.toggle('is-active', state.backlogFilter === value);
      button.setAttribute('aria-pressed', String(state.backlogFilter === value));
      button.addEventListener('click', () => { state.backlogFilter = value; renderBacklog(); }); tabs.append(button);
    });
    const list = $('#backlogList'); list.replaceChildren();
    const visible = items.filter((item) => state.backlogFilter === 'all' || (state.backlogFilter === 'published' ? item.status === 'published' : item.status !== 'published'));
    if (!visible.length) list.append(el('p', 'backlog-empty', '此分类暂无网站。'));
    visible.forEach((item) => {
      const row = el('div', 'backlog-row'); const info = el('div', 'backlog-info');
      const href = safeExternalUrl(item.url);
      if (href) { const link = el('a', 'backlog-name', str(item.name) || href); link.href = href; link.target = '_blank'; link.rel = 'noopener noreferrer'; info.append(link); }
      else info.append(el('span', 'backlog-name', str(item.name) || '未命名网站'));
      info.append(el('span', 'backlog-group', str(item.group) || '未分组'));
      const publishedItem = item.status === 'published';
      row.append(info, el('span', `backlog-status${publishedItem ? ' is-published' : ''}`, publishedItem ? '已发布' : '待发布'));
      if (!publishedItem && href) { const button = el('button', 'btn btn-outline btn-sm', '去收录'); button.type = 'button'; button.addEventListener('click', () => { closeDialog($('#backlogDialog')); openIngest(href); }); row.append(button); }
      list.append(row);
    });
  }


  function syncProfile() {
    const user = state.user && typeof state.user.username === 'string' && state.user.username.trim() ? state.user : null;
    $('#loginButton').hidden = Boolean(user);
    $('#registerButton').hidden = Boolean(user);
    $('#profileWrap').hidden = !user;
    const pricingLink = $('#pricingNavLink');
    if (pricingLink) {
      pricingLink.textContent = user
        ? (user.is_admin ? 'ADMIN · ∞' : `额度 ${user.credits} 点`)
        : '充值 / 额度';
    }
    if (!user) return;
    const display = str(user.display_name || user.name || user.username);
    $('#profileName').textContent = display;
    $('#profileRole').textContent = user.is_admin
      ? '管理员 · 无限额度 ∞'
      : (user.pro_active ? `Pro 会员 · 剩余 ${user.credits} 点` : `剩余 ${user.credits} 点`);
    $('#profileToggle').textContent = Array.from(display)[0].toUpperCase();
    const creditsLink = $('#profileCreditsLink');
    if (creditsLink) {
      creditsLink.textContent = user.is_admin ? '管理员控制台 / 发码' : `充值 / 兑换（${user.credits} 点）`;
    }
    $('#profileFavorites').textContent = `我的收藏 (${state.favorites.size})`;
    $('#profileLikes').textContent = `我的点赞 (${state.likes.size})`;
  }
  async function loadServerUser() {
    try {
      const data = await api('/api/auth/me');
      state.user = data && data.user ? data.user : null;
      syncProfile();
    } catch (_) { /* Keep current UI state if offline. */ }
  }
  function setView(view) {
    state.view = view; state.favoritesOnly = view === 'favorites'; state.shotOnly = view === 'shots';
    $('#viewLabel').textContent = ({popular:'热门精选', latest:'最新收录', favorites:'我的关注 · 收藏', shots:'官网实拍'})[view];
    closeMenus(); applyFilters();
  }
  function closeMenus() {
    [['exploreMenu','exploreToggle'],['viewMenu','viewToggle'],['profileMenu','profileToggle']].forEach(([menu, button]) => { $(`#${menu}`).hidden = true; $(`#${button}`).setAttribute('aria-expanded', 'false'); });
  }
  function bindCommunity() {
    [['exploreToggle','exploreMenu'],['viewToggle','viewMenu'],['profileToggle','profileMenu']].forEach(([button, menu]) => {
      $(`#${button}`).addEventListener('click', (e) => { e.stopPropagation(); const opening = $(`#${menu}`).hidden; closeMenus(); $(`#${menu}`).hidden = !opening; $(`#${button}`).setAttribute('aria-expanded', String(opening)); });
    });
    document.addEventListener('click', (e) => { if (!e.target.closest('.menu-wrap')) closeMenus(); });
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape') closeMenus(); });
    $$('#viewMenu [data-view]').forEach((button) => button.addEventListener('click', () => setView(button.dataset.view)));
    $$('#exploreMenu [data-explore]').forEach((button) => button.addEventListener('click', () => {
      const action = button.dataset.explore; closeMenus();
      if (action === 'studio') { window.location.assign('/studio'); return; }
      if (action === 'all') { clearAllFilters(); setView('popular'); }
      if (action === 'shots') setView('shots');
      if (action === 'color') { state.drawerOpen = true; syncFilterUI(); $('#filterColor').scrollIntoView({block:'nearest'}); }
      if (action === 'backlog') openBacklog(); if (action === 'ingest') openIngest();
    }));
    let authTab = 'login';
    const switchAuthTab = (tab) => {
      authTab = tab === 'register' ? 'register' : 'login';
      $$('[data-auth-tab]').forEach((b) => b.classList.toggle('active', b.dataset.authTab === authTab));
      $('#authNameWrap').hidden = authTab !== 'register';
      $('#authRoleWrap').hidden = authTab !== 'register';
      $('#authSubmitBtn').textContent = authTab === 'register' ? '注册并领取 3 点' : '立即登录';
      $('#authLead').textContent = authTab === 'register'
        ? '注册新账号即送 3 点 AI 工作台额度。'
        : '登录以同步你的 AI 工作台点数与会员身份。';
    };
    const openAuth = (tab) => { switchAuthTab(tab); showDialog($('#authDialog')); setTimeout(() => $('#authUsername').focus(), 40); };
    $$('[data-auth-tab]').forEach((b) => b.addEventListener('click', () => switchAuthTab(b.dataset.authTab)));
    $('#loginButton').addEventListener('click', () => openAuth('login'));
    $('#registerButton').addEventListener('click', () => openAuth('register'));
    $('#authForm').addEventListener('submit', async (e) => {
      e.preventDefault();
      const username = $('#authUsername').value.trim();
      const password = $('#authPassword').value;
      const display_name = $('#authName').value.trim();
      const job_role = $('#authRole').value;
      if (!username || !password) { $('#authUsername').focus(); return; }
      const submitBtn = $('#authSubmitBtn');
      submitBtn.disabled = true;
      try {
        const endpoint = authTab === 'register' ? '/api/auth/register' : '/api/auth/login';
        const res = await api(endpoint, {
          method: 'POST',
          body: JSON.stringify({ username, password, display_name, job_role }),
        });
        state.user = res.user || null;
        $('#authPassword').value = '';
        syncProfile();
        closeDialog($('#authDialog'));
        toast(state.user && state.user.is_admin ? `欢迎管理员 ${state.user.username}（无限额度 ∞）` : '登录成功');
      } catch (err) {
        toast((err && err.message) || '登录失败，请检查账号和密码');
      } finally {
        submitBtn.disabled = false;
      }
    });
    $('#profileFavorites').addEventListener('click', () => setView('favorites'));
    $('#profileLikes').addEventListener('click', () => { closeMenus(); state.favoritesOnly = false; state.shotOnly = false; state.view = 'likes'; $('#viewLabel').textContent = '我的点赞'; renderGrid(); });
    $('#profileBacklog').addEventListener('click', () => { closeMenus(); openBacklog(); });
    $('#logoutButton').addEventListener('click', async () => {
      try { await api('/api/auth/logout', { method: 'POST' }); } catch (_) {}
      state.user = null;
      try { localStorage.removeItem(USER_KEY); } catch (_) {}
      closeMenus();
      syncProfile();
      toast('已退出登录');
    });
    loadServerUser();
  }
  async function toggleLike(style, button) {
    const id = str(style.id), liked = state.likes.has(id), delta = liked ? -1 : 1;
    button.disabled = true;
    try {
      const result = await api(`/api/styles/${encodeURIComponent(id)}/like`, {method:'POST', body:JSON.stringify({delta})});
      if (liked) state.likes.delete(id); else state.likes.add(id);
      style.likes = Number.isFinite(Number(result && result.likes)) ? Number(result.likes) : Math.max(0, (Number(style.likes) || 0) + delta);
      try { localStorage.setItem(LIKES_KEY, JSON.stringify([...state.likes])); } catch (_) { toast('点赞无法保存到本地'); }
      syncProfile(); renderGrid();
    } catch (_) { toast('点赞失败，请稍后重试'); button.disabled = false; }
  }
  async function recordView(style) {
    try { const result = await api(`/api/styles/${encodeURIComponent(str(style.id))}/view`, {method:'POST'}); style.views = Number.isFinite(Number(result && result.views)) ? Number(result.views) : (Number(style.views) || 0) + 1; renderGrid(); } catch (_) { /* Views are intentionally silent. */ }
  }

  /* ----------------------------------------------------------------- Events */
  function bindEvents() {
    const searchInput = $('#searchInput');
    let composing = false;
    let debounceTimer = null;

    const runSearchNow = () => {
      clearTimeout(debounceTimer);
      const value = searchInput.value.trim();
      if (value === state.q) return;
      state.q = value;
      applyFilters();
    };

    const scheduleSearch = (delay = 250) => {
      clearTimeout(debounceTimer);
      debounceTimer = window.setTimeout(runSearchNow, delay);
    };

    searchInput.addEventListener('compositionstart', () => { composing = true; });
    searchInput.addEventListener('compositionend', () => {
      composing = false;
      $('#clearSearch').hidden = !searchInput.value;
      scheduleSearch();
    });
    searchInput.addEventListener('input', (e) => {
      $('#clearSearch').hidden = !searchInput.value;
      if (composing || e.isComposing) return;
      scheduleSearch();
    });
    searchInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !composing && !e.isComposing) {
        e.preventDefault();
        runSearchNow();
      } else if (e.key === 'Escape' && searchInput.value) {
        e.preventDefault();
        searchInput.value = '';
        $('#clearSearch').hidden = true;
        state.q = '';
        clearTimeout(debounceTimer);
        applyFilters();
      }
    });
    $('#clearSearch').addEventListener('click', () => {
      searchInput.value = '';
      $('#clearSearch').hidden = true;
      state.q = '';
      clearTimeout(debounceTimer);
      applyFilters();
      searchInput.focus();
    });
    $('#clearFilters').addEventListener('click', clearAllFilters);
    $('#resetFilters').addEventListener('click', resetDrawerFilters);

    $('#filterToggle').addEventListener('click', () => {
      state.drawerOpen = !state.drawerOpen;
      syncFilterUI();
    });

    $('#openIngest').addEventListener('click', () => openIngest());
    $('#openBacklog').addEventListener('click', openBacklog);
    /* legacy filters are replaced by the view menu. */
    const shotBtn = $('#shotFilter');
    if (shotBtn) {
      shotBtn.addEventListener('click', () => { state.shotOnly = !state.shotOnly; syncFilterUI(); renderGrid(); });
    }
    bindCommunity();
    document.addEventListener('keydown', (e) => {
      if (e.key !== '/' || e.ctrlKey || e.metaKey || e.altKey) return;
      const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable)) return;
      if ($('dialog[open]')) return;
      e.preventDefault();
      $('#searchInput').focus();
    });
    $('#detailFavorite').addEventListener('click', () => toggleFavorite(state.detail));
    $('#clearCompare').addEventListener('click', () => { state.compare = []; syncCompare(); renderGrid(); });
    $('#startCompare').addEventListener('click', openCompare);
    $('#downloadStarter').addEventListener('click', () => { if (state.detail) window.location.assign(starterUrl(true)); });
    $('#copyStarter').addEventListener('click', copyStarter);
    $('#copyCssVars').addEventListener('click', async () => {
      if (!state.detail) return;
      const ok = await copyText(buildCssVariables(state.detail));
      toast(ok ? 'CSS 变量已复制' : '复制失败，请手动复制');
    });
    $('#copyTailwindCfg').addEventListener('click', async () => {
      if (!state.detail) return;
      const ok = await copyText(buildTailwindConfig(state.detail));
      toast(ok ? 'Tailwind 配置已复制' : '复制失败，请手动复制');
    });
    $('#copyDesignMd').addEventListener('click', async () => {
      if (!state.detail) return;
      const md = buildDesignMarkdown(state.detail, $('#genGoal').value.trim());
      const ok = await copyText(md);
      toast(ok ? 'DESIGN.md 已复制到剪贴板' : '复制失败，请手动复制');
    });
    $('#downloadDesignMd').addEventListener('click', () => {
      if (!state.detail) return;
      const md = buildDesignMarkdown(state.detail, $('#genGoal').value.trim());
      const safeId = str(state.detail.id).replace(/[^a-zA-Z0-9_-]/g, '') || 'style';
      downloadTextFile(`design-${safeId}.md`, md, 'text/markdown;charset=utf-8');
    });
    $('#openFeedbackFooter').addEventListener('click', openFeedback);

    // Dialogs: backdrop click + explicit close buttons
    $$('dialog').forEach((dlg) => {
      dlg.addEventListener('click', (e) => {
        if (e.target === dlg) { dlg.close(); return; }
        const closer = e.target.closest('[data-close-dialog]');
        if (closer && dlg.contains(closer)) dlg.close();
      });
    });

    // Ingest form
    $('#ingestForm').addEventListener('submit', onIngestSubmit);
    $('#ingestUrl').addEventListener('input', () => clearFieldError($('#ingestUrl'), $('#ingestUrlError')));

    // Generator form
    $('#genForm').addEventListener('submit', onGenerate);
    $('#genGoal').addEventListener('input', () => {
      clearFieldError($('#genGoal'), $('#genGoalError'));
      syncStarterPreview();
    });
    $('#genNotes').addEventListener('input', (e) => {
      const len = e.target.value.length;
      $('#genNotesCount').textContent = `${len} / 50000`;
    });
    const scrubSemantic = (raw) => String(raw || '')
      .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '')
      .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
      .replace(/<svg\b[^>]*>[\s\S]*?<\/svg>/gi, '<!-- svg -->')
      .replace(/data:image\/[^"'\s)]+/gi, 'data:image/omitted')
      .replace(/<!--(?!\s*svg\s*-->)[\s\S]*?-->/g, '')
      .replace(/\s+style="[^"]*"/gi, '')
      .replace(/\s+style='[^']*'/gi, '')
      .replace(/[ \t]{2,}/g, ' ')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
    $('#genNotes').addEventListener('paste', (e) => {
      const pasted = e.clipboardData ? e.clipboardData.getData('text') : '';
      if (pasted && pasted.length > 12000 && /<(style|script|svg|html|body|div)\b/i.test(pasted)) {
        e.preventDefault();
        const cleaned = scrubSemantic(pasted);
        const saved = Math.max(0, Math.round((1 - cleaned.length / pasted.length) * 100));
        $('#genNotes').value = cleaned;
        $('#genNotesCount').textContent = `${cleaned.length} / 50000`;
        const reskinRadio = $('input[name="mode"][value="reskin"]', $('#genForm'));
        if (reskinRadio) reskinRadio.checked = true;
        toast(`检测到大型 HTML 粘贴，已自动语义洗稿：${pasted.length} → ${cleaned.length} 字符（节省 ${saved}%）`);
      }
    });
    const loadGenHtmlFile = (file) => {
      if (!file) return;
      if (file.size > 2 * 1024 * 1024) {
        toast('文件超过 2 MB，请先清理图片 base64 后重试');
        return;
      }
      const reader = new FileReader();
      reader.onload = () => {
        let text = typeof reader.result === 'string' ? reader.result : '';
        if (text.length > 50000) {
          text = text.replace(/data:image\/[^"'\s)]+/gi, 'data:image/omitted').replace(/<!--[\s\S]*?-->/g, '');
          if (text.length > 50000) text = text.slice(0, 50000);
        }
        $('#genNotes').value = text;
        $('#genNotesCount').textContent = `${text.length} / 50000`;
        if (/\.(html?|jsx|tsx)$/i.test(file.name)) {
          const reskinRadio = $('input[name="mode"][value="reskin"]', $('#genForm'));
          if (reskinRadio) reskinRadio.checked = true;
        }
        toast(`已载入 ${file.name}（${text.length} 字符）`);
      };
      reader.onerror = () => toast('文件读取失败，请重试');
      reader.readAsText(file, 'utf-8');
    };
    const uploadGenBtn = $('#uploadGenHtml');
    const genFileInput = $('#genHtmlFile');
    if (uploadGenBtn && genFileInput) {
      uploadGenBtn.addEventListener('click', () => genFileInput.click());
      genFileInput.addEventListener('change', (e) => {
        const file = e.target.files && e.target.files[0];
        loadGenHtmlFile(file);
        e.target.value = '';
      });
    }
    const scrubGenBtn = $('#scrubGenHtml');
    if (scrubGenBtn) {
      scrubGenBtn.addEventListener('click', () => {
        const raw = $('#genNotes').value;
        if (!raw.trim()) { toast('请先粘贴或上传 HTML 内容'); return; }
        const before = raw.length;
        const cleaned = raw
          .replace(/<style\b[^>]*>[\s\S]*?<\/style>/gi, '')
          .replace(/<script\b[^>]*>[\s\S]*?<\/script>/gi, '')
          .replace(/<svg\b[^>]*>[\s\S]*?<\/svg>/gi, '<!-- svg -->')
          .replace(/data:image\/[^"'\s)]+/gi, 'data:image/omitted')
          .replace(/<!--(?!\s*svg\s*-->)[\s\S]*?-->/g, '')
          .replace(/\s+style="[^"]*"/gi, '')
          .replace(/\s+style='[^']*'/gi, '')
          .replace(/[ \t]{2,}/g, ' ')
          .replace(/\n{3,}/g, '\n\n')
          .trim();
        const after = cleaned.length;
        const saved = before > 0 ? Math.max(0, Math.round((1 - after / before) * 100)) : 0;
        $('#genNotes').value = cleaned;
        $('#genNotesCount').textContent = `${after} / 50000`;
        toast(`已洗稿：${before} → ${after} 字符（精简 ${saved}%）`);
      });
    }
    $('#genNotes').addEventListener('dragover', (e) => {
      e.preventDefault();
      $('#genNotes').classList.add('is-dragover');
    });
    $('#genNotes').addEventListener('dragleave', () => $('#genNotes').classList.remove('is-dragover'));
    $('#genNotes').addEventListener('drop', (e) => {
      e.preventDefault();
      $('#genNotes').classList.remove('is-dragover');
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (file) loadGenHtmlFile(file);
    });
    $('#copyPromptBtn').addEventListener('click', onCopyPrompt);

    // Feedback form
    $('#fbForm').addEventListener('submit', onFeedbackSubmit);
    $('#fbMessage').addEventListener('input', () => clearFieldError($('#fbMessage'), $('#fbMessageError')));
  }

  function init() {
    bindEvents();
    renderTabs();
    syncFilterUI();
    loadCompliance();
    loadStyles();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
