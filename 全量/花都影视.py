import base64
import gzip
import html
import json
import random
import re
import string
import threading
import time
import urllib.parse
import urllib.request

try:
    import requests
except Exception:
    requests = None

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

_MEDIA_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
_MOBILE_SUFFIXES = [
    "hdys05.com", "hdys04.com", "hdys03.com",
    "huaduyy.com", "huaduyy.net", "huaduyy.org",
    "hdys0.com", "hdys1.com", "hdys2.com",
    "huaduzy.vip", "huaduzy.me", "huaduzy.cc",
    "huadudm.com", "huadudm.net", "huadudm.org",
    "hdys00.com", "hdys01.com", "hdys02.com",
]
_TELECOM_SUFFIXES = [
    "hdzy.org", "hdzy.net", "hdzy.me",
    "huaduys.org", "huaduys.me", "huaduys.cc",
    "huaduzy.com", "huaduzy.net", "huaduzy.org",
    "huadutx.com", "huadutx.net", "huadutx.org",
    "huaduziyuan.com", "huaduziyuan.net", "huaduziyuan.org",
    "hdys.net", "hdys3.com", "hdys4.com",
]
_OVERSEAS_SUFFIXES = ["huaduys.com", "huaduys.net", "huaduys.vip"]
_PUBLISH_HOSTS = [
    "https://abc.hdfby.com",
    "https://b.hdfby.com",
    "https://b.hdfby.net",
    "https://b.hdfby.org",
]
_KNOWN_HOSTS = ["https://hd28.huadutx.com", "https://rb.huaduys.org"]
_CLASSES = [
    (1, "最新中文字幕"), (2, "最新无字幕"), (3, "最新国产"), (4, "最新欧美"),
    (5, "最新动漫"), (6, "最新中字有码"), (7, "最新骑兵有码"), (8, "最新中字无码"),
    (9, "最新步兵无码"), (10, "最新国产精品"), (11, "最新国产传媒"), (12, "最新欧美中字"),
    (13, "最新糖心Vlog"), (14, "最新中字里番"), (15, "最新3D动漫"), (16, "最新AI短剧"),
]
_PINYIN = {
    1: "zhongwenzimu", 2: "wuzimu", 3: "guochan", 4: "oumei", 5: "dongman",
    6: "zhongziyouma", 7: "qibingyouma", 8: "zhongziwuma", 9: "bubingwuma",
    10: "guochanjingpin", 11: "guochanchuanmei", 12: "oumeizhongzi",
    13: "tangxinVlog", 14: "zhongzilifan", 15: "3Ddongman", 16: "AIduanju",
}
_SESSION = requests.Session() if requests else None
if _SESSION is not None:
    try:
        from requests.adapters import HTTPAdapter
        _SESSION.mount("https://", HTTPAdapter(pool_connections=8, pool_maxsize=16, max_retries=0))
        _SESSION.mount("http://", HTTPAdapter(pool_connections=8, pool_maxsize=16, max_retries=0))
    except Exception:
        pass
_STATE = {"host": "", "host_at": 0.0, "suffixes": None, "suffix_at": 0.0}
_LOCK = threading.Lock()
_PLAY_CACHE = {}
_DETAIL_CACHE = {}


def _clean(s, limit=0):
    t = html.unescape(str(s or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    t = re.sub(r"[\s\u00a0]+", " ", t).strip()
    return t[:limit] if limit > 0 else t


def _prefix():
    return "".join(random.choice(string.ascii_lowercase + string.digits) for _ in range(4))


def _daily_prefix():
    bj = time.gmtime(time.time() + 8 * 3600)
    seed = bj.tm_year * 10000 + bj.tm_mon * 100 + bj.tm_mday
    state = [seed & 0xFFFFFFFF]

    def rnd():
        state[0] = (state[0] + 0x6D2B79F5) & 0xFFFFFFFF
        t = state[0]
        t = ((t ^ (t >> 15)) * (t | 1)) & 0xFFFFFFFF
        t ^= (t + (((t ^ (t >> 7)) * (t | 61)) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return ((t ^ (t >> 14)) & 0xFFFFFFFF) / 4294967296.0

    chars = "abcdefghijklmnopqrstuvwxyz0123456789"
    length = 3 + int(rnd() * 4)
    return "".join(chars[int(rnd() * len(chars))] for _ in range(length))


def _raw_get(url, referer="", timeout=(3, 8)):
    headers = {
        "User-Agent": _UA,
        "Accept": "text/html,application/xhtml+xml,application/json,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Accept-Encoding": "gzip, deflate",
    }
    if referer:
        headers["Referer"] = referer
    if _SESSION is not None:
        r = _SESSION.get(url, headers=headers, timeout=timeout, verify=False)
        return r.status_code, r.content or b""
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout[1]) as resp:
        data = resp.read()
        if data[:2] == b"\x1f\x8b":
            try:
                data = gzip.decompress(data)
            except Exception:
                pass
        return resp.status, data


def _get_text(url, referer="", timeout=(3, 8)):
    code, data = _raw_get(url, referer, timeout)
    if code != 200 or not data:
        raise ValueError("http %s" % code)
    return html.unescape(data.decode("utf-8", "replace"))


def _cards(text):
    items = []
    seen = set()
    for m in re.finditer(r'<a[^>]*href="/voddetail(\d+)\.html"[^>]*>([\s\S]*?)</a>', text):
        vid = m.group(1)
        if vid in seen:
            continue
        chunk = m.group(0)
        pm = re.search(r'data-original="([^"]+)"', chunk) or re.search(r'<img[^>]+src="(https?://[^"]+)"', chunk)
        if not pm:
            continue
        pic = pm.group(1)
        if not pic.startswith("http") or "/hdys/img/" in pic:
            continue
        tm = re.search(r'alt="([^"]*)"', chunk) or re.search(r'title="([^"]*)"', chunk)
        title = _clean(tm.group(1), 240) if tm else vid
        dur = ""
        dm = re.search(r'pic-tag-b[^>]*>([\s\S]*?)</span>', chunk)
        if dm:
            dur = _clean(dm.group(1), 32)
        tag = ""
        gm = re.search(r'pic-tag-t[^>]*>([\s\S]*?)</span>', chunk)
        if gm:
            tag = _clean(gm.group(1), 32)
        seen.add(vid)
        items.append({
            "vod_id": "vod/" + vid,
            "vod_name": title or vid,
            "vod_pic": pic,
            "vod_remarks": dur or tag,
            "style": {"type": "rect", "ratio": 1.49},
            "vod_tag": "video",
        })
    return items


def _last_page(text, kind):
    if kind == "search":
        vals = [int(x) for x in re.findall(r'/vodsearch/[^"]*----------(\d+)---\.html', text)]
    else:
        vals = [int(x) for x in re.findall(r'/vodshow/[a-zA-Z0-9]+--------(\d+)---\.html', text)]
    vals = [v for v in vals if v > 0]
    return max(vals) if vals else 0


def _publish_suffixes():
    now = time.time()
    if _STATE["suffixes"] and now - _STATE["suffix_at"] < 1800:
        return _STATE["suffixes"]
    mobile, telecom, overseas = [], [], []
    for pub in _PUBLISH_HOSTS:
        try:
            text = _get_text(pub + "/js/config.js", timeout=(2, 5))
        except Exception:
            continue
        section = ""
        for line in text.splitlines():
            if "移动线路" in line:
                section = "mobile"
            elif "电信线路" in line:
                section = "telecom"
            elif "海外专线" in line:
                section = "overseas"
            m = re.search(r'window\.line_\d+\s*=\s*"https://" \+ p \+ "\.([^"]+)"', line)
            if m:
                target = {"mobile": mobile, "telecom": telecom, "overseas": overseas}.get(section)
                if target is not None and m.group(1) not in target:
                    target.append(m.group(1))
        if mobile:
            break
    result = (mobile or list(_MOBILE_SUFFIXES), telecom or list(_TELECOM_SUFFIXES),
              overseas or list(_OVERSEAS_SUFFIXES))
    _STATE["suffixes"] = result
    _STATE["suffix_at"] = now
    return result


def _candidates():
    mobile, telecom, overseas = _publish_suffixes()
    daily = _daily_prefix()
    hosts = []
    for suf in mobile:
        hosts.append("https://%s.%s" % (daily, suf))
    for suf in mobile:
        hosts.append("https://%s.%s" % (_prefix(), suf))
    hosts.extend(_KNOWN_HOSTS)
    for suf in telecom:
        hosts.append("https://%s.%s" % (daily, suf))
    for suf in overseas:
        hosts.append("https://%s.%s" % (daily, suf))
    out = []
    for h in hosts:
        if h not in out:
            out.append(h)
    return out


def _probe(host):
    try:
        headers = {"User-Agent": _UA, "Accept-Encoding": "gzip, deflate",
                   "Range": "bytes=0-65535"}
        if _SESSION is not None:
            r = _SESSION.get(host + "/vodshow/1-----------.html", headers=headers,
                             timeout=(2, 4), verify=False, stream=True)
            data = b""
            for chunk in r.iter_content(16384):
                data += chunk
                if len(data) >= 65536:
                    break
            r.close()
            if r.status_code not in (200, 206):
                return False
            text = html.unescape(data.decode("utf-8", "replace"))
        else:
            text = _get_text(host + "/vodshow/1-----------.html", timeout=(2, 4))
    except Exception:
        return False
    return "voddetail" in text and "cover-photo" in text


class Spider(BaseSpider):
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.host = _STATE["host"] or ""
        self._ext_host = ""

    def getName(self):
        return "花都影视"

    def init(self, extend=""):
        ext = str(extend or "").strip().rstrip("/")
        if ext.startswith("http"):
            self._ext_host = ext
            self.host = ext
        elif ext.startswith("{"):
            try:
                data = json.loads(ext)
                host = str(data.get("host") or "").strip().rstrip("/")
                if host.startswith("http"):
                    self._ext_host = host
                    self.host = host
            except Exception:
                pass
        threading.Thread(target=self._warm, daemon=True).start()

    def _warm(self):
        try:
            self._ensure_host()
        except Exception:
            pass

    def _proxy_base(self):
        base = ""
        try:
            if hasattr(self, "getProxyUrl"):
                base = (self.getProxyUrl() or "").strip()
        except Exception:
            base = ""
        if not base.startswith("http"):
            base = "http://127.0.0.1:9978/proxy?do=py"
        return base

    def _proxy_url(self, params):
        base = self._proxy_base()
        sep = "&" if "?" in base else "?"
        return base + sep + urllib.parse.urlencode(params)

    def _pic_url(self, pic):
        pic = str(pic or "").strip()
        if not pic.startswith("http"):
            return pic
        return self._proxy_url({"action": "pic", "url": pic, "f": "cover.jpg"})

    def _wrap_pics(self, cards):
        for card in cards or []:
            if isinstance(card, dict) and card.get("vod_pic"):
                card["vod_pic"] = self._pic_url(card["vod_pic"])
        return cards

    def _ensure_host(self):
        if self._ext_host:
            return self._ext_host
        now = time.time()
        if _STATE["host"] and now - _STATE["host_at"] < 1800:
            self.host = _STATE["host"]
            return self.host
        with _LOCK:
            if _STATE["host"] and time.time() - _STATE["host_at"] < 1800:
                self.host = _STATE["host"]
                return self.host
            cands = _candidates()
            mobile, telecom, overseas = _publish_suffixes()
            mobile_hosts = [h for h in cands if any(h.endswith("." + s) for s in mobile)]
            rest = [h for h in cands if h not in mobile_hosts]
            head = [h for h in mobile_hosts if any(h.endswith("." + s) for s in mobile[:9])]
            tail = [h for h in mobile_hosts if h not in head]
            for batch in (head, tail, rest):
                found = []
                try:
                    from concurrent.futures import ThreadPoolExecutor, as_completed

                    def check(host):
                        return host if _probe(host) else ""

                    pool = ThreadPoolExecutor(max_workers=10)
                    try:
                        futures = [pool.submit(check, h) for h in batch]
                        for fut in as_completed(futures):
                            got = fut.result()
                            if got:
                                found.append(got)
                                break
                    finally:
                        pool.shutdown(wait=False)
                except Exception:
                    for host in batch:
                        if _probe(host):
                            found.append(host)
                            break
                if found:
                    _STATE["host"] = found[0]
                    _STATE["host_at"] = time.time()
                    self.host = found[0]
                    return found[0]
            self.host = _KNOWN_HOSTS[0]
            return self.host

    def _fetch(self, path):
        host = self._ensure_host()
        try:
            return host, _get_text(host + path, host + "/")
        except Exception:
            pass
        _STATE["host"] = ""
        _STATE["host_at"] = 0.0
        for cand in _candidates():
            if cand == host:
                continue
            try:
                text = _get_text(cand + path, cand + "/", timeout=(2, 6))
            except Exception:
                continue
            if len(text) > 5000 and ("voddetail" in text or "player_data" in text or "vd-info" in text):
                _STATE["host"] = cand
                _STATE["host_at"] = time.time()
                self.host = cand
                return cand, text
        raise ValueError("花都影视域名全部不可用")

    def _diag(self, why=""):
        return {"vod_id": "diag@huadu", "vod_name": "暂无内容（点开看原因）", "vod_pic": "",
                "vod_remarks": "诊断",
                "vod_content": "花都影视没返回数据。%s" % why}

    def homeContent(self, filter):
        result = {"class": [{"type_id": "show%d" % n, "type_name": name} for n, name in _CLASSES]}
        try:
            host, text = self._fetch("/")
            cards = self._wrap_pics(_cards(text))
            if cards:
                result["list"] = cards
        except Exception:
            pass
        return result

    def homeVideoContent(self):
        try:
            host, text = self._fetch("/")
            cards = self._wrap_pics(_cards(text))
            return {"list": cards or [self._diag("首页打开了但没解析到卡片。")]}
        except Exception as e:
            return {"list": [self._diag(str(e))]}

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        tid = str(tid or "")
        if not tid.startswith("show"):
            return {"list": [], "page": page, "pagecount": page, "limit": 40, "total": 0}
        try:
            num = int(tid[4:])
        except Exception:
            return {"list": [], "page": page, "pagecount": page, "limit": 40, "total": 0}
        if num < 1 or num > 16:
            return {"list": [], "page": page, "pagecount": page, "limit": 40, "total": 0}
        if page == 1:
            path = "/vodshow/%d-----------.html" % num
        else:
            path = "/vodshow/%s--------%d---.html" % (_PINYIN[num], page)
        try:
            host, text = self._fetch(path)
        except Exception as e:
            lst = [self._diag(str(e))] if page == 1 else []
            return {"list": lst, "page": page, "pagecount": page, "limit": 40, "total": len(lst)}
        cards = self._wrap_pics(_cards(text))
        pagecount = _last_page(text, "show") or page
        if not cards and page == 1:
            cards = [self._diag("列表页打开了但没解析到卡片。")]
            pagecount = 1
        return {"list": cards, "page": page, "pagecount": max(pagecount, page),
                "limit": 40, "total": 0}

    def searchContent(self, key, quick, pg="1"):
        try:
            page = max(1, int(pg))
        except Exception:
            page = 1
        q = _clean(key or "")
        if not q:
            return {"list": [], "page": page, "pagecount": page, "limit": 40, "total": 0}
        eq = urllib.parse.quote(q)
        if page == 1:
            path = "/vodsearch/" + eq + "-------------.html"
        else:
            path = "/vodsearch/" + eq + "----------" + str(page) + "---.html"
        try:
            host, text = self._fetch(path)
        except Exception as e:
            lst = [self._diag(str(e))] if page == 1 else []
            return {"list": lst, "page": page, "pagecount": page, "limit": 40, "total": len(lst)}
        cards = self._wrap_pics(_cards(text))
        pagecount = _last_page(text, "search") or page
        if not cards and page == 1:
            cards = [self._diag("没搜到「%s」。" % q)]
            pagecount = 1
        return {"list": cards, "page": page, "pagecount": max(pagecount, page),
                "limit": 40, "total": 0}

    def detailContent(self, ids):
        if not ids or str(ids[0]).startswith("diag@"):
            v = self._diag()
            v["vod_play_from"] = "诊断"
            v["vod_play_url"] = "提示$https://abc.hdfby.com/"
            return {"list": [v]}
        out = []
        for video_id in ids:
            try:
                out.append(self._detail(video_id))
            except Exception as e:
                v = self._diag(str(e))
                v["vod_id"] = str(video_id)
                v["vod_play_from"] = "诊断"
                v["vod_play_url"] = "提示$https://abc.hdfby.com/"
                out.append(v)
        return {"list": out}

    def _detail(self, video_id):
        raw = str(video_id or "")
        vid = raw[4:] if raw.startswith("vod/") else raw
        if not re.match(r"^\d+$", vid):
            raise ValueError("缺少视频编号")
        cached = _DETAIL_CACHE.get(vid)
        if cached and time.time() - cached[0] < 120:
            return dict(cached[1])
        host, text = self._fetch("/voddetail" + vid + ".html")
        title = ""
        m = re.search(r'class="vd-info"[^>]*>\s*<h1>([\s\S]*?)</h1>', text)
        if m:
            title = _clean(m.group(1), 240)
        if not title:
            m = re.search(r"<title>《([^》]+)》", text)
            title = _clean(m.group(1), 240) if m else ""
        if not title:
            raise ValueError("视频不存在或已删除")
        poster = ""
        pm = re.search(r'href="/vodplay/%s-\d+-\d+\.html"[^>]*>\s*<img[^>]+src="(https?://[^"]+)"' % vid, text)
        if not pm:
            pm = re.search(r'<img class="cover-photo"[^>]+src="(https?://[^"]+/upload/vod/[^"]+)"', text)
        if pm:
            poster = pm.group(1)
        category = ""
        date = ""
        dur = ""
        mm = re.search(r'class="vd-meta">([\s\S]*?)</div>', text)
        if mm:
            meta = mm.group(1)
            cm = re.search(r'href="/vodshow/\d+-----------\.html"[^>]*>([\s\S]*?)</a>', meta)
            if cm:
                category = _clean(cm.group(1), 64)
            dm = re.search(r"(\d{4}-\d{2}-\d{2})", meta)
            if dm:
                date = dm.group(1)
            um = re.search(r"(\d+\s*分钟)", meta)
            if um:
                dur = _clean(um.group(1), 32)
        actor = ""
        am = re.search(r"<strong>演员</strong>\s*<div[^>]*>([\s\S]*?)</div>", text)
        if am:
            names = [_clean(x, 64) for x in re.findall(r"<a[^>]*>([^<]+)</a>", am.group(1))]
            actor = ",".join([n for n in names if n][:6])
        tags = []
        tm = re.search(r"<strong>类别</strong>\s*<div[^>]*>([\s\S]*?)</div>", text)
        if tm:
            tags = [_clean(x, 32) for x in re.findall(r"<a[^>]*>([^<]+)</a>", tm.group(1))]
            tags = [t for t in tags if t]
        play_path = "/vodplay/" + vid + "-1-1.html"
        lm = re.search(r'href="(/vodplay/%s-\d+-\d+\.html)"' % vid, text)
        if lm:
            play_path = lm.group(1)
        rel = []
        i = text.find("猜你喜欢")
        if i >= 0:
            rel = [c for c in _cards(text[i:]) if c["vod_id"] != "vod/" + vid]
        vod = {
            "vod_id": "vod/" + vid,
            "vod_name": title,
            "vod_pic": self._pic_url(poster),
            "vod_year": date[:4],
            "vod_remarks": dur,
            "vod_actor": actor,
            "vod_director": "",
            "vod_type": category,
            "vod_content": "分类：" + category + ("\n标签：" + "、".join(tags) if tags else "")
                           + ("\n时长：" + dur if dur else "") + ("\n日期：" + date if date else ""),
        }
        flags = ["花都"]
        ep_name = re.sub(r"[$#]", "", title)[:120] or "正片"
        urls = ["%s$%s" % (ep_name, play_path)]
        if rel:
            flags.append("相关推荐")
            eps = []
            for c in rel:
                rid = c["vod_id"][4:]
                eps.append("%s$/vodplay/%s-1-1.html" % (re.sub(r"[$#]", "", c["vod_name"])[:120], rid))
            urls.append("#".join(eps))
        vod["vod_play_from"] = "$$$".join(flags)
        vod["vod_play_url"] = "$$$".join(urls)
        _DETAIL_CACHE[vid] = (time.time(), dict(vod))
        threading.Thread(target=self._prefetch, args=(play_path,), daemon=True).start()
        return vod

    def _prefetch(self, play_path):
        try:
            self._play_url(play_path)
        except Exception:
            pass

    def _play_url(self, play_path):
        cached = _PLAY_CACHE.get(play_path)
        if cached and time.time() - cached[0] < 180:
            return cached[1], cached[2]
        host, text = self._fetch(play_path)
        media = ""
        m = re.search(r'var player_(?:data|aaaa)=(\{[^<]*\})\s*;?\s*</script>', text)
        if m:
            try:
                pd = json.loads(m.group(1))
                media = pd.get("url") or ""
                enc = pd.get("encrypt")
                if media and (enc == 2 or enc == "2"):
                    media = urllib.parse.unquote(base64.b64decode(media).decode("ascii"))
                elif media and (enc == 1 or enc == "1"):
                    media = urllib.parse.unquote(media)
            except Exception:
                media = ""
        if not media or not media.startswith("http"):
            mm = re.search(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', text.replace("\\/", "/"))
            media = mm.group(0) if mm else ""
        if media:
            _PLAY_CACHE[play_path] = (time.time(), media, host)
        return media, host

    def _range_ok(self, media, host):
        try:
            headers = {"User-Agent": _UA, "Referer": host + "/", "Range": "bytes=0-511",
                       "Accept-Encoding": "gzip, deflate"}
            if _SESSION is not None:
                r = _SESSION.get(media, headers=headers, timeout=(2, 2.5), verify=False, stream=True)
                chunk = next(r.iter_content(512), b"")
                r.close()
                return r.status_code in (200, 206) and b"#EXTM3U" in chunk
            code, data = _raw_get(media, host + "/", timeout=(2, 2.5))
            return code in (200, 206) and b"#EXTM3U" in data[:512]
        except Exception:
            return False

    def playerContent(self, flag, id, vipFlags):
        ep = str(id or "").split("$$$")[0].split("#")[0]
        if "$" in ep and not ep.startswith("http"):
            ep = ep.rsplit("$", 1)[-1]
        if ep.startswith("http") and ".m3u8" in ep:
            return {"parse": 0, "jx": 0, "playUrl": "",
                    "url": self._proxy_url({"type": "m3u8", "url": ep,
                                            "referer": (self.host or _KNOWN_HOSTS[0]) + "/"}),
                    "header": {}}
        if ep.startswith("http") and ".mp4" in ep:
            return {"parse": 0, "jx": 0, "playUrl": "",
                    "url": self._proxy_url({"type": "ts", "url": ep,
                                            "referer": (self.host or _KNOWN_HOSTS[0]) + "/"}),
                    "header": {}}
        play_path = ep if ep.startswith("/") else "/" + ep
        try:
            media, host = self._play_url(play_path)
        except Exception:
            media, host = "", self.host or _KNOWN_HOSTS[0]
        if not media:
            return {"parse": 1, "jx": 0, "playUrl": "", "url": (self.host or _KNOWN_HOSTS[0]) + play_path,
                    "header": {"User-Agent": _MEDIA_UA, "Referer": (self.host or _KNOWN_HOSTS[0]) + "/"}}
        threading.Thread(target=self._range_ok, args=(media, host), daemon=True).start()
        if ".m3u8" in media:
            return {"parse": 0, "jx": 0, "playUrl": "",
                    "url": self._proxy_url({"type": "m3u8", "url": media,
                                            "referer": host + "/"}),
                    "header": {}}
        return {"parse": 0, "jx": 0, "playUrl": "",
                "url": self._proxy_url({"type": "ts", "url": media,
                                        "referer": host + "/"}),
                "header": {}}

    def _media_get(self, url, referer=""):
        headers = {"User-Agent": _MEDIA_UA, "Accept": "*/*",
                   "Accept-Encoding": "gzip, deflate"}
        if referer:
            headers["Referer"] = referer
        if _SESSION is not None:
            r = _SESSION.get(url, headers=headers, timeout=(3, 15), verify=False)
            return r.status_code, r.content or b"", r.headers.get("Content-Type", "")
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = resp.read()
            if data[:2] == b"\x1f\x8b":
                try:
                    data = gzip.decompress(data)
                except Exception:
                    pass
            return resp.status, data, resp.headers.get("Content-Type", "")

    def _rewrite_m3u8(self, text, base_url, referer):
        out = []
        for line in text.splitlines():
            stripped = line.strip()
            if not stripped:
                out.append(line)
                continue
            if stripped.startswith("#"):
                def _sub(m):
                    uri = urllib.parse.urljoin(base_url, m.group(1))
                    kind = "m3u8" if ".m3u8" in uri else "ts"
                    return 'URI="' + self._proxy_url({"type": kind, "url": uri,
                                                      "referer": referer}) + '"'
                out.append(re.sub(r'URI="([^"]+)"', _sub, line))
                continue
            uri = urllib.parse.urljoin(base_url, stripped)
            kind = "m3u8" if ".m3u8" in uri else "ts"
            out.append(self._proxy_url({"type": kind, "url": uri, "referer": referer}))
        return "\n".join(out) + "\n"

    def localProxy(self, param):
        params = dict(param) if isinstance(param, dict) else {}
        kind = str(params.get("type") or params.get("action") or "")
        target = urllib.parse.unquote(str(params.get("url") or ""))
        referer = urllib.parse.unquote(str(params.get("referer") or "")) or (self.host or _KNOWN_HOSTS[0]) + "/"
        if target and not target.startswith("http"):
            try:
                decoded = base64.urlsafe_b64decode(target + "=" * (-len(target) % 4)).decode("utf-8", "ignore")
                if decoded.startswith("http"):
                    target = decoded
            except Exception:
                pass
        if not target.startswith("http"):
            return [404, "text/plain", b"", ""]
        if kind == "m3u8" or (kind not in ("pic", "img", "ts") and ".m3u8" in target):
            try:
                code, data, _ct = self._media_get(target, referer)
            except Exception:
                return [502, "text/plain", b"", ""]
            if code != 200 or b"#EXTM3U" not in data[:64]:
                return [502, "text/plain", b"", ""]
            text = data.decode("utf-8", "replace")
            return [200, "application/vnd.apple.mpegurl",
                    self._rewrite_m3u8(text, target, referer), ""]
        if kind == "ts":
            try:
                code, data, ct = self._media_get(target, referer)
            except Exception:
                return [502, "text/plain", b"", ""]
            if code not in (200, 206) or not data:
                return [502, "text/plain", b"", ""]
            mime = ct.split(";")[0].strip() if ct else ""
            if not mime or "text" in mime:
                mime = "video/mp2t"
            return [200, mime, data, ""]
        try:
            code, data, _ct = self._media_get(target, referer)
        except Exception:
            return [500, "text/plain", b"", ""]
        if code != 200:
            return [500, "text/plain", b"", ""]
        if data[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        elif data[:4] == b"GIF8":
            mime = "image/gif"
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            return [500, "text/plain", b"", ""]
        return [200, mime, data, ""]

    def manualVideoCheck(self):
        return False

    def isVideoFormat(self, url):
        path = urllib.parse.urlsplit(str(url or "")).path.lower()
        return path.endswith((".m3u8", ".mp4", ".mkv", ".flv"))

    def destroy(self):
        pass
