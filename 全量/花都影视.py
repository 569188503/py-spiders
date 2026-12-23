# 花都影视 FongMi 蜘蛛 v1.0.0（Butterfly，2026-12-03）
try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

# ===== TVBox 兼容层：宿主缺少 self.net / proxyUrl / getName 时自动接管 =====
import time as _time

try:
    import base64 as _b64
except Exception:
    _b64 = None

try:
    import requests as _requests
except Exception:
    _requests = None

_COMPAT_HOST_ALIASES = ("BaseSpider", "SpiderBase", "_Base", "Base")


def _compat_host_method(name):
    """宿主基类可能以不同别名导入，调用时再解析。"""
    for alias in _COMPAT_HOST_ALIASES:
        cls = globals().get(alias)
        if cls is None:
            continue
        got = getattr(cls, name, None)
        if got is not None:
            return got
    return None


def _compat_b64_decode(text):
    raw = str(text or "").replace(" ", "+").strip()
    if not raw or not _b64:
        return ""
    try:
        return _b64.b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "ignore")
    except Exception:
        return ""


class _NetCompat(object):
    """用 requests 模拟宿主注入的 self.net，返回结构与原生保持一致。"""

    def __init__(self):
        self._session = _requests.Session() if _requests else None
        self._cache = {}
        self._cookies = {}

    def req(self, url, options=None):
        if self._session is None:
            return {"code": 0, "content": b"", "headers": {}, "error": "requests 不可用"}
        opts = options or {}
        headers = {}
        for key, val in (opts.get("headers") or {}).items():
            headers[str(key)] = str(val)
        if opts.get("cookie"):
            headers["Cookie"] = str(opts.get("cookie"))
        method = str(opts.get("method") or "GET").upper()
        post_type = str(opts.get("postType") or "").lower()
        kwargs = {
            "headers": headers,
            "timeout": max(1.0, float(opts.get("timeout") or 8000) / 1000.0),
            "verify": False,
            "allow_redirects": bool(opts.get("redirect", True)),
        }
        if method == "POST":
            data = opts.get("data")
            if post_type == "form":
                kwargs["data"] = data
            elif post_type == "json":
                kwargs["json"] = data
            elif opts.get("body") is not None:
                kwargs["data"] = opts.get("body")
            elif isinstance(data, (dict, list)):
                kwargs["json"] = data
            else:
                kwargs["data"] = data
        try:
            resp = self._session.request(method, url, **kwargs)
            return {
                "code": resp.status_code,
                "content": resp.content or b"",
                "headers": dict(resp.headers),
                "error": "",
            }
        except Exception as err:
            return {"code": 0, "content": b"", "headers": {}, "error": str(err)}

    def sleep(self, ms):
        _time.sleep(max(0.0, float(ms or 0) / 1000.0))

    def json(self, url, options=None):
        resp = self.req(url, options)
        if int(resp.get("code") or 0) != 200:
            return {}
        try:
            return json.loads((resp.get("content") or b"").decode("utf-8", "ignore"))
        except Exception:
            return {}

    def map(self, items, func, workers=4):
        from concurrent.futures import ThreadPoolExecutor
        items = list(items or [])
        if not items or not callable(func):
            return []
        size = max(1, min(int(workers or 4), len(items)))

        def call(pair):
            index, item = pair
            return func(item, index)

        with ThreadPoolExecutor(max_workers=size) as pool:
            return list(pool.map(call, list(enumerate(items))))

    def batch(self, items, workers=4):
        def one(item, index):
            if isinstance(item, dict):
                return self.req(item.get("url") or "", item)
            return self.req(str(item), None)

        return self.map(items, one, workers)

    def cached(self, key, options=None, loader=None):
        opts = options or {}
        ttl = float(opts.get("ttl") or 0) / 1000.0
        now = _time.time()
        hit = self._cache.get(key)
        if hit and ttl > 0 and now - hit[0] < ttl:
            return hit[1]
        try:
            value = loader() if callable(loader) else None
        except Exception:
            return hit[1] if (hit and opts.get("stale")) else None
        self._cache[key] = (now, value)
        return value

    def setCookie(self, url, cookie):
        self._cookies[str(url)] = str(cookie)

    def getCookie(self, url):
        return self._cookies.get(str(url), "")

    def clearCache(self):
        self._cache.clear()


class _LocalCompat(object):
    """模拟宿主注入的 self.local 键值存储。"""

    def __init__(self):
        self._store = {}

    def get(self, key, default=""):
        return self._store.get(str(key), default)

    def set(self, key, value):
        self._store[str(key)] = value
        return None

    def delete(self, key):
        self._store.pop(str(key), None)
        return None



TIMEOUT_MS = 8000

import base64
import gzip
import html
import json
import re
import urllib.parse

_SITE_URL = "https://hd28.huadutx.com"
_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
_ASPECT = 1.49
_BRAND = "影视"
_GROUP = "TG群: @channel"
_DIRECTOR = "影视"
_LINE_MAIN = "默认线路"
_LINE_RELATED = "相关推荐"

_SHOW_CLASSES = [
    (1, "最新中文字幕"),
    (2, "最新无字幕"),
    (3, "最新国产"),
    (4, "最新欧美"),
    (5, "最新动漫"),
    (6, "最新中字有码"),
    (7, "最新骑兵有码"),
    (8, "最新中字无码"),
    (9, "最新步兵无码"),
    (10, "最新国产精品"),
    (11, "最新国产传媒"),
    (12, "最新欧美中字"),
    (13, "最新糖心Vlog"),
    (14, "最新中字里番"),
    (15, "最新3D动漫"),
    (16, "最新AI短剧"),
]

_SHOW_PINYIN = {
    1: "zhongwenzimu",
    2: "wuzimu",
    3: "guochan",
    4: "oumei",
    5: "dongman",
    6: "zhongziyouma",
    7: "qibingyouma",
    8: "zhongziwuma",
    9: "bubingwuma",
    10: "guochanjingpin",
    11: "guochanchuanmei",
    12: "oumeizhongzi",
    13: "tangxinVlog",
    14: "zhongzilifan",
    15: "3Ddongman",
    16: "AIduanju",
}


def format_remarks(brand="影视", meta=""):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (brand, clean_meta)
    return brand


def _clean_text(s, limit=0):
    if s is None:
        return ""
    t = html.unescape(str(s))
    t = re.sub(r"[\s\u00a0]+", " ", t).strip()
    if limit > 0:
        t = t[:limit]
    return t


def _abs_url(u, host):
    if not u:
        return ""
    if u.startswith("http://") or u.startswith("https://"):
        return u
    if u.startswith("//"):
        return "https:" + u
    if u.startswith("/"):
        return host + u
    return host + "/" + u


def _format_poster(pic, host, proxy_base=""):
    if not pic:
        return ""
    if proxy_base:
        return "%s&type=img&url=%s&f=cover.jpg" % (proxy_base, urllib.parse.quote(pic))
    return "%s@Referer=%s@User-Agent=%s" % (pic, host + "/", urllib.parse.quote(_UA))


def _parse_cards(html_text, host, proxy_base=""):
    text = html.unescape(html_text)
    items = []
    seen = {}
    anchor_re = re.compile(r'<a[^>]*href="/voddetail(\d+)\.html"[^>]*>([\s\S]*?)</a>')
    for m in anchor_re.finditer(text):
        vid = m.group(1)
        if vid in seen:
            continue
        chunk = m.group(0)
        if "data-original=" not in chunk:
            continue
        pm = re.search(r'data-original="([^"]+)"', chunk)
        pic = pm.group(1) if pm else ""
        if not pic or not pic.startswith("http"):
            continue
        title = ""
        tm = re.search(r'alt="([^"]*)"', chunk)
        if tm:
            title = _clean_text(tm.group(1), 240)
        if not title:
            tm2 = re.search(r'title="([^"]*)"', chunk)
            if tm2:
                title = _clean_text(tm2.group(1), 240)
        if not title:
            title = vid
        dur = ""
        dm = re.search(r'pic-tag-b[^>]*>([^<]*)<', chunk)
        if dm:
            dur = _clean_text(dm.group(1), 32)
        tag = ""
        gm = re.search(r'pic-tag-t[^>]*>([^<]*)<', chunk)
        if gm:
            tag = _clean_text(gm.group(1), 32)
        if dur:
            remarks = format_remarks(_BRAND, dur)
        elif tag:
            remarks = format_remarks(_BRAND, tag)
        else:
            remarks = _BRAND
        item = {
            "vod_id": "vod/" + vid,
            "vod_name": title,
            "vod_pic": _format_poster(pic, host, proxy_base),
            "vod_remarks": remarks,
            "style": {"type": "rect", "ratio": _ASPECT},
            "vod_tag": "video",
        }
        seen[vid] = True
        items.append(item)
    return items


def _parse_last_page(html_text):
    vals = [int(x) for x in re.findall(r'/vodshow/[a-zA-Z0-9]+--------(\d+)---\.html', html_text)]
    vals = [v for v in vals if v > 0]
    return max(vals) if vals else 0


def _parse_search_last_page(html_text):
    vals = [int(x) for x in re.findall(r'/vodsearch/[^"]*----------(\d+)---\.html', html_text)]
    vals = [v for v in vals if v > 0]
    return max(vals) if vals else 0


def _detail_field_raw(text, label):
    key = '<strong class="label-width">' + label + '：</strong>'
    i = text.find(key)
    if i < 0:
        return ""
    open_tag = '<span class="detail-content">'
    s = text.find(open_tag, i)
    if s < 0:
        return ""
    s += len(open_tag)
    e = text.find("</span>", s)
    if e < 0:
        return ""
    return text[s:e]


def _detail_field(text, label):
    raw = _detail_field_raw(text, label)
    raw = re.sub(r"<[^>]+>", "", raw)
    return _clean_text(raw, 2000)


def _detail_tags(text):
    raw = _detail_field_raw(text, "类别")
    tags = []
    if not raw:
        return tags
    for m in re.finditer(r'<a[^>]*>([^<]*)</a>', raw):
        inner = m.group(1)
        if not inner:
            continue
        first = inner[0]
        if first in (" ", "\u00a0", "\t", "\n"):
            continue
        t = _clean_text(inner, 32)
        if t:
            tags.append(t)
    return tags


def _parse_detail(html_text, host, vid, proxy_base=""):
    text = html.unescape(html_text)
    d = {"vod_id": vid}
    d["title"] = _detail_field(text, "名称")
    d["category"] = _detail_field(text, "分类")
    d["tags"] = _detail_tags(text)
    d["actor"] = _detail_field(text, "演员")
    d["date"] = _detail_field(text, "日期")
    d["dur"] = _detail_field(text, "时长")
    d["year"] = d["date"][:4] if len(d["date"]) >= 4 else ""
    poster = ""
    pm = re.search(r'data-original="(https://[^"]*/upload/vod/[^"]+)"', text)
    if pm:
        poster = pm.group(1)
    d["poster"] = poster
    play_path = ""
    lm = re.search(r'href="(/vodplay/\d+-\d+-\d+\.html)"', text)
    if lm:
        play_path = lm.group(1)
    if not play_path:
        play_path = "/vodplay/" + vid + "-1-1.html"
    d["play_path"] = play_path
    i = text.find("猜你喜欢")
    rel = []
    if i >= 0:
        rel = _parse_cards(text[i:], host, proxy_base)
    d["related"] = rel
    return d


def _build_content(detail, host, rel_names=None):
    lines = []
    lines.append("影视官方交流群：@channel")
    lines.append("当前主站：" + host)
    lines.append("━" * 28)
    lines.append("━" * 7)
    lines.append("标题：" + detail.get("title", ""))
    lines.append("分类：" + detail.get("category", ""))
    lines.append("片源：" + host)
    lines.append("编号：" + detail.get("vod_id", ""))
    rel_names = rel_names or []
    if rel_names:
        lines.append("相关推荐：")
        for i, t in enumerate(rel_names[:6]):
            lines.append("%d. %s" % (i + 1, t))
    if detail.get("dur"):
        lines.append("时长：" + detail["dur"])
    if detail.get("tags"):
        lines.append("标签：" + "、".join(detail["tags"]))
    return "\n".join(lines)


def _decode_player(html_text):
    m = re.search(r'var player_(?:data|aaaa)=(\{[^<]*\})\s*;?\s*</script>', html_text or "")
    if not m:
        mm = re.search(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', (html_text or "").replace("\\/", "/"))
        return mm.group(0) if mm else ""
    try:
        pd = json.loads(m.group(1))
    except Exception:
        return ""
    media = pd.get("url") or ""
    if not media:
        return ""
    enc = pd.get("encrypt")
    try:
        if enc == 2 or enc == "2":
            media = urllib.parse.unquote(base64.b64decode(media).decode("ascii"))
        elif enc == 1 or enc == "1":
            media = urllib.parse.unquote(media)
    except Exception:
        return ""
    return media


class Spider(BaseSpider):
    def getName(self):
        host_method = _compat_host_method("getName")
        if host_method is not None:
            try:
                got = host_method(self)
                if got:
                    return got
            except Exception:
                pass
        for attr in ("name", "siteName"):
            value = getattr(self, attr, None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        path = str(globals().get("__file__") or "").replace("\\", "/")
        base = path.rsplit("/", 1)[-1]
        if base.endswith(".py"):
            base = base[:-3]
        if base:
            return base
        return self.__class__.__name__

    def proxyUrl(self, params=None):
        host_method = _compat_host_method("proxyUrl")
        if host_method is not None:
            try:
                got = host_method(self, params)
                if got:
                    return got
            except Exception:
                pass
        url = ""
        if isinstance(params, dict):
            url = str(params.get("url") or params.get("img") or "").strip()
        base = ""
        try:
            base = self.getProxyUrl() or ""
        except Exception:
            base = ""
        if not url or not base or not _b64:
            return base or url
        sep = "&" if "?" in base else "?"
        return base + sep + "type=img&url=" + _b64.b64encode(url.encode("utf-8")).decode()

    def localProxy(self, param):
        params = dict(param) if isinstance(param, dict) else {}
        url = str(params.get("url") or "")
        if url and not url.startswith("http"):
            decoded = _compat_b64_decode(url)
            if decoded.startswith("http"):
                params["url"] = decoded
        try:
            result = self.proxy(params)
        except Exception:
            return [500, "text/plain", b"", ""]
        if isinstance(result, (list, tuple)) and len(result) >= 3:
            return [
                result[0],
                result[1],
                result[2],
                result[3] if len(result) > 3 else "",
            ]
        return [404, "text/plain", b"", ""]

    def _install_compat(self):
        if getattr(self, "net", None) is None:
            self.net = _NetCompat()
        if getattr(self, "local", None) is None:
            self.local = _LocalCompat()

    def __init__(self):
        super(Spider, self).__init__()
        self.site_url = _SITE_URL
        self.hosts = [_SITE_URL]
        self.options = {}

    def init(self, extend=""):
        self._install_compat()
        try:
            data = json.loads(extend) if isinstance(extend, str) and extend.strip() else {}
        except Exception:
            data = {}
        if isinstance(data, dict):
            host = str(data.get("host") or "").strip().rstrip("/")
            if host.startswith("http://") or host.startswith("https://"):
                self.site_url = host
                self.hosts = [host]
        self.options = data if isinstance(data, dict) else {}

    def _http_get(self, url, referer=""):
        headers = {
            "User-Agent": _UA,
            "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Connection": "keep-alive"
        }
        if referer:
            headers["Referer"] = referer
        last_err = None
        deadline = _time.time() + 11  # 两次重试共享总时限，不叠乘
        for _ in range(2):
            remain_ms = int((deadline - _time.time()) * 1000)
            if remain_ms < 1200:
                break
            try:
                resp = self.net.req(
                    url,
                    {
                        "headers": headers,
                        "timeout": max(1000, min(TIMEOUT_MS, remain_ms)),
                        "buffer": 3,
                    }
                )
            except Exception as e:
                last_err = e
                continue
            if resp.get("error"):
                last_err = RuntimeError(str(resp.get("error")))
                continue
            raw = resp.get("content", b"")
            if isinstance(raw, str):
                raw = raw.encode("utf-8")
            code = resp.get("code", 0)
            if raw[:2] == b"\x1f\x8b":
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            return {"status": code, "data": raw, "url": url}
        raise last_err

    def _http_text(self, url, referer=""):
        r = self._http_get(url, referer)
        if r["status"] != 200:
            raise ValueError("请求失败（%d）" % r["status"])
        return r["data"].decode("utf-8", "replace")

    def _fetch_or_none(self, url, referer=""):
        try:
            return self._http_text(url, referer)
        except Exception:
            return None

    def homeContent(self, filter):
        classes = [{"type_id": "show%d" % n, "type_name": name} for n, name in _SHOW_CLASSES]
        return {"class": classes}

    def _proxy_base(self):
        try:
            base = self.proxyUrl()
        except Exception:
            base = ""
        return base if isinstance(base, str) else ""

    def _diag(self, why=""):
        return {"vod_id": "diag@huadu", "vod_name": "⚠️ 暂无内容（点开看原因）", "vod_pic": "",
                "vod_remarks": "诊断",
                "vod_content": "花都影视没返回数据。%s 常见原因：移动网络打不开 %s、站点临时故障。"
                               "换网络/挂 VPN 后重试；一直不行说明域名已轮换，需更新源。" % (why, self.site_url)}

    def homeVideoContent(self):
        html = self._fetch_or_none(self.site_url + "/")
        if html is None:
            return {"list": [self._diag()]}
        cards = _parse_cards(html, self.site_url, self._proxy_base())
        for c in cards:
            c["vod_name"] = c["vod_name"] or c["vod_id"]
        return {"list": cards or [self._diag("首页打开了但没解析到卡片，站点结构可能变了。")]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        tid = str(tid or "")
        if tid.startswith("show"):
            try:
                num = int(tid[4:])
            except Exception:
                return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
            return self._show_page(num, page)
        return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}

    def _show_page(self, num, page):
        if num < 1 or num > 16:
            return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
        if page == 1:
            url = self.site_url + "/vodshow/%d-----------.html" % num
        else:
            slug = _SHOW_PINYIN.get(num)
            if not slug:
                return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
            url = self.site_url + "/vodshow/%s--------%d---.html" % (slug, page)
        html = self._fetch_or_none(url)
        if html is None:
            lst = [self._diag()] if page == 1 else []
            return {"list": lst, "page": page, "pagecount": page, "limit": 20, "total": len(lst)}
        cards = _parse_cards(html, self.site_url, self._proxy_base())
        pagecount = _parse_last_page(html) or page
        if not cards:
            pagecount = page
            if page == 1:
                cards = [self._diag("列表页打开了但没解析到卡片，站点结构可能变了。")]
        if pagecount < 1:
            pagecount = 1
        return {"list": cards, "page": page, "pagecount": pagecount, "limit": 20, "total": 0}

    def searchContent(self, key, quick, pg="1"):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        q = _clean_text(key or "")
        if not q:
            return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
        eq = urllib.parse.quote(q)
        if page == 1:
            url = self.site_url + "/vodsearch/" + eq + "-------------.html"
        else:
            url = self.site_url + "/vodsearch/" + eq + "----------" + str(page) + "---.html"
        html = self._fetch_or_none(url)
        if html is None:
            lst = [self._diag()] if page == 1 else []
            return {"list": lst, "page": page, "pagecount": page, "limit": 20, "total": len(lst)}
        cards = _parse_cards(html, self.site_url, self._proxy_base())
        pagecount = _parse_search_last_page(html) or page
        if not cards:
            pagecount = page
            if page == 1:
                cards = [self._diag("没搜到「%s」，也可能是站点没返回。" % q)]
        if pagecount < 1:
            pagecount = 1
        return {"list": cards, "page": page, "pagecount": pagecount, "limit": 20, "total": 0}

    def _detail(self, video_id):
        raw = str(video_id or "")
        vid = raw[4:] if raw.startswith("vod/") else raw
        if not re.match(r"^\d+$", vid):
            raise ValueError("缺少视频编号")
        url = self.site_url + "/voddetail" + vid + ".html"
        try:
            html = self._http_text(url)
        except Exception:
            raise ValueError("请求失败，请检查网络后重试")
        if not html:
            raise ValueError("视频不存在或已删除")
        detail = _parse_detail(html, self.site_url, vid, self._proxy_base())
        if not detail["title"]:
            raise ValueError("视频不存在或已删除")
        title = detail["title"]
        vod = {}
        vod["vod_id"] = "vod/" + vid
        vod["vod_name"] = title
        vod["vod_pic"] = _format_poster(detail["poster"], self.site_url, self._proxy_base())
        vod["vod_bg"] = detail["poster"]
        vod["vod_background"] = detail["poster"]
        vod["vod_banner"] = detail["poster"]
        vod["vod_year"] = detail["year"]
        vod["vod_remarks"] = format_remarks(_BRAND, detail["dur"])
        actor = detail["actor"]
        vod["vod_actor"] = (actor + ",TG群: @channel") if actor else _GROUP
        vod["vod_director"] = _DIRECTOR
        vod["vod_type"] = detail["category"]
        flags = [_LINE_MAIN]
        urls = []
        ep_name = re.sub(r"[$#]", "", title)
        urls.append("%s$%s" % (ep_name[:120] or "正片", detail["play_path"]))
        rel_cards = detail["related"]
        if rel_cards:
            flags.append(_LINE_RELATED)
            eps = []
            for c in rel_cards:
                rid = c["vod_id"][4:] if c["vod_id"].startswith("vod/") else c["vod_id"]
                name = re.sub(r"[$#]", "", c["vod_name"] or rid)
                eps.append("%s$/vodplay/%s-1-1.html" % (name[:120], rid))
            urls.append("#".join(eps))
        rel_names = []
        for c in rel_cards[:6]:
            rel_names.append(re.sub(r"[$#]", "", c["vod_name"] or ""))
        vod["vod_content"] = _build_content(detail, self.site_url, rel_names)
        vod["vod_play_from"] = "$$$".join(flags)
        vod["vod_play_url"] = "$$$".join(urls)
        return {"list": [vod]}

    def detailContent(self, ids):
        if not ids or str(ids[0]).startswith("diag@"):
            v = self._diag(); v["vod_play_from"] = "诊断"
            v["vod_play_url"] = "提示$" + self.site_url + "/"
            return {"list": [v]}
        responses = []
        for video_id in ids:
            try:
                response = self._detail(video_id)
            except Exception as e:
                v = self._diag(str(e) or "视频不存在或已删除"); v["vod_id"] = str(video_id)
                v["vod_play_from"] = "诊断"; v["vod_play_url"] = "提示$" + self.site_url + "/"
                return {"list": [v], "msg": str(e) or "视频不存在或已删除"}
            if not response.get("list"):
                v = self._diag(response.get("msg") or "视频不存在或已删除"); v["vod_id"] = str(video_id)
                v["vod_play_from"] = "诊断"; v["vod_play_url"] = "提示$" + self.site_url + "/"
                return {"list": [v], "msg": response.get("msg") or "视频不存在或已删除"}
            responses.append(response)
        merged = []
        for response in responses:
            for item in response["list"]:
                merged.append(item)
        result = dict(responses[0])
        result["list"] = merged
        return result

    def playerContent(self, flag, id, vipFlags):
        if not isinstance(vipFlags, list):
            vipFlags = []
        ep = str(id or "").split("$$$")[0].split("#")[0]
        if "$" in ep and not ep.startswith("http"):
            ep = ep.rsplit("$", 1)[-1]
        if ep.startswith("http://") or ep.startswith("https://"):
            play_url = ep
        elif ep.startswith("/"):
            play_url = self.site_url + ep
        else:
            return {"parse": 0, "msg": "缺少播放地址"}
        try:
            html = self._http_text(play_url, self.site_url + "/")
        except Exception:
            return {"parse": 1, "url": play_url, "msg": "直取失败，转嗅探",
                    "header": {"Referer": self.site_url + "/", "User-Agent": _UA}}
        media = _decode_player(html)
        if not media or not media.startswith("http"):
            return {"parse": 1, "url": play_url, "msg": "未解析到直链，转嗅探",
                    "header": {"Referer": self.site_url + "/", "User-Agent": _UA}}
        header = {"Referer": play_url, "User-Agent": _UA, "Origin": self.site_url}
        result = {
            "parse": 0,
            "url": media,
            "header": header
        }
        low = media.lower()
        if ".m3u8" not in low and ".mp4" not in low:
            result["format"] = "hls"
        return result

    def proxy(self, params):
        if not isinstance(params, dict) or params.get("type") != "img":
            return [404, "text/plain; charset=utf-8", "Proxy not configured"]
        target = params.get("url") or ""
        if isinstance(target, list):
            target = target[0] if target else ""
        if not (isinstance(target, str) and (target.startswith("http://") or target.startswith("https://"))):
            return [404, "text/plain; charset=utf-8", "Proxy not configured"]
        try:
            r = self._http_get(target, self.site_url + "/")
        except Exception as e:
            return [500, "text/plain; charset=utf-8", str(e)]
        if r["status"] != 200:
            return [500, "text/plain; charset=utf-8", "upstream %d" % r["status"]]
        data = r["data"]
        if len(data) > 20 * 1024 * 1024:
            return [500, "text/plain; charset=utf-8", "image too large"]
        if data[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        elif data[:4] == b"GIF8":
            mime = "image/gif"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            return [500, "text/plain; charset=utf-8", "not an image"]
        return [200, mime, data]

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        path = urllib.parse.urlsplit(str(url or "")).path.lower()
        return path.endswith((".m3u8", ".mp4", ".mkv", ".flv", ".mp3", ".m4a", ".aac"))

    def destroy(self):
        self.options = {}

