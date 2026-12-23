# MissAV FongMi 爬虫 v1.0.4（nl373，2026-12-01）
import base64
import gzip
import json
import re
import zlib
from urllib.parse import quote, unquote, urljoin

try:
    from base.spider import Spider as BaseSpider
except ImportError:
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
PROBE_TIMEOUT_MS = 5000
HOST_CACHE_KEY = "missavcn_host"
NAV_IDX_KEY = "missavcn_nav_idx"
DEFAULT_HOST = "https://www.missav8.net"
NAV_URLS = [
    "https://x99dh.net",
    "https://x99dh.lat",
    "https://x99dh.one",
]
SITE_NAME = "MissAV"
IMG_HOST = "https://imgcdn10.vcwinford.cc"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
PLAY_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
PLAY_REFERER = "https://missav.ws/"
PLAY_ORIGIN = "https://missav.ws"
BRAND_ACTOR = "TG群: @channel"
BRAND_DIRECTOR = "影视"
BRAND = "影视"
LINE_NAME = "默认线路"
PAGE_SIZE = 12
PIC_RATIO = 1.78
GATE_COOKIE = "x-index-auth=authed"

CATEGORIES = [
    ("/dm278/cn/chinese-subtitle", "中文字幕", "common"),
    ("/dm539/cn/new", "最近更新", "common"),
    ("/dm635/cn/release", "新作上市", "common"),
    ("/dm817/cn/uncensored-leak", "无码流出", "common"),
    ("/dm301/cn/today-hot", "今日热门", "common"),
    ("/dm170/cn/weekly-hot", "本週热门", "common"),
    ("/dm273/cn/monthly-hot", "本月热门", "common"),
    ("actresses", "💃 女优专区", "actress"),
    ("/cn/genres/VR", "🕶 VR专区", "common"),
    ("/dm597/cn/fc2", "FC2", "common"),
    ("/dm2208642/cn/heyzo", "HEYZO", "common"),
    ("/dm42/cn/tokyohot", "东京热", "common"),
    ("/dm5199603/cn/1pondo", "一本道", "common"),
    ("/dm7704788/cn/caribbeancom", "加勒比", "common"),
    ("/dm7208981/cn/10musume", "天然素人", "common"),
    ("/dm3600557/cn/pacopacomama", "熟女俱乐部", "common"),
    ("/dm36/cn/siro", "SIRO", "common"),
    ("/dm34/cn/luxu", "LUXU", "common"),
    ("/dm63/cn/madou", "麻豆传媒", "common"),
]

COMMON_FILTERS = [
    (
        "sort",
        "排序",
        [
            ("", "默认排序"),
            ("released_at", "发行日期"),
            ("published_at", "最近更新"),
            ("saved", "收藏最多"),
            ("today_views", "今日浏览"),
            ("weekly_views", "本周浏览"),
            ("monthly_views", "本月浏览"),
            ("views", "总浏览数"),
        ],
    ),
    (
        "filters",
        "过滤",
        [
            ("", "所有作品"),
            ("individual", "单人作品"),
            ("multiple", "多人作品"),
            ("chinese-subtitle", "中文字幕"),
        ],
    ),
]

ACTRESS_FILTERS = [
    (
        "sort",
        "女优排序",
        [
            ("", "默认排序"),
            ("videos", "影片最多"),
        ],
    ),
    (
        "cup",
        "罩杯筛选",
        [
            ("", "全部罩杯"),
        ] + [
            (c, c + " 罩杯")
            for c in "ABCDEFGHIJK"
        ],
    ),
    (
        "age",
        "年龄",
        [
            ("", "全部年龄"),
            ("<20", "20 岁以下"),
            ("20-30", "20 - 30 岁"),
            ("30-40", "30 - 40 岁"),
            ("40-50", "40 - 50 岁"),
            (">50", "50 岁以上"),
        ],
    ),
]

BANNED_SLUGS = {
    "chinese-subtitle",
    "new",
    "release",
    "uncensored-leak",
    "today-hot",
    "weekly-hot",
    "monthly-hot",
    "genres",
    "actresses",
    "makers",
    "series",
    "tags",
    "vip",
    "saved",
    "playlists",
    "history",
    "login",
    "register",
    "siro",
    "luxu",
    "gana",
}

B64_RE = re.compile(r"""["']([A-Za-z0-9+/=]{100,})["']""")
HOST_ORIGIN_RE = re.compile(r"^(https?://[^/]+)", re.I)
HREF_RE = re.compile(r'href=["\']([^"\']*\/(?:cn|dm\d+\/cn)\/([A-Za-z0-9_-]+))["\']')
IMG_DATASRC_RE = re.compile(r'<img[^>]+data-src=["\']([^"\']+)["\']', re.I)
NAME_DIV_RE = re.compile(r'<div[^>]*class=["\'][^"\']*(?:title|my-2|font-semibold)[^"\']*["\'][^>]*>([\s\S]*?)</div>', re.I)
ALT_RE = re.compile(r'alt=["\']([^"\']+)["\']', re.I)
ANCHOR_INNER_RE = re.compile(r'<a[^>]*>([\s\S]*?)</a>')
ANCHOR_FALLBACK_RE = re.compile(r'<a[^>]+href=["\'](?:https?://[^"\']+|/[^"\']+)["\'][^>]*>[\s\S]*?</a>')
DUR_RE = re.compile(r'(\d{1,2}:\d{2}(?::\d{2})?)')
TAG_RE = re.compile(r"<[^>]+>")
TITLE_TAG_RE = re.compile(r"<title>(.*?)</title>", re.I)
OG_IMAGE_RE = re.compile(r'<meta\s+property=["\']og:image["\']\s+content=["\']([^"\']+)["\']', re.I)
GENRE_RE = re.compile(r'/cn/genres/[^"\']+["\'][^>]*>([^<]+)</a>')
ID_FROM_URL_RE = re.compile(r'\/(?:cn|dm\d+\/cn)\/([A-Za-z0-9_-]+)')
PACKER_RE = re.compile(r'eval\(function\(p,a,c,k,e,[rd]\)[\s\S]*?\}\(([\'"][\s\S]*?[\'"])\s*,\s*(\d+)\s*,\s*(\d+)\s*,\s*([\'"][^\'"]+[\'"])\.split', re.I)
SRC_1280_RE = re.compile(r"source1280\s*=\s*['\"]([^'\"]+)['\"]")
SRC_842_RE = re.compile(r"source842\s*=\s*['\"]([^'\"]+)['\"]")
SRC_AUTO_RE = re.compile(r"source\s*=\s*['\"]([^'\"]+)['\"]")
HLS_UUID_RE = re.compile(r'hls\.loadSource\(["\']https?://[^/]+/([a-f0-9-]{36})/playlist\.m3u8["\']\)', re.I)
PLAIN_UUID_RE = re.compile(r'https?://(?:surrit\.com|sixyik\.com)/([a-f0-9-]{36})/playlist\.m3u8', re.I)
WORD_RE = re.compile(r"\b\w+\b", re.ASCII)
ORIGIN_PREFIX_RE = re.compile(r"^https?://[^/]+")

PACKER_CHARS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def format_remarks(meta=""):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (BRAND, clean_meta)
    return BRAND


def int2base(x, base):
    if x < 0:
        return "-" + int2base(-x, base)
    res = ""
    while x > 0:
        res = PACKER_CHARS[x % base] + res
        x //= base
    return res or "0"


def unpack_packer(p, a, c, k):
    d = {}
    cc = c
    while cc > 0:
        cc -= 1
        key = int2base(cc, a)
        val = k[cc] if cc < len(k) and k[cc] else key
        d[key] = val
    return WORD_RE.sub(lambda m: d.get(m.group(0), m.group(0)), p)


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
        return base + sep + "type=img&url=" + _b64.b64encode(url.encode("utf-8")).decode() + "&f=cover.jpg"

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
        self._install_compat()
        self.host = DEFAULT_HOST
        self._custom_host = ""
        self._discovered = ""
        self._discovery_done = False
        self._nav_failures = 0

    def init(self, extend=""):
        self._install_compat()
        self.host = DEFAULT_HOST
        self._custom_host = ""
        self._discovered = ""
        self._discovery_done = False
        self._nav_failures = 0
        if isinstance(extend, dict):
            url = str(extend.get("host") or "").strip()
            if url:
                self.host = url
                self._custom_host = url
            return
        text = str(extend or "").strip()
        if not text:
            return
        if text.startswith("http"):
            self.host = text
            self._custom_host = text
            return
        try:
            data = json.loads(text)
        except Exception:
            data = None
        if isinstance(data, dict):
            url = str(data.get("host") or "").strip()
            if url:
                self.host = url
                self._custom_host = url

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def action(self, action):
        return {"msg": "不支持此操作"}

    def liveContent(self, url=""):
        return ""

    def destroy(self):
        self._discovered = ""
        self._discovery_done = False
        self._nav_failures = 0
        return None

    def _decode_b64_utf8(self, raw):
        try:
            dec = base64.b64decode(raw)
            return dec.decode("utf-8", errors="strict")
        except Exception:
            return ""

    def _host_from_nav(self, res):
        if not res["code"]:
            return ""
        if not 200 <= res["code"] < 300:
            return ""
        text = res["text"]
        if not text:
            return ""
        for m in B64_RE.finditer(text):
            dec = self._decode_b64_utf8(m.group(1))
            if not dec:
                continue
            try:
                unq = unquote(dec, errors="strict")
            except Exception:
                continue
            if SITE_NAME not in unq:
                continue
            if "[" not in unq:
                continue
            if "{" not in unq:
                continue
            try:
                site_list = json.loads(unq)
            except Exception:
                continue
            if not isinstance(site_list, list):
                continue
            for item in site_list:
                if not isinstance(item, dict):
                    continue
                item_name = str(item.get("name") or "").strip()
                if item_name != SITE_NAME:
                    continue
                if not item.get("url"):
                    continue
                mm = HOST_ORIGIN_RE.match(str(item["url"]))
                if mm:
                    return mm.group(1)
        return ""

    def _diag_card(self, what="列表失败"):
        return [{"vod_id": "diag", "vod_name": "MissAV 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + getattr(self, "_diag", ""))[:90]}]

    def _discover_host(self, deadline=None, force=False):
        """导航站三枚并行竞速(共用时限),只在直连失败后作兜底调用。"""
        if self._custom_host:
            return self.host
        if self._discovered and not force:
            return self._discovered
        if not force:
            cached = self.local.get(HOST_CACHE_KEY, "")
            if cached and str(cached).startswith("http"):
                self._discovered = str(cached).strip().rstrip("/")
                self.host = self._discovered
                return self._discovered
        deadline = deadline or (_time.time() + 5)
        from concurrent.futures import ThreadPoolExecutor, as_completed
        def one(nav):
            left = max(0.5, min(4.0, deadline - _time.time()))
            return self._host_from_nav(self._http(nav, nav + "/", timeout_ms=int(left * 1000)))
        ex = ThreadPoolExecutor(max_workers=len(NAV_URLS))
        try:
            futs = [ex.submit(one, nav) for nav in NAV_URLS]
            for f in as_completed(futs, timeout=max(0.5, deadline - _time.time())):
                host = f.result()
                if host:
                    self._discovered = host
                    self.host = host
                    self._discovery_done = True
                    self.local.set(HOST_CACHE_KEY, host)
                    return host
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        self._discovery_done = True
        return DEFAULT_HOST

    def _active_host(self):
        # 直连优先:缓存/默认域名直接用,不先打导航站(移动打不开导航就白等5s)
        if self._custom_host:
            return self.host
        if self._discovered:
            return self._discovered
        cached = self.local.get(HOST_CACHE_KEY, "")
        if cached and str(cached).startswith("http"):
            self._discovered = str(cached).strip().rstrip("/")
            self.host = self._discovered
            return self._discovered
        return DEFAULT_HOST

    def _http(self, target_url, referer, timeout_ms=None):
        if not target_url:
            return {
                "code": 0,
                "text": "",
                "bytes": b"",
                "err": "empty url",
                "final_url": "",
            }
        if target_url.startswith("//"):
            target_url = "https:" + target_url
        elif target_url.startswith("/"):
            target_url = self.host + target_url
        headers = {
            "User-Agent": UA,
            "Referer": referer if referer else (self.host + "/"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Cookie": GATE_COOKIE,
        }
        try:
            resp = self.net.req(
                target_url,
                {
                    "headers": headers,
                    "timeout": timeout_ms if timeout_ms is not None else TIMEOUT_MS,
                    "buffer": 3,
                },
            )
        except Exception as exc:
            return {
                "code": -1,
                "text": "",
                "bytes": b"",
                "err": str(exc),
                "final_url": target_url,
            }
        if resp.get("error"):
            return {
                "code": -1,
                "text": "",
                "bytes": b"",
                "err": str(resp.get("error")),
                "final_url": target_url,
            }
        code = resp.get("code", 0)
        raw = resp.get("content", b"")
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if not 200 <= code < 300:
            try:
                text = raw.decode("utf-8")
            except Exception:
                text = raw.decode("latin1", errors="ignore")
            return {
                "code": code,
                "text": text,
                "bytes": b"",
                "err": "HTTP %s" % code,
                "final_url": target_url,
            }
        headers_out = resp.get("headers") or {}
        enc = ""
        if isinstance(headers_out, dict):
            enc = headers_out.get("Content-Encoding", "") or ""
            if isinstance(enc, list):
                enc = enc[0] if enc else ""
        if raw.startswith(b"\x1f\x8b") or enc == "gzip":
            try:
                raw = gzip.decompress(raw)
            except Exception:
                pass
        elif enc == "deflate":
            try:
                raw = zlib.decompress(raw)
            except Exception:
                try:
                    raw = zlib.decompress(raw, -zlib.MAX_WBITS)
                except Exception:
                    pass
        try:
            text = raw.decode("utf-8")
        except Exception:
            text = raw.decode("latin1", errors="ignore")
        return {
            "code": code,
            "text": text,
            "bytes": raw,
            "err": "",
            "final_url": target_url,
        }

    def _resolve_url(self, target, base):
        if not target:
            return ""
        if target.startswith("//"):
            return "https:" + target
        if target.startswith("http"):
            return target
        return urljoin(base + "/", target)

    def _fetch_page(self, target_url, referer=None):
        """共享总时限12s:直连 -> 失败才并行导航发现新域名 -> 换域名重试。
        原:导航5s+取页8s+同址重试8s+导航5s+取页8s=34s。"""
        deadline = _time.time() + 12
        base = self._active_host()
        full = self._resolve_url(target_url, base)
        ref = referer if referer is not None else (base + "/")

        def attempt(url, b):
            left = deadline - _time.time()
            if left <= 0.5:
                return None
            res = self._http(url, b + "/", timeout_ms=int(min(8.0, left) * 1000))
            if res["code"] and 200 <= res["code"] < 300 and res["text"] and len(res["text"]) > 1000:
                return (res["text"], b, res["final_url"] or url)
            self._diag = "host=%s code=%s %s" % (b, res.get("code"), res.get("err", ""))[:80]
            return None

        got = attempt(full, base)
        if got:
            return got
        if not self._custom_host and _time.time() < deadline - 2:
            self._discovered = ""
            self.local.set(HOST_CACHE_KEY, "")
            base2 = self._discover_host(deadline=min(deadline - 1, _time.time() + 4), force=True)
            for b in dict.fromkeys([base2, DEFAULT_HOST]):
                if b == base:
                    continue
                healed = ORIGIN_PREFIX_RE.sub(b, full)
                got = attempt(healed, b)
                if got:
                    return got
        return ("", base, full)

    def _mime_of(self, data):
        if not data:
            return ""
        if data[:3] == b"\xff\xd8\xff":
            return "image/jpeg"
        if data[:4] == b"\x89PNG":
            return "image/png"
        if data[:4] == b"GIF8":
            return "image/gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        return ""

    def _proxy_pic(self, url):
        target = str(url or "").strip()
        if not target:
            return ""
        try:
            return self.proxyUrl(
                {
                    "type": "img",
                    "url": target,
                }
            )
        except Exception:
            return "%s@Referer=%s@User-Agent=%s" % (
                target,
                quote(self.host + "/", safe=""),
                quote(UA, safe=""),
            )

    def _parse_cards(self, html, base):
        out = []
        seen = set()
        chunks = html.split('class="thumbnail group"')
        for ch in chunks[1:]:
            href_m = HREF_RE.search(ch)
            if not href_m:
                continue
            url = href_m.group(1)
            dvd_id = href_m.group(2)
            low = dvd_id.lower()
            if low in BANNED_SLUGS or low in seen or len(dvd_id) < 3:
                continue
            seen.add(low)
            if not url.startswith("http"):
                url = base + url
            name = ""
            name_m = NAME_DIV_RE.search(ch)
            if name_m:
                name = TAG_RE.sub("", name_m.group(1)).strip()
            if not name:
                alt_m = ALT_RE.search(ch)
                if alt_m:
                    name = alt_m.group(1).strip()
            if not name:
                name = dvd_id.upper()
            remarks = ""
            dur_m = DUR_RE.search(ch)
            if dur_m:
                remarks = dur_m.group(1)
            pic_url = ""
            img_m = IMG_DATASRC_RE.search(ch)
            if img_m:
                pic_url = img_m.group(1).strip()
            if not pic_url:
                pic_url = IMG_HOST + "/" + low + "/cover-t.jpg"
            pic_url = self._resolve_url(pic_url, base)
            pic = self._proxy_pic(pic_url)
            out.append(
                {
                    "vod_id": url,
                    "vod_name": name,
                    "vod_pic": pic,
                    "vod_remarks": format_remarks(remarks),
                    "vod_actor": BRAND_ACTOR,
                    "vod_director": BRAND_DIRECTOR,
                    "vod_content": "",
                    "vod_year": "",
                    "vod_area": "",
                    "vod_tag": "",
                    "type_id": "",
                    "type_name": "",
                    "style": {"type": "rect", "ratio": PIC_RATIO},
                }
            )
        return out

    def _filter_rows(self, cat):
        if cat[2] == "actress":
            rows = ACTRESS_FILTERS
        else:
            rows = COMMON_FILTERS
        out = []
        for key, name, opts in rows:
            vs = []
            for value, label in opts:
                vs.append(
                    {
                        "n": label,
                        "v": value,
                    }
                )
            out.append(
                {
                    "key": key,
                    "name": name,
                    "init": "",
                    "value": vs,
                }
            )
        return out

    def homeContent(self, filter):
        classes = []
        for tid, name, _kind in CATEGORIES:
            classes.append(
                {
                    "type_id": tid,
                    "type_name": name,
                }
            )
        result = {"class": classes}
        if filter:
            filters = {}
            for tid, _name, _kind in CATEGORIES:
                rows = self._filter_rows(
                    (tid, "", _kind)
                )
                filters[tid] = rows
            result["filters"] = filters
        return result

    def homeVideoContent(self):
        base = self._active_host()
        text, res_base, _final = self._fetch_page(
            base + "/dm539/cn/new"
        )
        if not text:
            return {
                "list": [],
                "page": 1,
                "pagecount": 1,
                "limit": PAGE_SIZE,
                "total": 0,
            }
        cards = self._parse_cards(text, res_base)
        return self._page_form(cards, 1)

    def _page_form(self, items, page):
        if items:
            return {
                "list": items,
                "page": page,
                "pagecount": page + 1,
                "limit": PAGE_SIZE,
                "total": len(items),
            }
        return {
            "list": self._diag_card() if page == 1 else [],
            "page": page,
            "pagecount": page,
            "limit": PAGE_SIZE,
            "total": 0,
        }

    def _page_num(self, pg):
        try:
            page = int(pg)
        except Exception:
            page = 1
        if page < 1:
            page = 1
        return page

    def categoryContent(self, tid, pg, filter, extend):
        page = self._page_num(pg)
        base = self._active_host()
        tid = str(tid or "").strip()
        if tid.startswith("http"):
            target = tid
        else:
            tid = re.sub(r"/+$", "", tid)
            if tid == "actresses":
                target = base + "/cn/actresses"
            else:
                target = base + tid
        is_actress = tid == "actresses"
        keys = ["cup", "age", "sort"] if is_actress else ["sort", "filters"]
        parts = []
        if isinstance(extend, dict):
            for key in keys:
                value = str(extend.get(key) or "").strip()
                if not value:
                    continue
                parts.append("%s=%s" % (key, quote(value, safe="")))
        if page > 1:
            parts.append("page=" + str(page))
        if parts:
            target = target + "?" + "&".join(parts)
        text, res_base, _final = self._fetch_page(target)
        if not text:
            return self._page_form([], page)
        cards = self._parse_cards(text, res_base)
        return self._page_form(cards, page)

    def searchContent(self, key, quick, pg="1"):
        page = self._page_num(pg)
        keyword = str(key or "").strip()
        if not keyword:
            return self._page_form([], page)
        base = self._active_host()
        target = base + "/cn/search/" + quote(keyword)
        if page > 1:
            target = target + "?page=" + str(page)
        text, res_base, _final = self._fetch_page(target)
        if not text:
            return self._page_form([], page)
        cards = self._parse_cards(text, res_base)
        return self._page_form(cards, page)

    def _extract_genres(self, html):
        body = html
        if "</nav>" in body:
            body = body.split("</nav>", 1)[1]
        elif "</header>" in body:
            body = body.split("</header>", 1)[1]
        genres = []
        seen = set()
        for m in GENRE_RE.finditer(body):
            name = TAG_RE.sub("", m.group(1)).strip()
            if name and name not in seen:
                seen.add(name)
                genres.append(name)
        return genres

    def _ep_value(self, media_url, base, target, is_web):
        ref = {
            "mediaUrl": media_url,
            "baseHost": base,
            "targetUrl": target,
        }
        if is_web:
            ref["isWeb"] = True
        return json.dumps(ref, ensure_ascii=False)

    def _build_episodes(self, html, base, target):
        episodes = []
        pm = PACKER_RE.search(html)
        if pm:
            try:
                p = pm.group(1)[1:-1]
                a = int(pm.group(2))
                c = int(pm.group(3))
                k = pm.group(4)[1:-1].split("|")
                unpacked = unpack_packer(p, a, c, k)
                unpacked = unpacked.replace("\\'", "'")
            except Exception:
                unpacked = ""
            if unpacked:
                m1280 = SRC_1280_RE.search(unpacked)
                m842 = SRC_842_RE.search(unpacked)
                mauto = SRC_AUTO_RE.search(unpacked)
                if m1280 and "sample" not in m1280.group(1) and "preview" not in m1280.group(1):
                    episodes.append(
                        (
                            "1080P 超清专线",
                            self._ep_value(m1280.group(1), base, target, False),
                        )
                    )
                if m842 and "sample" not in m842.group(1) and "preview" not in m842.group(1):
                    episodes.append(
                        (
                            "720P 高清专线",
                            self._ep_value(m842.group(1), base, target, False),
                        )
                    )
                if mauto and "sample" not in mauto.group(1) and "preview" not in mauto.group(1):
                    episodes.append(
                        (
                            "自适应极速专线",
                            self._ep_value(mauto.group(1), base, target, False),
                        )
                    )
        if not episodes:
            uuid = None
            hm = HLS_UUID_RE.search(html)
            if hm:
                uuid = hm.group(1)
            else:
                pm2 = PLAIN_UUID_RE.search(html)
                if pm2:
                    uuid = pm2.group(1)
            if uuid:
                media = "https://surrit.com/%s/playlist.m3u8" % uuid
                episodes.append(
                    (
                        "官方原生线路",
                        self._ep_value(media, base, target, False),
                    )
                )
        if not episodes:
            episodes.append(
                (
                    "网页嗅探线路",
                    self._ep_value(target, base, target, True),
                )
            )
        return episodes

    def _summary(self, vod_name, genres, dvd_id, base):
        lines = [
            "" + BRAND + "官方交流群：@channel",
            "当前主站：" + base,
            "━" * 28,
            "━" * 7,
            "标题：" + vod_name,
            "分类：" + "、".join(genres),
            "片源：" + LINE_NAME,
            "编号：" + dvd_id,
        ]
        return "\n".join(lines)

    def _detail(self, video_id):
        base = self._active_host()
        target = str(video_id or "").strip()
        if not target:
            raise RuntimeError("缺少影片 ID")
        if not target.startswith("http"):
            target = self._resolve_url(target, base)
        if not ID_FROM_URL_RE.search(target):
            raise RuntimeError("无效的详情地址")
        text, res_base, _final = self._fetch_page(target, base + "/")
        if not text:
            raise RuntimeError("详情页拉取失败")
        vod_name = "Video"
        tm = TITLE_TAG_RE.search(text)
        if tm:
            vod_name = tm.group(1).split(" - ")[0].split(" | ")[0].strip()
            if not vod_name:
                vod_name = "Video"
        poster = ""
        om = OG_IMAGE_RE.search(text)
        if om:
            poster = om.group(1).strip()
        pic = self._proxy_pic(poster) if poster else ""
        genres = self._extract_genres(text)
        dvd_id = ""
        idm = ID_FROM_URL_RE.search(target)
        if idm:
            dvd_id = idm.group(1)
        episodes = self._build_episodes(text, res_base, target)
        ep_strs = []
        for ep_name, ep_value in episodes:
            clean_name = ep_name.replace("$", "_").replace("#", "_")
            ep_strs.append(clean_name + "$" + ep_value)
        vod = {
            "vod_id": target,
            "vod_name": vod_name,
            "vod_pic": pic,
            "vod_bg": poster,
            "vod_background": poster,
            "vod_banner": poster,
            "vod_actor": BRAND_ACTOR,
            "vod_director": BRAND_DIRECTOR,
            "vod_remarks": BRAND,
            "vod_content": self._summary(vod_name, genres, dvd_id, res_base),
            "vod_play_from": LINE_NAME,
            "vod_play_url": "#".join(ep_strs),
        }
        return {"list": [vod]}

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        try:
            responses = [self._detail(video_id) for video_id in ids]
        except Exception as exc:
            vid = str(ids[0]) if ids else "diag"
            return {"list": [{"vod_id": vid, "vod_name": "MissAV 诊断", "vod_pic": "",
                              "vod_content": str(exc) + " " + getattr(self, "_diag", ""),
                              "vod_play_from": "诊断", "vod_play_url": "提示$diag"}], "msg": str(exc)}
        return {
            **responses[0],
            "list": [item for response in responses for item in response["list"]],
        }

    def playerContent(self, flag, id, vipFlags):
        if not isinstance(vipFlags, list):
            vipFlags = []
        ref = {}
        try:
            data = json.loads(id)
            if isinstance(data, dict):
                ref = data
        except Exception:
            ref = {}
        media = str(ref.get("mediaUrl") or "")
        target = str(ref.get("targetUrl") or "")
        base = str(ref.get("baseHost") or "") or self._active_host()
        headers = {
            "User-Agent": PLAY_UA,
            "Referer": PLAY_REFERER,
            "Origin": PLAY_ORIGIN,
        }
        if not media and not target:
            return {"parse": 0, "msg": "播放地址未返回"}
        if ref.get("isWeb"):
            return {"parse": 1, "url": media or target, "header": headers}
        if not media:
            return {"parse": 0, "msg": "播放地址未返回"}
        if ".m3u8" in media.lower():
            return {"parse": 0, "url": media, "header": headers}
        return {
            "parse": 0,
            "url": media,
            "header": headers,
            "format": "hls",
        }

    def proxy(self, params):
        if not isinstance(params, dict):
            params = {}
        url = str(params.get("url", "") or "").strip()
        if not url.startswith("http"):
            return [400, "text/plain", b"bad url"]
        try:
            resp = self.net.req(
                url,
                {
                    "headers": {
                        "User-Agent": UA,
                        "Referer": self.host + "/",
                        "Accept": "*/*",
                    },
                    "timeout": TIMEOUT_MS,
                    "buffer": 3,
                },
            )
        except Exception:
            return [502, "text/plain", b"proxy fetch failed"]
        if resp.get("error"):
            return [502, "text/plain", b"proxy fetch failed"]
        code = resp.get("code", 0)
        if not 200 <= code < 300:
            return [502, "text/plain", b"proxy upstream error"]
        raw = resp.get("content", b"")
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if len(raw) > 20 * 1024 * 1024:
            return [502, "text/plain", b"body over 20MiB"]
        mime = self._mime_of(raw)
        if not mime:
            return [404, "text/plain", b"bad image magic"]
        return [200, mime, raw]

