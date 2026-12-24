# LissAV FongMi 爬虫 v1.0.0（nl373，2026-12-01）

import re
import json
import base64
import urllib.parse
import gzip
import zlib
import html as html_lib

TIMEOUT_MS = 8000
PAGE_SIZE = 12
PROBE_TIMEOUT_MS = 5000
MAX_IMAGE_BYTES = 20 * 1024 * 1024

KNOWN_MIRRORS = [
    "https://madou8.pw",
    "https://lissav.sbs",
    "https://huangguo03.net",
    "https://lissav1.com"
]

_MINOR_TERMS = ("萝莉","幼女","少女","学生妹","校服","水手服","jk","未成年","儿童","小学生","中学生","高中生","初中生","校园","lolita","loli","teen","underage","child")
def _blocked_minor(text):
    low=str(text or "").lower()
    return any(x in low for x in _MINOR_TERMS)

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
            "params": opts.get("params"),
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




def format_remarks(brand="影视", meta=""):
    clean_meta = str(meta or "").strip()
    clean_meta = re.sub(r"[\r\n\t]+", " ", clean_meta).strip()
    if clean_meta:
        return "%s | %s" % (brand, clean_meta)
    return brand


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
        self.siteUrl = "https://madou8.pw"
        self.defaultHost = "https://madou8.pw"
        self.targetOrigin = "https://madou8.pw"
        self.cacheKey = "lissav_direct_auto_heal_host"
        self.tgGroup = "https://t.me/channel"
        self.brandActor = "TG群: @channel"
        self.brandDirector = "影视"
        self._ua = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36"
        self.options = {}
        self._home_cache = (0, [])
        self._pg1_ids = {}
        try:
            self._install_compat()
        except Exception:
            pass

    def init(self, extend=""):
        self._install_compat()
        if isinstance(extend, dict):
            self.options = extend
        elif extend:
            try:
                self.options = json.loads(extend)
            except Exception:
                self.options = {}
        host_opt = ""
        if isinstance(self.options, dict):
            host_opt = str(self.options.get("host") or "").strip().rstrip("/")
        if host_opt.startswith("http"):
            self.siteUrl = host_opt
            self.targetOrigin = host_opt
        else:
            return None

    def _fast_init_host(self):
        cached_host = self.local.get(self.cacheKey, "")
        if cached_host and str(cached_host).startswith("http"):
            cached_host = str(cached_host).strip().rstrip("/")
            probe = self._net_get(
                cached_host + "/status.html",
                timeout_ms=PROBE_TIMEOUT_MS
            )
            if 200 <= probe.get("code", 0) < 300:
                self.siteUrl = cached_host
                self.targetOrigin = cached_host
                return True
        self.siteUrl = self.defaultHost
        self.targetOrigin = self.defaultHost
        return False

    def _to_int(self, value, default=1):
        try:
            return int(value)
        except Exception:
            try:
                return int(str(value).strip())
            except Exception:
                return default

    def _net_get(self, target_url, referer="", timeout_ms=TIMEOUT_MS):
        if not target_url:
            return {
                "code": 0,
                "text": "",
                "bytes": b"",
                "err": "",
                "final_url": ""
            }
        headers = {
            "User-Agent": self._ua,
            "Referer": referer if referer else (self.siteUrl + "/"),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive"
        }
        try:
            resp = self.net.req(
                target_url,
                {
                    "headers": headers,
                    "timeout": timeout_ms,
                    "buffer": 3
                }
            )
        except Exception as e:
            return {
                "code": -1,
                "text": "",
                "bytes": b"",
                "err": str(e),
                "final_url": target_url
            }
        if resp.get("error"):
            return {
                "code": -1,
                "text": "",
                "bytes": b"",
                "err": str(resp.get("error")),
                "final_url": target_url
            }
        code = resp.get("code", 0)
        raw = resp.get("content", b"")
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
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
            "final_url": target_url
        }

    def _refresh_site_url_from_mirrors(self):
        candidates = []
        cached_host = self.local.get(self.cacheKey, "")
        if cached_host and str(cached_host).startswith("http"):
            cached_host = str(cached_host).strip().rstrip("/")
            if cached_host not in candidates:
                candidates.append(cached_host)
        for host in KNOWN_MIRRORS:
            if host not in candidates:
                candidates.append(host)
        if not candidates:
            self.siteUrl = self.defaultHost
            self.targetOrigin = self.defaultHost
            return False
        idx = self._to_int(self.local.get(self.cacheKey + "_idx", "0"), 0)
        host = candidates[idx % len(candidates)]
        self.local.set(
            self.cacheKey + "_idx",
            str((idx + 1) % len(candidates))
        )
        probe = self._net_get(
            host + "/status.html",
            timeout_ms=PROBE_TIMEOUT_MS
        )
        if 200 <= probe.get("code", 0) < 300:
            self.siteUrl = host
            self.targetOrigin = host
            self.local.set(self.cacheKey, host)
            return True
        self.siteUrl = self.defaultHost
        self.targetOrigin = self.defaultHost
        return False

    def _fetch(self, target_url, referer=""):
        if not target_url:
            return {
                "code": 0,
                "text": "",
                "bytes": b"",
                "err": "",
                "final_url": ""
            }
        if target_url.startswith("//"):
            target_url = "https:" + target_url
        elif target_url.startswith("/"):
            target_url = self.siteUrl + target_url
        res = self._net_get(target_url, referer=referer)
        code = res.get("code", 0)
        if code == -1 or code in (502, 503):
            old_host = urllib.parse.urlparse(self.siteUrl).netloc
            if self._refresh_site_url_from_mirrors():
                new_host = urllib.parse.urlparse(self.siteUrl).netloc
                if new_host and new_host != old_host:
                    target_url = target_url.replace(old_host, new_host)
                    res = self._net_get(target_url, referer=referer)
        return res

    def isVideoFormat(self, url):
        if not url:
            return False
        low = url.lower()
        if any(
            bad in low for bad in (
                "preview.mp4",
                "sample.mp4",
                "trailer.mp4",
                "player.centercdn.top"
            )
        ):
            return False
        return any(
            k in low for k in (
                ".m3u8",
                ".mp4",
                ".flv",
                ".mkv",
                ".avi",
                ".ts",
                ".mpd",
                ".jpeg",
                "video.jpeg",
                "index.png"
            )
        )

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        result = {
            "class": [
                {
                    "type_name": "🔥 今日热门",
                    "type_id": "/asian/zh-CN/videos/hot/today"
                },
                {
                    "type_name": "✨ 最近更新",
                    "type_id": "/asian/zh-CN/videos/recent"
                },
                {
                    "type_name": "🆕 新作上市",
                    "type_id": "/asian/zh-CN/videos/new-releases"
                },
                {
                    "type_name": "📱 无码流出",
                    "type_id": "/asian/zh-CN/videos/tag/无码流出"
                },
                {
                    "type_name": "🀄 中文字幕",
                    "type_id": "/asian/zh-CN/videos/tag/中文字幕"
                },
                {
                    "type_name": "巨乳",
                    "type_id": "/asian/zh-CN/videos/tag/巨乳"
                },
                {
                    "type_name": "人妻",
                    "type_id": "/asian/zh-CN/videos/tag/人妻"
                },
                {
                    "type_name": "熟女",
                    "type_id": "/asian/zh-CN/videos/tag/熟女"
                },
                {
                    "type_name": "丝袜",
                    "type_id": "/asian/zh-CN/videos/tag/丝袜"
                },
                {"type_name": "🇯🇵 日本精选", "type_id": "/asian/zh-CN/videos/genre/日本"},
                {"type_name": "🏆 本周热门", "type_id": "/asian/zh-CN/videos/hot/week"},
                {"type_name": "👑 本月热门", "type_id": "/asian/zh-CN/videos/hot/month"},
                {"type_name": "💎 4K专区", "type_id": "/asian/zh-CN/videos/genre/4K"},
                {"type_name": "素人", "type_id": "/asian/zh-CN/videos/genre/素人"},
                {"type_name": "剧情", "type_id": "/asian/zh-CN/videos/genre/剧情"},
                {"type_name": "中出", "type_id": "/asian/zh-CN/videos/genre/中出"}
            ]
        }
        result["list"] = self.homeVideoContent().get("list", [])
        if filter:
            result["filters"] = {}
        return result

    def homeVideoContent(self):
        try:
            self._install_compat()
        except Exception:
            pass
        now = _time.time()
        if self._home_cache[1] and now - self._home_cache[0] < 90:
            return {"list": list(self._home_cache[1])}
        try:
            result = self.categoryContent("/asian/zh-CN/videos/hot/today", "1", False, {})
            cards = [c for c in result.get("list", []) if c.get("vod_id") != "diag"]
        except Exception:
            cards = []
        if cards:
            self._home_cache = (now, list(cards))
            return {"list": cards}
        return {"list": [{"vod_id": "diag", "vod_name": "LissAV诊断", "vod_pic": "", "vod_remarks": "列表拉取失败，检查网络或稍后刷新"}]}

    def _pick_image(self, block):
        patterns = [
            r'src=["\']([^"\']+)["\']',
            r'data-src=["\']([^"\']+)["\']',
            r'data-original=["\']([^"\']+)["\']'
        ]
        for pat in patterns:
            found = re.search(pat, block, re.I)
            if not found:
                continue
            cand = found.group(1).strip()
            cand_low = cand.lower()
            if cand_low.endswith(".svg") or "data:image" in cand_low:
                continue
            if any(
                bad in cand_low for bad in (
                    "9527",
                    "banner",
                    "notice",
                    "ad_"
                )
            ):
                continue
            return cand
        return ""

    def _pick_title(self, block):
        found = re.search(r'(?:title|alt)=["\']([^"\']+)["\']', block, re.I)
        if found:
            return found.group(1).strip()
        clean_text = re.sub(r"<[^>]+>", "", block).strip()
        if clean_text:
            return clean_text.split("\n")[0].strip()
        return ""

    def _pick_duration(self, html_text, start):
        window = html_text[start:start + 1200]
        cut = window.find("streamit-video-card rounded-3")
        if cut >= 0:
            window = window[:cut]
        found = re.search(r"(\d{1,2}:\d{2}(?::\d{2})?)", window)
        if found:
            return found.group(1)
        return ""

    def _parse_vod_list(self, html_text):
        cards = []
        seen_cid = set()
        pattern = re.compile(
            r'<a[^>]+href=["\'](/[^"\']*/video/cid/([^"\'/?#]+))["\'][^>]*>([\s\S]*?)</a>',
            re.I
        )
        for match in pattern.finditer(html_text):
            href = match.group(1)
            cid = match.group(2)
            block = match.group(3)
            cid_clean = cid.strip().lower()
            if not cid_clean or cid_clean in seen_cid:
                continue
            block_low = block.lower()
            if any(
                bad in block_low for bad in (
                    "9527.men",
                    "9527",
                    "迁移至",
                    "迁往",
                    "迁至",
                    "新网址",
                    "地址发布",
                    "永久回家"
                )
            ):
                continue
            img_src = self._pick_image(block)
            if not img_src:
                continue
            title = self._pick_title(block)
            if not title:
                continue
            title_low = title.lower()
            if any(
                bad in title_low for bad in (
                    "9527",
                    "迁移",
                    "新网址",
                    "导航",
                    "地址发布"
                )
            ):
                continue
            seen_cid.add(cid_clean)
            duration = self._pick_duration(html_text, match.end())
            if img_src.startswith("//"):
                img_src = "https:" + img_src
            elif img_src.startswith("/"):
                img_src = self.siteUrl + img_src
            payload = {
                "url": href.strip(),
                "title": html_lib.unescape(title)
            }
            encoded = base64.urlsafe_b64encode(
                json.dumps(payload).encode("utf-8")
            ).decode("utf-8")
            cards.append(
                {
                    "vod_id": "pkg_" + encoded,
                    "vod_name": html_lib.unescape(title),
                    "vod_pic": self.proxyUrl(
                        {
                            "type": "img",
                            "url": img_src
                        }
                    ),
                    "vod_remarks": format_remarks("影视", duration),
                    "style": {
                        "type": "rect",
                        "ratio": 1.49
                    }
                }
            )
        return cards

    def _pagecount_from_html(self, html_text, pg, card_count):
        pages = re.findall(r"/page/(\d+)", html_text)
        best = 0
        for item in pages:
            try:
                num = int(item)
            except Exception:
                continue
            if num == 99999:
                continue
            if num > best:
                best = num
        if best >= pg:
            return best
        if card_count >= PAGE_SIZE:
            return pg + 1
        return pg

    def _list_result(self, cards, pg, html_text):
        cards = [c for c in (cards or []) if not _blocked_minor(c.get("vod_name"))]
        pg = self._to_int(pg, 1)
        if pg < 1:
            pg = 1
        if not cards:
            return {
                "list": ([{"vod_id": "diag", "vod_name": "LissAV诊断", "vod_pic": "", "vod_remarks": "列表为空，检查网络或稍后刷新"}] if pg == 1 else []),
                "page": pg,
                "pagecount": pg,
                "limit": PAGE_SIZE,
                "total": 0
            }
        pagecount = self._pagecount_from_html(html_text, pg, len(cards))
        return {
            "list": cards,
            "page": pg,
            "pagecount": pagecount,
            "limit": PAGE_SIZE,
            "total": len(cards)
        }

    def categoryContent(self, tid, pg, filter, extend):
        try:
            self._install_compat()
        except Exception:
            pass
        page_num = self._to_int(pg, 1)
        if page_num < 1:
            page_num = 1
        path = str(tid).strip()
        raw_url = "%s/page/%d" % (path, page_num)
        req_url = urllib.parse.quote(raw_url, safe="/?=&:%")
        res = self._fetch(req_url, referer=self.siteUrl + "/asian/zh-CN")
        cards = self._parse_vod_list(res.get("text", ""))
        if page_num == 1 and cards:
            self._pg1_ids[str(tid)] = {c.get("vod_id") for c in cards}
        elif page_num > 1 and cards:
            pg1 = self._pg1_ids.get(str(tid))
            if pg1 and {c.get("vod_id") for c in cards} == pg1:
                res = self._fetch(req_url, referer=self.siteUrl + "/asian/zh-CN")
                cards2 = self._parse_vod_list(res.get("text", ""))
                if cards2 and {c.get("vod_id") for c in cards2} != pg1:
                    cards = cards2
        return self._list_result(cards, page_num, res.get("text", ""))

    def searchContent(self, key, quick, pg="1"):
        try:
            self._install_compat()
        except Exception:
            pass
        page_num = self._to_int(pg, 1)
        if page_num < 1:
            page_num = 1
        if _blocked_minor(key):
            return {"list": [], "page": page_num, "pagecount": page_num, "limit": PAGE_SIZE, "total": 0}
        if not key or not str(key).strip():
            return {
                "list": [],
                "page": page_num,
                "pagecount": 1,
                "limit": PAGE_SIZE,
                "total": 0
            }
        encoded_key = urllib.parse.quote(str(key).strip(), safe="")
        search_path = "/asian/zh-CN/videos/search/%s/page/%d" % (
            encoded_key,
            page_num
        )
        res = self._fetch(search_path, referer=self.siteUrl + "/asian/zh-CN")
        cards = self._parse_vod_list(res.get("text", ""))
        return self._list_result(cards, page_num, res.get("text", ""))

    def _clean_episode_name(self, name):
        clean = str(name or "").strip()
        clean = re.sub(r"[\r\n\t]+", " ", clean).strip()
        clean = clean.replace("$", "").replace("#", "")
        clean = re.sub(r"\s+", " ", clean).strip()
        return clean

    def _pick_detail_title(self, html_text):
        found = re.search(
            r'["\']name["\']\s*:\s*["\']([^"\']+)["\']',
            html_text
        )
        if found:
            cand = found.group(1).strip()
            if cand and cand != "VideoObject":
                return html_lib.unescape(cand)
        h1_found = re.search(r"<h1[^>]*>([\s\S]*?)</h1>", html_text, re.I)
        if h1_found:
            clean_h1 = re.sub(r"<[^>]+>", "", h1_found.group(1)).strip()
            if clean_h1:
                return html_lib.unescape(clean_h1)
        title_found = re.search(r"<title>([^<]+)</title>", html_text, re.I)
        if title_found:
            raw_title = html_lib.unescape(title_found.group(1).strip())
            for brand in (
                "麻豆视频 | ",
                "- LissAV",
                "| LissAV",
                "LissAV"
            ):
                raw_title = raw_title.replace(brand, "")
            return raw_title.strip(" -|_")
        return ""

    def _pick_detail_pic(self, html_text):
        found = re.search(r'poster:\s*["\']([^"\']+)["\']', html_text)
        if not found:
            found = re.search(
                r'property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
                html_text,
                re.I
            )
        if not found:
            return ""
        cand = found.group(1).strip()
        if not cand:
            return ""
        if any(
            bad in cand.lower() for bad in (
                "9527",
                "banner",
                "notice"
            )
        ):
            return ""
        return cand

    def _pick_video_uid(self, html_text):
        found = re.search(
            r'var\s+videoUid\s*=\s*["\']([a-zA-Z0-9_-]+)["\']',
            html_text
        )
        if not found:
            found = re.search(
                r'["\']videoUid["\']\s*:\s*["\']([a-zA-Z0-9_-]+)["\']',
                html_text
            )
        if found:
            return found.group(1).strip()
        return ""

    def _pick_stream_api(self, html_text):
        found = re.search(
            r'var\s+streamApi\s*=\s*["\']([^"\']+)["\']',
            html_text
        )
        if found:
            return found.group(1).strip()
        return "/asian/zh-CN/api/video/stream"

    def _pick_synopsis(self, html_text):
        found = re.search(
            r'<meta\s+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
            html_text,
            re.I
        )
        if not found:
            found = re.search(
                r'<meta\s+content=["\']([^"\']+)["\'][^>]+name=["\']description["\']',
                html_text,
                re.I
            )
        if not found:
            return ""
        text = html_lib.unescape(found.group(1).strip())
        text = re.sub(r"[\r\n\t]+", " ", text).strip()
        text = re.sub(r"导演\s*[：:]\s*", "", text)
        text = text.replace("导演", "")
        text = re.sub(r"\s+", " ", text).strip()
        return text

    def _pick_genres(self, html_text):
        names = []
        for found in re.finditer(
            r'/videos/genre/[^"\']+["\'][^>]*>([^<]{1,30})<',
            html_text
        ):
            name = html_lib.unescape(found.group(1).strip())
            if name and name not in names:
                names.append(name)
        return names

    def _pick_recommendations(self, html_text):
        recs = []
        start = html_text.find('data-streamit-rec-tab-panel="video"')
        if start < 0:
            return recs
        end = html_text.find(
            'data-streamit-rec-tab-panel="playlist"',
            start
        )
        if end < 0:
            panel = html_text[start:]
        else:
            panel = html_text[start:end]
        seen = set()
        pattern = re.compile(
            r'<a[^>]+href=["\'](/[^"\']*/video/cid/([^"\'/?#]+))["\'][^>]*>([\s\S]*?)</a>',
            re.I
        )
        for match in pattern.finditer(panel):
            href = match.group(1)
            cid = match.group(2)
            block = match.group(3)
            cid_clean = cid.strip().lower()
            if not cid_clean or cid_clean in seen:
                continue
            title = self._pick_title(block)
            if not title:
                title = cid.strip()
            seen.add(cid_clean)
            recs.append((href.strip(), title))
        return recs

    def _structured_body(self, title, genres, video_uid, recs):
        lines = []
        lines.append("标题：" + title)
        if genres:
            lines.append("分类：" + "、".join(genres[:6]))
        lines.append("片源：影视")
        lines.append("编号：" + str(video_uid))
        if recs:
            rec_names = []
            for rec_path, rec_title in recs[:6]:
                rec_names.append(self._clean_episode_name(rec_title))
            rec_names = [name for name in rec_names if name]
            if rec_names:
                lines.append("相关推荐：" + "、".join(rec_names))
        return "\n".join(lines)

    def _detail(self, video_id):
        raw_id = str(video_id)
        target_path = ""
        cached_title = ""
        if raw_id.startswith("pkg_"):
            try:
                b64_str = raw_id[4:]
                pad = len(b64_str) % 4
                if pad:
                    b64_str += "=" * (4 - pad)
                pkg = json.loads(
                    base64.urlsafe_b64decode(b64_str.encode("utf-8")).decode("utf-8")
                )
                target_path = pkg.get("url", "")
                cached_title = pkg.get("title", "")
            except Exception:
                target_path = raw_id
        else:
            target_path = raw_id.strip()
        if not target_path.startswith("/"):
            if not target_path.startswith("http"):
                raise RuntimeError("invalid vod_id: %s" % raw_id)
        res = self._fetch(target_path, referer=self.siteUrl + "/asian/zh-CN")
        html_text = res.get("text", "")
        if res.get("code", 0) != 200 or not html_text:
            raise RuntimeError("detail fetch failed: HTTP %s" % res.get("code", 0))
        vod_name = cached_title
        if not vod_name:
            vod_name = self._pick_detail_title(html_text)
        if not vod_name:
            vod_name = "日本精选视频"
        vod_pic = self._pick_detail_pic(html_text)
        video_uid = self._pick_video_uid(html_text)
        if not video_uid:
            raise RuntimeError("videoUid not found for %s" % target_path)
        stream_api = self._pick_stream_api(html_text)
        synopsis = self._pick_synopsis(html_text)
        genres = self._pick_genres(html_text)
        recs = self._pick_recommendations(html_text)
        play_token = "%s@@%s@@%s" % (video_uid, stream_api, target_path)
        _lines = []
        try:
            _lines = self._stream_playlist(video_uid, stream_api, target_path)
        except Exception:
            _lines = []
        _count = max(1, len(_lines))
        line_names = []
        episodes = []
        for _idx in range(_count):
            _q = ""
            if _idx < len(_lines):
                _m = re.search(r"(1080p|720p|480p|360p|4k)", _lines[_idx], re.I)
                if _m:
                    _q = _m.group(1).upper()
            line_names.append(("LissAV专线%d" % (_idx + 1)) + (("·" + _q) if _q else ""))
            episodes.append("第1集$%s@@%d" % (play_token, _idx))
        if synopsis:
            body_text = synopsis
        else:
            body_text = self._structured_body(
                vod_name,
                genres,
                video_uid,
                recs
            )
        brand_lines = [
            "影视官方交流群：@channel",
            "当前主站：" + self.siteUrl,
            "━" * 28,
            "━" * 7
        ]
        full_desc = "\n".join(brand_lines)
        if body_text:
            full_desc = full_desc + "\n" + body_text
        escaped_desc = full_desc.replace("&", "&amp;")
        escaped_desc = escaped_desc.replace("<", "&lt;")
        escaped_desc = escaped_desc.replace(">", "&gt;")
        pic_proxy = ""
        if vod_pic:
            pic_proxy = self.proxyUrl(
                {
                    "type": "img",
                    "url": vod_pic
                }
            )
        return {
            "list": [
                {
                    "vod_id": raw_id,
                    "vod_name": html_lib.unescape(vod_name),
                    "vod_pic": pic_proxy,
                    "vod_bg": vod_pic,
                    "vod_background": vod_pic,
                    "vod_banner": vod_pic,
                    "vod_actor": self.brandActor,
                    "vod_director": self.brandDirector,
                    "vod_remarks": format_remarks("影视", "正片"),
                    "vod_content": escaped_desc,
                    "vod_play_from": "$$$".join(line_names),
                    "vod_play_url": "$$$".join(episodes)
                }
            ]
        }

    def detailContent(self, ids):
        if not ids:
            return {"list": []}
        try:
            responses = [self._detail(video_id) for video_id in ids]
        except Exception as e:
            return {
                "list": [],
                "msg": str(e)
            }
        merged = []
        for response in responses:
            for item in response["list"]:
                merged.append(item)
        result = dict(responses[0])
        result["list"] = merged
        return result

    def _stream_playlist(self, video_uid, stream_api, referer_path):
        dispatch_url = "%s%s" % (self.siteUrl, stream_api)
        headers = {
            "User-Agent": self._ua,
            "Referer": self.siteUrl + referer_path,
            "Accept": "application/json, text/plain, */*",
            "X-Requested-With": "XMLHttpRequest",
            "Connection": "keep-alive"
        }
        for attempt in range(2):
            try:
                _sep = "&" if "?" in dispatch_url else "?"
                data = self.net.json(
                    dispatch_url + _sep + "video_uid=" + urllib.parse.quote(str(video_uid)),
                    {
                        "headers": headers,
                        "timeout": TIMEOUT_MS
                    }
                )
            except Exception:
                if attempt == 0:
                    continue
                return []
            if not isinstance(data, dict):
                return []
            playlist = data.get("playlist", [])
            if not isinstance(playlist, list):
                return []
            cand_lines = []
            all_lines = []
            for item in playlist:
                if not isinstance(item, dict):
                    continue
                stream_url = html_lib.unescape(str(item.get("url") or "").strip())
                if not stream_url or not stream_url.startswith("http"):
                    continue
                low = stream_url.lower()
                if stream_url not in all_lines:
                    all_lines.append(stream_url)
                if ".enc" in low:
                    continue
                if "player.centercdn.top" in low:
                    continue
                if "vcsocdp" in low:
                    continue
                cand_lines.append(stream_url)
            if not cand_lines:
                if all_lines:
                    return all_lines
                if attempt == 0:
                    continue
                return []
            tier_one = []
            tier_two = []
            for stream_url in cand_lines:
                low = stream_url.lower()
                if "vcsheaye" in low:
                    tier_one.append(stream_url)
                elif "vcmarrycdn" in low:
                    tier_one.append(stream_url)
                elif "720p" in low:
                    tier_one.append(stream_url)
                elif "1080p" in low:
                    tier_one.append(stream_url)
                else:
                    tier_two.append(stream_url)
            return tier_one + tier_two
        return []

    def playerContent(self, flag, id, vipFlags):
        del flag, vipFlags
        raw_id = html_lib.unescape(str(id).strip())
        headers = {
            "User-Agent": self._ua,
            "Referer": self.targetOrigin + "/",
            "Origin": self.targetOrigin
        }
        target_stream_url = ""
        if "@@@" in raw_id:
            parts = raw_id.split("@@@", 1)
            target_path = parts[0]
            res = self._fetch(target_path, referer=self.siteUrl + "/asian/zh-CN")
            html_text = res.get("text", "")
            video_uid = self._pick_video_uid(html_text)
            stream_api = self._pick_stream_api(html_text)
            if video_uid:
                lines = self._stream_playlist(video_uid, stream_api, target_path)
                if lines:
                    target_stream_url = lines[0]
        elif "@@" in raw_id:
            parts = raw_id.split("@@")
            video_uid = parts[0]
            if len(parts) > 1:
                stream_api = parts[1]
            else:
                stream_api = "/asian/zh-CN/api/video/stream"
            if len(parts) > 2:
                target_path = parts[2]
            else:
                target_path = ""
            line_idx = 0
            if len(parts) > 3 and parts[3].isdigit():
                line_idx = int(parts[3])
            if video_uid:
                lines = self._stream_playlist(video_uid, stream_api, target_path)
                if lines:
                    if line_idx < len(lines):
                        target_stream_url = lines[line_idx]
                    else:
                        target_stream_url = lines[0]
        else:
            if raw_id.startswith("http"):
                target_stream_url = raw_id
        if not target_stream_url:
            return {
                "parse": 0,
                "url": "",
                "header": headers,
                "msg": "未取到播放地址"
            }
        result = {
            "parse": 0,
            "url": target_stream_url,
            "header": headers
        }
        if ".m3u8" not in target_stream_url.lower():
            result["format"] = "hls"
        return result

    def _image_mime(self, raw):
        if raw.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        if raw.startswith(b"\x89PNG"):
            return "image/png"
        if raw.startswith(b"GIF87a") or raw.startswith(b"GIF89a"):
            return "image/gif"
        if len(raw) >= 12:
            if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
                return "image/webp"
        return ""

    def proxy(self, params):
        if not isinstance(params, dict):
            return [404, "text/plain", b"Proxy not configured"]
        if params.get("type") != "img":
            return [404, "text/plain", b"Proxy not configured"]
        target_url = str(params.get("url") or "").strip()
        if not target_url:
            return [404, "text/plain", b"Proxy not configured"]
        headers = {
            "User-Agent": self._ua,
            "Referer": self.siteUrl + "/",
            "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
            "Connection": "keep-alive"
        }
        try:
            resp = self.net.req(
                target_url,
                {
                    "headers": headers,
                    "timeout": TIMEOUT_MS,
                    "buffer": 3
                }
            )
        except Exception:
            return [502, "text/plain", b"upstream fetch failed"]
        if resp.get("error"):
            return [502, "text/plain", b"upstream fetch failed"]
        code = resp.get("code", 0)
        raw = resp.get("content", b"")
        if isinstance(raw, str):
            raw = raw.encode("utf-8")
        if not 200 <= code < 300:
            return [502, "text/plain", b"upstream fetch failed"]
        if len(raw) > MAX_IMAGE_BYTES:
            return [502, "text/plain", b"image too large"]
        mime = self._image_mime(raw)
        if not mime:
            return [502, "text/plain", b"not an image"]
        return [200, mime, raw]

    def action(self, action):
        if action == "toast":
            return {"msg": "当前有效主站: %s" % self.siteUrl}
        return {"msg": "ok"}

    def liveContent(self, url=""):
        return ""

    def destroy(self):
        self.options = {}

