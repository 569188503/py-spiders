#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
夜社短剧 (fzidea.net 入口) TVBox py源 v20261224
来源: 用户给的插件JS 夜社短剧.js (source yeshe), 照其协议移植:
入口 https://xn--vq8bgnp7at46e-oe6u789repo0r2o.fzidea.net 每次302跳
随机镜像域名 (bazhakecoffee/zengsuji365等), 跟跳转即可, 镜像偶有
握手超时故同请求重试换镜像。分类 最新更新(=2)/AI短剧13/擦边短剧36/
国产视频11/日本AV12/欧美无码14/韩国BJ35/全部2, 列表 /filter/{tid}.html
翻页 /filter/{tid}/page/{p}.html, 搜索 /vod/search/wd/{kw}.html
翻页 /vod/search/page/{p}/wd/{kw}.html, 详情 /detail/{id}.html,
播放页 /play/{id}/{sid}/{nid}.html 内 player_aaaa JSON (encrypt
0明文/1 unescape/2 base64+unescape, points/trysee付费时url为空如实
不拼假地址)。2026-12-24 VM实测: 真页为 atob("H4sIA...") gzip包裹
(插件只解 var a="base64" 已过时, 本源两种+明文都解), 列表30条/页,
详情+播放页集数 (共N集), m3u8直链探活见交付汇报。
约束: init零网络/不调init不崩, home静态分类+list, 集名一律第N集,
播放直连header dict, 线路名夜社专线, 13秒总时限, 空/失败诊断卡,
封面直链不内嵌, 未成年词过滤。移动关VPN直连待手机验。
域名轮换: ext传 {"host":"https://新入口"}。
"""
import sys, os, re, json, ssl, gzip, time, html, base64
from urllib.parse import quote, unquote
import urllib.request, urllib.error
sys.path.append('..')
try:
    _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base: pass

UA = 'Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36'
BASE = 'https://xn--vq8bgnp7at46e-oe6u789repo0r2o.fzidea.net'
CATS = [('latest', '最新更新'), ('13', 'AI短剧'), ('36', '擦边短剧'),
        ('11', '国产视频'), ('12', '日本AV'), ('14', '欧美无码'),
        ('35', '韩国BJ'), ('2', '全部')]
BAN = ['萝莉', '未成年', '学生', '校园', '校服', 'jk', '少女', 'loli', 'underage', '幼女']
SIZE = 30


def _opener():
    # 只取 http/https 代理键: 沙箱环境多余键 (all/node_use_env) 会让
    # urllib 代理握手超时; 手机无代理环境则直连。
    proxies = {}
    for k in ('https', 'http'):
        v = os.environ.get(k + '_proxy') or os.environ.get(k.upper() + '_PROXY')
        if v:
            proxies[k] = v
    return urllib.request.build_opener(
        urllib.request.ProxyHandler(proxies),
        urllib.request.HTTPSHandler(context=_SSL))


class Spider(_Base):
    def __init__(self):
        self._base = BASE; self._err = ''
    def getName(self): return '夜社短剧'
    def init(self, extend=''):
        self._base = getattr(self, '_base', BASE) or BASE; self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._base = str(e['host']).rstrip('/')
        except Exception: pass
        return {}
    def destroy(self): return {}
    def _ensure(self):
        if not getattr(self, '_base', ''):
            self._base = BASE
    # ---- net ----
    def _unwrap(self, s):
        # atob("H4sIA...") gzip 包裹 (2026-12-24 实测真页)
        m = re.search(r'atob\("([A-Za-z0-9+/=]{200,})"\)', s)
        if m:
            try:
                dec = gzip.decompress(base64.b64decode(m.group(1))).decode('utf-8', 'ignore')
                if len(dec) > 200 and '<' in dec:
                    return dec
            except Exception:
                pass
        # 插件旧格式 var a = "base64..."
        m = re.search(r'var\s+a\s*=\s*"([A-Za-z0-9+/=]{200,})"', s)
        if m:
            try:
                dec = base64.b64decode(m.group(1)).decode('utf-8', 'ignore')
                dec = dec.replace('\\/', '/').replace('\\"', '"').replace('\\\\', '\\')
                dec = re.sub(r'\\u([0-9a-fA-F]{4})',
                             lambda x: chr(int(x.group(1), 16)), dec)
                if len(dec) > 200 and '<' in dec:
                    return dec.strip('"')
            except Exception:
                pass
        return s
    def _fetch(self, path, deadline):
        """入口每次302随机镜像, 失败重试换镜像; 共用deadline总时限。"""
        self._ensure()
        last = None
        for _ in range(3):
            left = deadline - time.time()
            if left <= 0.8:
                break
            try:
                req = urllib.request.Request(
                    self._base + path,
                    headers={'User-Agent': UA, 'Referer': self._base + '/',
                             'Accept': 'text/html,application/xhtml+xml',
                             'Accept-Language': 'zh-CN,zh;q=0.9',
                             'Accept-Encoding': 'gzip'})
                with _opener().open(req, timeout=min(6, left)) as r:
                    raw = r.read()
                    if r.headers.get('Content-Encoding') == 'gzip' or raw[:2] == b'\x1f\x8b':
                        try: raw = gzip.decompress(raw)
                        except Exception: pass
                    txt = raw.decode('utf-8', 'ignore')
                if len(txt) > 200:
                    page = self._unwrap(txt)
                    if len(page) > 200 and '<' in page:
                        return page
                last = '页面过短(%d字)' % len(txt)
            except Exception as e:
                last = '%s: %s' % (type(e).__name__, str(e)[:80])
        raise RuntimeError('夜社线路暂不可用: %s' % last)
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _strip(self, s):
        return html.unescape(re.sub(r'<[^>]*>', '', str(s or ''))).strip()
    def _diag(self, msg):
        return [{'vod_id': 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                 'vod_remarks': '诊断', 'vod_content': msg}]
    def _cards(self, page):
        items, seen = [], set()
        for m in re.finditer(
                r'<a\s+([^>]*?href="/play/(\d+)/\d+/\d+\.html"[^>]*)>(.*?)</a>',
                page, re.S):
            attrs, vid, body = m.group(1), m.group(2), m.group(3)
            if 'module-poster-item' not in attrs and 'module-item-cover' not in body:
                continue
            if vid in seen:
                continue
            tm = re.search(r'title="([^"]*)"', attrs)
            title = html.unescape(tm.group(1)).strip() if tm else ''
            if not title:
                tt = re.search(r'class="module-poster-item-title"[^>]*>(.*?)<', body, re.S)
                title = self._strip(tt.group(1)) if tt else ''
            if not title or self._banned(title):
                continue
            cover = ''
            for cm in re.finditer(r'(?:data-original|data-src|src)="(https?://[^"]+)"', body):
                if 'load.gif' not in cm.group(1) and 'loading' not in cm.group(1):
                    cover = html.unescape(cm.group(1)); break
            typ = self._strip((re.search(r'<div class="type"[^>]*>(.*?)</div>', body, re.S) or [None, ''])[1])
            tim = self._strip((re.search(r'<div class="time"[^>]*>(.*?)</div>', body, re.S) or [None, ''])[1])
            if self._banned(typ):
                continue
            seen.add(vid)
            items.append({'vod_id': vid, 'vod_name': title[:200],
                          'vod_pic': cover,
                          'vod_remarks': ' · '.join(x for x in (typ, tim) if x),
                          'vod_content': ''})
        return items
    def _max_page(self, page, pattern):
        nums = [int(x) for x in re.findall(pattern, page)]
        return max(nums) if nums else 0
    def _list(self, path, pg, page_pattern):
        deadline = time.time() + 13
        try:
            page = self._fetch(path, deadline)
        except Exception as e:
            self._err = str(e)
            return self._diag(str(e)), 1
        items = self._cards(page)
        if not items:
            return self._diag('夜社本页无内容(分类可能为空或结构已变)'), 1
        pages = self._max_page(page, page_pattern)
        if not pages:
            pages = 999 if len(items) >= SIZE else pg
        return items, max(pages, pg)
    def _cat_path(self, tid, pg):
        tid = '2' if tid in ('latest', '', None) else str(tid)
        if pg <= 1:
            return '/filter/%s.html' % tid, r'/filter/%s/page/(\d+)\.html' % tid
        return ('/filter/%s/page/%d.html' % (tid, pg),
                r'/filter/%s/page/(\d+)\.html' % tid)
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        path, pat = self._cat_path('latest', 1)
        lst, _ = self._list(path, 1, pat)
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        path, pat = self._cat_path('latest', 1)
        lst, _ = self._list(path, 1, pat)
        return {'list': lst}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        path, pat = self._cat_path(tid or 'latest', pg)
        lst, pages = self._list(path, pg, pat)
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = str(key or '').strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': SIZE, 'total': 0}
        enc = quote(key)
        path = ('/vod/search/wd/%s.html' % enc if pg <= 1
                else '/vod/search/page/%d/wd/%s.html' % (pg, enc))
        lst, pages = self._list(path, pg, r'/vod/search/page/(\d+)/wd/')
        if lst and lst[0]['vod_id'] == 'diag' and '无内容' in lst[0]['vod_name']:
            lst, pages = [], 1
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def detailContent(self, ids):
        vid = re.sub(r'\D', '', str(ids[0] if ids else ''))
        if not vid:
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠ 缺少影片编号',
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': '缺少影片编号',
                    'vod_play_from': '夜社专线', 'vod_play_url': '暂无播放地址$diag'}]}
        deadline = time.time() + 13
        try:
            page = self._fetch('/detail/%s.html' % vid, deadline)
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '夜社专线', 'vod_play_url': '暂无播放地址$diag'}]}
        hm = re.search(r'class="dinfo">\s*<h1>(.*?)</h1>', page, re.S) \
            or re.search(r'<title>[^《]*《([^》]+)》', page, re.S)
        title = self._strip(hm.group(1)).replace('《', '').replace('》', '') if hm else vid
        cover = ''
        cm = re.search(r'class="module-image-info">.{0,400}?<img[^>]+(?:data-original|src)="(https?://[^"]+)"', page, re.S) \
            or re.search(r'<img[^>]+(?:data-original|src)="(https?://[^"]*/cover[^"]*)"', page)
        if cm and 'load.gif' not in cm.group(1):
            cover = html.unescape(cm.group(1))
        cat = self._strip((re.search(r'分类：</span>\s*<a[^>]*>(.*?)</a>', page, re.S) or [None, ''])[1])
        desc = self._strip((re.search(r'class="blurb"[^>]*>(.*?)</div>', page, re.S) or [None, ''])[1])
        # 集数在播放页 (详情只有第1集链接)
        eps, note = [], ''
        try:
            play = self._fetch('/play/%s/1/1.html' % vid, deadline)
            pairs = sorted({(int(a), int(b)) for a, b in
                            re.findall(r'href="/play/%s/(\d+)/(\d+)\.html"' % vid, play)})
            if pairs:
                sid = min(a for a, _ in pairs)
                eps = [(sid, b) for a, b in pairs if a == sid]
                total = re.search(r'共\s*(\d+)\s*集', play)
                if total and int(total.group(1)) > len(eps) and int(total.group(1)) <= 500:
                    eps = [(sid, i) for i in range(1, int(total.group(1)) + 1)]
        except Exception as e:
            note = '集数页加载失败(%s),先出第1集' % str(e)[:60]
        if not eps:
            eps = [(1, 1)]
        chapters = ['第%d集$%s-%d-%d' % (nid, vid, sid, nid) for sid, nid in eps]
        return {'list': [{'vod_id': vid, 'vod_name': title[:200],
                'vod_pic': cover,
                'vod_remarks': ('全%d集' % len(chapters)) + ((' · ' + cat) if cat else ''),
                'vod_content': (desc + (' ' + note if note else '')).strip(),
                'vod_play_from': '夜社专线',
                'vod_play_url': '#'.join(chapters)}]}
    def playerContent(self, flag, id, vipFlags):
        self._ensure()
        m = re.match(r'^(\d+)-(\d+)-(\d+)$', str(id or ''))
        if not m:
            return {'parse': 0, 'url': '', 'header': {}}
        vid, sid, nid = m.groups()
        try:
            page = self._fetch('/play/%s/%s/%s.html' % (vid, sid, nid),
                               time.time() + 13)
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}
        media = ''
        pm = re.search(r'player_aaaa\s*=\s*(\{.*?\})\s*</script>', page, re.S)
        if pm:
            try:
                data = json.loads(pm.group(1))
                raw = str(data.get('url') or '')
                enc = int(data.get('encrypt') or 0)
                if raw and enc == 2:
                    raw = unquote(base64.b64decode(raw).decode('utf-8', 'ignore'))
                elif raw and enc == 1:
                    raw = unquote(raw)
                media = raw
            except Exception:
                media = ''
        if not media:
            fm = re.search(r'https?://[^\s"\'<>\\]+\.(?:m3u8|mp4)(?:\?[^\s"\'<>\\]*)?', page)
            media = fm.group(0) if fm else ''
        media = html.unescape(media).replace('\\/', '/').replace('\\u0026', '&')
        if media.startswith('/'):
            media = self._base + media
        if not re.match(r'^https?://', media):
            return {'parse': 0, 'url': '', 'header': {}}
        return {'parse': 0, 'url': media,
                'header': {'Referer': self._base + '/', 'User-Agent': UA}}
    def localProxy(self, param):
        return [404, 'text/plain; charset=utf-8', b'not used']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
