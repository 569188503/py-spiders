# -*- coding: utf-8 -*-
"""爱抖音短剧（www.aidouyin.one）· TVBox py 插件（标准 Spider 接口）

只用 Python 标准库，不依赖 requests。

站点结构：
  成人短剧   /?page=N            列表（每页 30 条）+ 详情 /video_conter/{cid}_{id}.html?ep=N（多集）
  抖阴短视频 /feed.json?limit=20&offset=N  （JSON，条目里直接带 m3u8 直链）
  搜索       /video_search/{关键词}_1.html（短剧）/ 同地址 ?kind=feed（短视频）
  标签       /discover 页的「热门标签」

分类：
  成人短剧 / 抖阴短视频 / 标签·xxx（热门标签各一个一级分类）
"""

import re
import json
import time
import gzip
import html as _html
import urllib.parse
import urllib.request
import urllib.error

try:
    from base.spider import Spider as _TVBoxSpider
except Exception:
    try:
        from base.spider import BaseSpider as _TVBoxSpider
    except Exception:
        class _TVBoxSpider(object):
            pass


HOSTS = ['https://www.aidouyin.one', 'https://aidouyin.one']
BASE = HOSTS[0]
_DEADLINE = [0.0]  # 共享总时限: 入口 _begin 设置, 所有 _fetch 共用
NAME = '爱抖音短剧'

UA = ('Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36')

_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9',
    'Referer': BASE + '/',
}

DEFAULT_TAGS = ['出轨', '酒店', '女神', '无套', '学生妹', '萝莉', '巨乳', '黑丝', '偷情', '内射']

_CACHE = {}
_LAST = [0.0]
_GAP = 0.15          # 串行节流，别把站方打毛


# ── 基础工具 ──────────────────────────────────────────────────────────────
def _throttle():
    gap = time.time() - _LAST[0]
    if gap < _GAP:
        time.sleep(_GAP - gap)
    _LAST[0] = time.time()


def _cache_get(key, ttl):
    it = _CACHE.get(key)
    if it and it[0] > time.time():
        return it[1]
    return None


def _cache_set(key, val, ttl):
    _CACHE[key] = (time.time() + ttl, val)
    return val


def _decode(raw):
    if not raw:
        return ''
    for enc in ('utf-8', 'gbk', 'gb18030'):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode('utf-8', 'ignore')


def _begin(budget=12, soft=False):
    if soft and _DEADLINE[0] > time.time():
        return
    _DEADLINE[0] = time.time() + budget


def _remain():
    return max(0.0, _DEADLINE[0] - time.time()) if _DEADLINE[0] else 12.0


def _diag(msg, pg=1):
    return {'list': [{'vod_id': 'diagnostic', 'vod_name': '⚠ 爱抖音短剧 暂无内容/加载失败',
            'vod_pic': '', 'vod_remarks': msg}], 'page': pg, 'pagecount': 1, 'limit': 1, 'total': 1}


def _fetch_one(url, timeout):
    try:
        _throttle()
        req = urllib.request.Request(url, headers=_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if getattr(resp, 'status', 200) != 200:
                return ''
            raw = resp.read()
            enc = (resp.headers.get('Content-Encoding') or '').lower()
            if 'gzip' in enc:
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
        txt = _decode(raw)
        return txt if len(txt) >= 200 else ''
    except Exception:
        return ''


def _fetch(url, timeout=8, tries=0):
    """主域名一次 (原 tries=2×12s 串行, home 两次 fetch 最坏 ~68s);
    失败时其余候选域名竞速同一路径。全部受 12s 共享总时限封顶。"""
    global BASE
    if _remain() < 1.5:
        return ''
    txt = _fetch_one(url, min(timeout, max(0.5, _remain() - 0.3)))
    if txt:
        return txt
    path = None
    for h in HOSTS + [BASE]:
        if url.startswith(h):
            path = url[len(h):] or '/'
            break
    if path is None:
        return ''
    for h in HOSTS:
        if url.startswith(h) or _remain() < 1:
            continue
        txt = _fetch_one(h + path, min(timeout, max(0.5, _remain() - 0.3)))
        if txt and ('video-card' in txt or 'feed' in txt or '<html' in txt.lower()):
            BASE = h
            _HEADERS['Referer'] = h + '/'
            return txt
    return ''


_TAG_RE = re.compile(r'<[^>]+>')


def _txt(s):
    if not s:
        return ''
    s = _TAG_RE.sub('', s)
    s = _html.unescape(s)
    s = s.replace('\u3000', ' ').replace('\xa0', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def _fix_pic(u):
    u = (u or '').strip()
    if not u or u.startswith('data:'):
        return ''
    u = _html.unescape(u)
    if u.startswith('//'):
        return 'https:' + u
    if u.startswith('/'):
        return BASE + u
    return u


def _to_vod_id(href):
    """把卡片链接归一成 vod_id：短剧 = /video_conter/xx_yy.html ；短视频 = feed:<id>"""
    href = _html.unescape((href or '').strip())
    if not href:
        return ''
    if href.startswith('//'):
        href = 'https:' + href
    if href.startswith('http'):
        try:
            p = urllib.parse.urlparse(href)
            href = p.path + (('?' + p.query) if p.query else '')
        except Exception:
            pass
    if '/video_conter/' in href:
        return href
    if 'feed' in href and 'id=' in href:
        m = re.search(r'[?&]id=(\d+)', href)
        if m:
            return 'feed:' + m.group(1)
    return href


# ── 列表卡片解析 ──────────────────────────────────────────────────────────
_CARD_RE = re.compile(
    r'<a\b[^>]*class=["\'][^"\']*\bvideo-card\b[^"\']*["\'][^>]*>(.*?)</a>',
    re.S | re.I)
_IMG_RE = re.compile(r'<img\b[^>]*>', re.I)
_NAME_RE = re.compile(
    r'class=["\'][^"\']*card-name[^"\']*["\'][^>]*>(.*?)</span>', re.S | re.I)
_EP_RE = re.compile(
    r'class=["\'][^"\']*card-ep[^"\']*["\'][^>]*>(.*?)</span>', re.S | re.I)
_TIME_RE = re.compile(
    r'class=["\'][^"\']*card-time[^"\']*["\'][^>]*>(.*?)</span>', re.S | re.I)


def _parse_cards(page):
    out, seen = [], set()
    if not page:
        return out
    for m in _CARD_RE.finditer(page):
        whole = m.group(0)
        gt = whole.find('>')
        head = whole[:gt + 1] if gt > 0 else ''
        body = m.group(1)
        hm = re.search(r'href=["\']([^"\']+)["\']', head)
        if not hm:
            continue
        vid = _to_vod_id(hm.group(1))
        if not vid or vid in seen:
            continue

        pic, name = '', ''
        im = _IMG_RE.search(body)
        if im:
            itag = im.group(0)
            for attr in ('data-original', 'data-src', 'src'):
                am = re.search(attr + r'=["\']([^"\']+)["\']', itag, re.I)
                if am and not am.group(1).strip().startswith('data:'):
                    pic = am.group(1).strip()
                    break
            alt = re.search(r'alt=["\']([^"\']*)["\']', itag, re.I)
            if alt:
                name = _html.unescape(alt.group(1)).strip()

        nm = _NAME_RE.search(body)
        if nm:
            t = _txt(nm.group(1))
            if t:
                name = t

        remarks = ''
        em = _EP_RE.search(body)
        if em:
            remarks = _txt(em.group(1))
        if not remarks:
            tm = _TIME_RE.search(body)
            if tm:
                remarks = _txt(tm.group(1))

        seen.add(vid)
        out.append({
            'vod_id': vid,
            'vod_name': name or '未命名',
            'vod_pic': _fix_pic(pic),
            'vod_remarks': remarks,
        })
    return out


def _page_count(page, default=1):
    pc = default
    if not page:
        return pc
    for m in re.finditer(r'[?&]page=(\d+)', page):
        try:
            pc = max(pc, int(m.group(1)))
        except Exception:
            pass
    return pc


# ── 站点数据 ──────────────────────────────────────────────────────────────
def _discover_tags():
    cached = _cache_get('tags', 1800)
    if cached:
        return cached
    tags = []
    if _remain() < 4:
        return _cache_set('tags', list(DEFAULT_TAGS), 60)
    page = _fetch(BASE + '/discover')
    for m in re.finditer(
            r'<a\b[^>]*class=["\'][^"\']*\btag\b[^"\']*["\'][^>]*>(.*?)</a>',
            page or '', re.S | re.I):
        t = _txt(m.group(1))
        if t and t not in tags:
            tags.append(t)
    if not tags:
        tags = list(DEFAULT_TAGS)
    return _cache_set('tags', tags[:12], 1800)


def _feed_json(url):
    txt = _fetch(url)
    if not txt:
        return None
    try:
        return json.loads(txt)
    except Exception:
        return None


def _feed_item(vid):
    """按 id 取短视频条目（/feed.json?id= 返回的列表第一条就是它）"""
    d = _feed_json('%s/feed.json?id=%s' % (BASE, vid))
    if not d:
        return None
    items = d.get('items') or []
    for it in items:
        if str(it.get('id')) == str(vid):
            return it
    return items[0] if items else None


def _feed_page(pg):
    offset = max(0, (pg - 1) * 20)
    d = _feed_json('%s/feed.json?limit=20&offset=%d' % (BASE, offset))
    if not d:
        return _diag('短视频接口无返回：域名/网络异常，稍后重试或检查 VPN', pg) if pg <= 1 else {'list': [], 'page': pg, 'pagecount': pg, 'limit': 20, 'total': 0}
    vlist = []
    for it in (d.get('items') or []):
        name = (it.get('name') or '').strip() or ('短视频 %s' % it.get('id'))
        vlist.append({
            'vod_id': 'feed:%s' % it.get('id'),
            'vod_name': name,
            'vod_pic': _fix_pic(it.get('pic') or ''),
            'vod_remarks': (it.get('time') or '')[:10] or '短视频',
        })
    total = 0
    try:
        total = int(d.get('total') or 0)
    except Exception:
        total = 0
    pc = (total + 19) // 20 if total else pg
    return {'list': vlist, 'page': pg, 'pagecount': pc, 'limit': 20, 'total': total}


# ── 播放地址提取 ──────────────────────────────────────────────────────────
_IFRAME_RE = re.compile(r'<iframe\b[^>]*>', re.I)
_STREAM_RE = re.compile(r'https?://[^"\'\s<>\\]+\.(?:m3u8|mp4)(?:\?[^"\'\s<>\\]*)?')


def _extract_stream(page):
    if not page:
        return ''
    page = _html.unescape(page)
    # ① 播放 iframe： /templates/player/index.php?url=<编码后的m3u8>&next=...
    for im in _IFRAME_RE.finditer(page):
        tag = im.group(0)
        sm = re.search(r'src=["\']([^"\']+)["\']', tag, re.I)
        if not sm:
            continue
        src = sm.group(1)
        if 'url=' in src:
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(src).query)
                for u in q.get('url', []):
                    if '.m3u8' in u or '.mp4' in u:
                        return u
            except Exception:
                pass
        if '.m3u8' in src or '.mp4' in src:
            return src
    # ② 页面里直接露出来的 m3u8 / mp4
    m = _STREAM_RE.search(page)
    if m:
        return m.group(0)
    return ''


def _play_headers():
    return {'User-Agent': UA, 'Referer': BASE + '/'}


# ── TVBox Spider ─────────────────────────────────────────────────────────
class Spider(_TVBoxSpider):

    def getName(self):
        return NAME

    def init(self, extend=''):
        _CACHE.clear()
        global BASE
        try:
            h = ''
            if isinstance(extend, str) and extend.strip().startswith('{'):
                h = (json.loads(extend) or {}).get('host') or ''
            elif isinstance(extend, str) and extend.startswith('http'):
                h = extend
            if h:
                h = h.rstrip('/')
                if h not in HOSTS:
                    HOSTS.insert(0, h)
                BASE = h
                _HEADERS['Referer'] = h + '/'
        except Exception:
            pass
        return None

    def destroy(self):
        return None

    # ── 首页 ────────────────────────────────────────────────────────────
    def homeContent(self, filter=False):
        _begin(11)
        try:
            classes = [
                {'type_id': '57', 'type_name': '成人短剧'},
                {'type_id': '38', 'type_name': '抖阴短视频'},
            ]
            for kw in _discover_tags():
                classes.append({'type_id': 'tag:' + kw, 'type_name': '标签·' + kw})
            items = []
            try:
                items = _parse_cards(_fetch(BASE + '/'))[:12] if _remain() > 2 else []
            except Exception:
                items = []
            return {'class': classes, 'filters': {}, 'list': items}
        except Exception:
            return {'class': [{'type_id': '57', 'type_name': '成人短剧'},
                              {'type_id': '38', 'type_name': '抖阴短视频'}],
                    'filters': {}, 'list': []}

    def homeVideoContent(self):
        _begin(11)
        try:
            page = _fetch(BASE + '/')
            lst = _parse_cards(page)
            return {'list': lst} if lst else _diag('首页无返回：域名/网络异常，稍后重试或检查 VPN')
        except Exception:
            return _diag('首页加载异常，稍后重试')

    # ── 分类内容 ────────────────────────────────────────────────────────
    def categoryContent(self, tid='', pg='1', filter=False, extend=None):
        _begin(11)
        tid = str(tid or '').strip()
        try:
            pg = max(1, int(pg or 1))
        except Exception:
            pg = 1

        try:
            if tid == '38':
                return _feed_page(pg)

            if tid.startswith('tag:'):
                kw = tid[4:].strip()
                if not kw:
                    return {'list': [], 'page': pg, 'pagecount': 0, 'limit': 0, 'total': 0}
                url = '%s/video_search/%s_1.html' % (BASE, urllib.parse.quote(kw, safe=''))
                vlist = _parse_cards(_fetch(url))
                if not vlist and pg <= 1:
                    return _diag('标签「%s」无返回：域名/网络异常，稍后重试' % kw, pg)
                return {'list': vlist, 'page': pg, 'pagecount': 1,
                        'limit': len(vlist) or 30, 'total': len(vlist)}

            # 默认：成人短剧（tid=57）
            page = _fetch('%s/?page=%d' % (BASE, pg))
            vlist = _parse_cards(page)
            if not vlist and pg <= 1:
                return _diag('分类无返回：域名/网络异常，稍后重试或检查 VPN', pg)
            pc = _page_count(page, pg) if vlist else pg
            return {'list': vlist, 'page': pg, 'pagecount': pc,
                    'limit': len(vlist) or 30, 'total': 0}
        except Exception:
            return _diag('分类加载异常，稍后重试', pg) if pg <= 1 else {'list': [], 'page': pg, 'pagecount': pg, 'limit': 30, 'total': 0}

    # ── 详情 ────────────────────────────────────────────────────────────
    def detailContent(self, ids=None):
        _begin(11)
        vid = ''
        if isinstance(ids, (list, tuple)):
            vid = str(ids[0]) if ids else ''
        elif ids is not None:
            vid = str(ids)
        vid = vid.strip()
        try:
            if not vid:
                return _diag('无效ID')
            if vid.startswith('feed:'):
                return self._feed_detail(vid[5:])
            return self._drama_detail(vid)
        except Exception:
            return _diag('详情加载异常，稍后重试')

    def _feed_detail(self, fid):
        it = _feed_item(fid)
        if not it:
            return _diag('详情无返回：域名/网络异常，稍后重试')
        name = (it.get('name') or '').strip() or ('短视频 %s' % fid)
        url = (it.get('url') or '').strip()
        return {'list': [{
            'vod_id': 'feed:%s' % fid,
            'vod_name': name,
            'vod_pic': _fix_pic(it.get('pic') or ''),
            'vod_content': name,
            'vod_remarks': (it.get('time') or '')[:10] or '短视频',
            'vod_play_from': '抖阴短视频',
            'vod_play_url': '正片$' + url,
        }]}

    def _drama_detail(self, vid):
        url = vid if vid.startswith('http') else (BASE + vid)
        page = _fetch(url)
        if not page:
            return _diag('详情无返回：域名/网络异常，稍后重试')

        title = ''
        tm = re.search(r'<h1[^>]*id=["\']?titleH["\']?[^>]*>(.*?)</h1>', page, re.S | re.I)
        if not tm:
            tm = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S | re.I)
        if tm:
            title = _txt(tm.group(1))
        if not title:
            pt = re.search(r'<title>(.*?)</title>', page, re.S | re.I)
            if pt:
                title = _txt(pt.group(1)).split(' - ')[0].strip()

        pic = ''
        wm = re.search(r'<script[^>]*id=["\']kcrWatchRecord["\'][^>]*>(.*?)</script>',
                       page, re.S | re.I)
        if wm:
            try:
                rec = json.loads(wm.group(1))
                pic = rec.get('pic') or ''
            except Exception:
                pic = ''

        desc = ''
        dm = re.search(r'name=["\']description["\'][^>]*content=["\']([^"\']*)["\']', page, re.S | re.I)
        if dm:
            desc = _html.unescape(dm.group(1)).strip()
        if not desc:
            im = re.search(r'<div[^>]*class=["\'][^"\']*intro-block[^"\']*["\'][^>]*>.*?<p[^>]*>(.*?)</p>',
                           page, re.S | re.I)
            if im:
                desc = _txt(im.group(1))

        eps = []
        for am in re.finditer(
                r'<a\b[^>]*class=["\'][^"\']*\bep\b[^"\']*["\'][^>]*>(.*?)</a>',
                page, re.S | re.I):
            whole = am.group(0)
            gt = whole.find('>')
            head = whole[:gt + 1] if gt > 0 else ''
            hm = re.search(r'href=["\']([^"\']+)["\']', head)
            if not hm:
                continue
            h = _html.unescape(hm.group(1))
            full = h if h.startswith('http') else (BASE + h)
            nm = _txt(am.group(1)) or ('第%d集' % (len(eps) + 1))
            eps.append((nm, full))

        if not eps:
            eps = [('正片', url)]

        play_url = '#'.join('%s$%s' % (n, u) for n, u in eps)

        return {'list': [{
            'vod_id': vid,
            'vod_name': title or '未命名',
            'vod_pic': _fix_pic(pic),
            'vod_content': desc or title,
            'vod_remarks': '共%d集' % len(eps),
            'vod_play_from': NAME,
            'vod_play_url': play_url,
        }]}

    # ── 搜索 ────────────────────────────────────────────────────────────
    def searchContent(self, key='', quick=False, pg='1'):
        _begin(11)
        kw = str(key or '').strip()
        if not kw:
            return {'list': []}
        q = urllib.parse.quote(kw, safe='')
        out, seen = [], set()
        try:
            for u in ('%s/video_search/%s_1.html' % (BASE, q),
                      '%s/video_search/%s_1.html?kind=feed' % (BASE, q)):
                if _remain() < 1:
                    break
                for v in _parse_cards(_fetch(u)):
                    if v['vod_id'] in seen:
                        continue
                    seen.add(v['vod_id'])
                    out.append(v)
        except Exception:
            pass
        return {'list': out} if out else _diag('未找到「%s」或搜索无返回：换词或稍后重试' % kw)

    # ── 播放 ────────────────────────────────────────────────────────────
    def playerContent(self, flag='', id='', vipFlags=None):
        _begin(11)
        raw = str(id or '').strip()
        if not raw:
            return {'parse': 0, 'playUrl': '', 'url': '', 'header': {}}

        low = raw.lower()
        # 已经是直链
        if raw.startswith('http') and ('.m3u8' in low or '.mp4' in low):
            return {'parse': 0, 'playUrl': raw, 'url': raw, 'header': _play_headers()}
        if raw.startswith('/') and ('.m3u8' in low or '.mp4' in low):
            u = BASE + raw
            return {'parse': 0, 'playUrl': u, 'url': u, 'header': _play_headers()}

        try:
            # 短视频 id
            if raw.startswith('feed:'):
                it = _feed_item(raw[5:])
                u = (it or {}).get('url') or ''
                if u:
                    return {'parse': 0, 'playUrl': u, 'url': u, 'header': _play_headers()}
                return {'parse': 0, 'playUrl': '', 'url': '', 'header': {}}

            # 短剧某一集：/video_conter/xx_yy.html?ep=N → 页面 iframe 里取 m3u8
            page_url = raw if raw.startswith('http') else (BASE + raw)
            page = _fetch(page_url)
            stream = _extract_stream(page)
            if stream:
                return {'parse': 0, 'playUrl': stream, 'url': stream, 'header': _play_headers()}

            # 兜底：把页面交给播放器嗅探
            return {'parse': 1, 'playUrl': page_url, 'url': page_url, 'header': dict(_HEADERS)}
        except Exception:
            return {'parse': 0, 'playUrl': '', 'url': '', 'header': {}}

    # ── 其它接口 ────────────────────────────────────────────────────────
    def localProxy(self, param=None):
        # 封面代理别名: ?url=<图>&f=cover.jpg
        param = param or {}
        url = urllib.parse.unquote(str(param.get('url') or param.get('pic') or ''))
        if not url.startswith('http'):
            return [404, 'text/plain', b'not used']
        try:
            req = urllib.request.Request(url, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = resp.read()
                if data:
                    return [200, resp.headers.get('Content-Type') or 'image/jpeg', data]
        except Exception:
            pass
        return [502, 'text/plain', b'cover fetch failed']

    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u

    def manualVideoCheck(self):
        return False

    def action(self, action=None):
        return {}
