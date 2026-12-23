import argparse
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import tempfile
import threading
from collections import Counter
from contextlib import contextmanager
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from compliance.validator import load_guardrails, validate_style
from prompt_engine import _api_key, _rewrite

ROOT = Path(__file__).resolve().parent
_LIMIT = 512 * 1024
_LOCK = threading.Lock()


def _url(url):
    if not isinstance(url, str) or not url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ValueError('invalid URL')
    try:
        p = urlsplit(url)
        port = p.port
        if p.scheme.lower() not in ('http', 'https') or not p.hostname or p.username is not None or p.password is not None:
            raise ValueError('invalid URL')
        host = p.hostname.encode('idna').decode('ascii').lower().rstrip('.')
        if not host or host == 'localhost' or host.endswith('.localhost') or '%' in host:
            raise ValueError('unsafe host')
        if ':' in host:
            host = '[' + host + ']'
        netloc = host + ((':' + str(port)) if port and port != (443 if p.scheme.lower() == 'https' else 80) else '')
        return urlunsplit((p.scheme.lower(), netloc, p.path or '/', p.query, ''))
    except (ValueError, UnicodeError) as exc:
        raise ValueError('invalid or unsafe URL') from exc


def _addresses(host, port):
    try:
        addresses = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError('unable to resolve host') from exc
    if not addresses:
        raise ValueError('unable to resolve host')
    for family, socktype, proto, _, address in addresses:
        ip = ipaddress.ip_address(address[0])
        if (not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_private or
                ip.is_loopback or ip.is_link_local or ip.is_unspecified):
            raise ValueError('unsafe address')
    return addresses


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host, port, address, timeout, secure):
        super().__init__(host, port, timeout=timeout)
        self.address = address
        self.secure = secure

    def connect(self):
        family, socktype, proto, _, address = self.address
        sock = socket.socket(family, socktype, proto)
        try:
            sock.settimeout(self.timeout)
            sock.connect(address)
            if self.secure:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
            self.sock = sock
        except BaseException:
            sock.close()
            raise


class _Signals(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title_parts = []
        self.in_title = False
        self.description = ''
        self.og_description = ''
        self.theme = ''

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'title':
            self.in_title = True
        if tag == 'meta':
            name = (attrs.get('name') or attrs.get('property') or '').lower()
            content = attrs.get('content') or ''
            if name == 'description': self.description = content
            if name == 'og:description': self.og_description = content
            if name == 'theme-color': self.theme = content

    def handle_endtag(self, tag):
        if tag == 'title': self.in_title = False

    def handle_data(self, data):
        if self.in_title: self.title_parts.append(data)


def _extract(html):
    parser = _Signals()
    parser.feed(html)
    colors = Counter(c.lower() for c in re.findall(r'(?<![\w#])#[0-9a-fA-F]{6}(?![0-9a-fA-F\w])', html))
    theme = parser.theme.strip()
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', theme): theme = ''
    dominant = theme.lower() if theme else (colors.most_common(1)[0][0] if colors else '')
    dark = bool(dominant and sum(int(dominant[i:i+2], 16) * w for i, w in ((1, .2126), (3, .7152), (5, .0722))) < 100)
    return {'title': ''.join(parser.title_parts).strip(), 'description': (parser.description or parser.og_description).strip(),
            'theme_color': theme.lower(), 'hex_colors': [c for c, _ in colors.most_common()], 'is_dark_hint': dark}


def fetch_site_signals(url: str, timeout: int = 10) -> dict:
    p = urlsplit(_url(url))
    addresses = _addresses(p.hostname, p.port or (443 if p.scheme == 'https' else 80))
    conn = _PinnedHTTP(p.hostname, p.port or (443 if p.scheme == 'https' else 80), addresses[0], timeout, p.scheme == 'https')
    try:
        conn.request('GET', urlunsplit(('', '', p.path, p.query, '')), headers={'User-Agent': 'UI-Prompt-Hub/1.0', 'Accept': 'text/html'})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError('site returned HTTP ' + str(response.status))
        content_type = response.getheader('Content-Type', '')
        if content_type and 'html' not in content_type.lower():
            raise ValueError('response is not HTML')
        raw = response.read(_LIMIT + 1)
        if len(raw) > _LIMIT: raise ValueError('HTML exceeds size limit')
        match = re.search(r'charset\s*=\s*["\']?([\w.-]+)', content_type, re.I)
        if not match:
            match = re.search(rb'charset\s*=\s*["\']?([\w.-]+)', raw[:4096], re.I)
        charset = match.group(1) if match else 'utf-8'
        if isinstance(charset, bytes): charset = charset.decode('ascii')
        try: html = raw.decode(charset, errors='replace')
        except LookupError: html = raw.decode('utf-8', errors='replace')
        return _extract(html)
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError('site fetch failed') from exc
    finally:
        conn.close()


def classify_site(url: str, signals: dict, use_ai: bool = False) -> dict:
    normalized = _url(url)
    text = (str(signals.get('title', '')) + ' ' + str(signals.get('description', ''))).lower()
    categories = [('游戏与娱乐', ('game', 'gaming', '游戏', '娱乐')), ('数据与金融', ('finance', 'fintech', 'data', '金融', '数据')), ('电商与品牌', ('shop', 'store', 'commerce', '购物', '品牌')), ('创意与艺术', ('art', 'design', 'creative', '艺术', '设计')), ('阅读与内容', ('blog', 'news', 'reading', '博客', '阅读'))]
    category = next((name for name, words in categories if any(w in text for w in words)), '工具与SaaS')
    dark = bool(signals.get('is_dark_hint'))
    palette = dict(zip(('bg', 'surface', 'text', 'muted', 'accent', 'border'),
                       ('#111820', '#202a34', '#f2f4f6', '#aab4bf', '#62b9e8', '#40505e') if dark else
                       ('#f7f7f4', '#ffffff', '#202832', '#606c78', '#246b9b', '#d5dde2')))
    colors = signals.get('hex_colors', [])
    if isinstance(colors, list):
        valid = [x.lower() for x in colors if isinstance(x, str) and re.fullmatch(r'#[0-9a-fA-F]{6}', x)]
        if valid: palette['accent'] = valid[0]
    spec = '采用清晰网格与充足留白，建立标题、说明和操作的层级。使用克制的边框与色彩区分内容区域；交互提供悬停、焦点和禁用状态。适配窄屏，保持文字对比与键盘可访问性。'
    if use_ai:
        try:
            key = _api_key()
            if key:
                candidate = _rewrite('根据以下网页视觉信号，用中文编写简洁、原创、去品牌化的 UI 设计规范，不引用网页文案：' + json.dumps({'category': category, 'dark': dark, 'palette': palette}, ensure_ascii=False), key)
                if candidate: spec = candidate[:1500]
        except Exception:
            pass
    style = {'id': 'site-' + hashlib.sha256(normalized.encode()).hexdigest()[:20], 'name': '深色网格界面' if dark else '清透网格界面',
             'category': category, 'vibes': ['深色', '简洁'] if dark else ['明亮', '简洁'], 'color_group': 'obsidian' if dark else 'ink-neutral',
             'frameworks': ['html', 'tailwind', 'react'], 'summary': '以清晰层级和克制色彩组织内容的通用界面。', 'layout_archetype': 'swiss',
             'palette': palette, 'typography': {'heading': '现代无衬线粗体', 'body': '易读的中文无衬线字体', 'scale': '1.25 层级比例'},
             'anti_ai_rules': ['避免过度装饰与重复卡片', '避免低对比度文字'], 'design_spec_prompt': spec,
             'preview_mockup': {'brand': '拾光工作室', 'headline': '让每个想法有序生长', 'subtitle': '从灵感到行动，记录日常进展', 'cta': '开始探索', 'nav': ['概览', '记录', '设置'], 'metrics': [{'label': '本周进展', 'value': '12'}], 'cards': [{'tag': '记录', 'title': '新的起点', 'desc': '整理今天的灵感与计划'}]},
             'references': [{'title': '网站视觉参考', 'url': url, 'note': '仅参考通用视觉语言'}]}
    policy = load_guardrails()
    def clean(value):
        if isinstance(value, str):
            for term in policy['banned_brand_terms']:
                if term: value = re.sub(re.escape(term), '', value, flags=re.I)
            return value
        if isinstance(value, list): return [clean(v) for v in value]
        if isinstance(value, dict): return {k: clean(v) for k, v in value.items()}
        return value
    style = clean(style)
    if style['references'][0]['url'] != url:
        raise ValueError('URL contains prohibited terms')
    errors = validate_style(style, policy)
    if errors: raise ValueError('; '.join(errors))
    return style


@contextmanager
def _database_lock(path):
    # Lock the parent directory on POSIX and a named mutex on Windows, avoiding persistent sidecar files.
    with _LOCK:
        if os.name == 'nt':
            import ctypes
            from ctypes import wintypes
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
            kernel.CreateMutexW.restype = wintypes.HANDLE
            kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
            kernel.ReleaseMutex.argtypes = [wintypes.HANDLE]
            kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            handle = kernel.CreateMutexW(None, False, 'Local\\UIHub-' + hashlib.sha256(str(path.resolve()).lower().encode()).hexdigest())
            if not handle: raise OSError('cannot create database mutex')
            result = kernel.WaitForSingleObject(handle, 30000)
            if result not in (0, 0x80):
                kernel.CloseHandle(handle)
                raise OSError('cannot acquire database mutex')
            try: yield
            finally:
                kernel.ReleaseMutex(handle)
                kernel.CloseHandle(handle)
        else:
            import fcntl
            fd = os.open(path.parent, os.O_RDONLY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)


def ingest_url(url: str, data_file: Path | str | None = None, use_ai: bool = False, fetcher=None) -> tuple[dict, bool]:
    normalized = _url(url)
    if not isinstance(use_ai, bool): raise ValueError('use_ai must be a boolean')
    path = Path(data_file) if data_file is not None else ROOT / 'data' / 'styles.json'
    signals = (fetcher or fetch_site_signals)(url)
    style = classify_site(url, signals, use_ai)
    with _database_lock(path):
        with path.open(encoding='utf-8') as stream: data = json.load(stream)
        if not isinstance(data, dict) or not isinstance(data.get('styles'), list): raise ValueError('invalid style database')
        for existing in data['styles']:
            if not isinstance(existing, dict): continue
            if existing.get('id') == style['id']: return existing, True
            for ref in existing.get('references', []):
                if isinstance(ref, dict):
                    try:
                        if _url(ref.get('url')) == normalized: return existing, True
                    except ValueError: pass
        data['styles'].append(style)
        name = None
        try:
            with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as stream:
                name = stream.name
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write('\n')
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
        finally:
            if name and os.path.exists(name): os.unlink(name)
    return style, False


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('urls', nargs='+')
    parser.add_argument('--use-ai', action='store_true')
    parser.add_argument('--data')
    args = parser.parse_args()
    results = []
    for url in args.urls:
        try:
            style, existed = ingest_url(url, args.data, args.use_ai)
            results.append({'url': url, 'style': style, 'already_existed': existed})
        except (ValueError, OSError) as exc:
            results.append({'url': url, 'error': str(exc)})
    print(json.dumps(results, ensure_ascii=False))
