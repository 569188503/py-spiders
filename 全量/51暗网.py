#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
51暗网 TVBox py源
入口 https://51awn15.com 跳导航页,线路 chair/bend/after.axjojoqyz.cc 等
2026-12-23 提速版: 前4线路并行竞速/90秒页缓存/封面400px缩略+缓存
2026-12-23 实测: 首页/分类/搜索/详情通,播放 data-config m3u8 直连,封面 AES 加密走 localProxy 解密
分类按站上导航 20 个,排除暗网校园(xycg)后 19 个
"""
import sys
import re
import json
import base64
import ssl
import gzip
import threading
import time
from html import unescape
from urllib.parse import quote, urljoin
import urllib.request
import urllib.error

sys.path.append('..')
try:
    _SSL = ssl.create_default_context()
    _SSL.check_hostname = False
    _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base:
        pass
try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    HAS_CRYPTO = True
except Exception:
    HAS_CRYPTO = False

def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _build_tables():
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x = _gmul(x, 3)
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    sbox = [0] * 256
    for a in range(256):
        inv = 0 if a == 0 else exp[255 - log[a]]
        s = inv
        for _ in range(4):
            inv = ((inv << 1) | (inv >> 7)) & 0xFF
            s ^= inv
        sbox[a] = s ^ 0x63
    inv_sbox = [0] * 256
    for i, v in enumerate(sbox):
        inv_sbox[v] = i
    return sbox, inv_sbox


_SBOX, _INV_SBOX = _build_tables()
_RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]
# 解密 MixColumns 的固定乘数查表（省去每字节 8 轮位运算，提速数倍）
_GMUL9 = [_gmul(x, 9) for x in range(256)]
_GMUL11 = [_gmul(x, 11) for x in range(256)]
_GMUL13 = [_gmul(x, 13) for x in range(256)]
_GMUL14 = [_gmul(x, 14) for x in range(256)]


def _expand_key(key):
    w = [list(key[i * 4:i * 4 + 4]) for i in range(4)]
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // 4 - 1]
        w.append([w[i - 4][j] ^ t[j] for j in range(4)])
    return [sum((w[r * 4 + c] for c in range(4)), []) for r in range(11)]


def _dec_block(b, rk):
    s = [b[i] ^ rk[10][i] for i in range(16)]
    for rnd in range(9, 0, -1):
        t = s[:]
        for r in range(1, 4):
            row = [s[r + 4 * c] for c in range(4)]
            row = row[-r:] + row[:-r]
            for c in range(4):
                t[r + 4 * c] = row[c]
        s = [_INV_SBOX[x] for x in t]
        s = [s[i] ^ rk[rnd][i] for i in range(16)]
        t = s[:]
        for c in range(4):
            a0, a1, a2, a3 = s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]
            t[4 * c + 0] = _GMUL14[a0] ^ _GMUL11[a1] ^ _GMUL13[a2] ^ _GMUL9[a3]
            t[4 * c + 1] = _GMUL9[a0] ^ _GMUL14[a1] ^ _GMUL11[a2] ^ _GMUL13[a3]
            t[4 * c + 2] = _GMUL13[a0] ^ _GMUL9[a1] ^ _GMUL14[a2] ^ _GMUL11[a3]
            t[4 * c + 3] = _GMUL11[a0] ^ _GMUL13[a1] ^ _GMUL9[a2] ^ _GMUL14[a3]
        s = t
    t = s[:]
    for r in range(1, 4):
        row = [s[r + 4 * c] for c in range(4)]
        row = row[-r:] + row[:-r]
        for c in range(4):
            t[r + 4 * c] = row[c]
    s = [_INV_SBOX[x] for x in t]
    return bytes(s[i] ^ rk[0][i] for i in range(16))


def _py_aes_cbc_decrypt(key, iv, data):
    """纯 Python AES-128-CBC 解密 + PKCS7 去填充；失败返回 None。"""
    try:
        if not data or len(data) % 16:
            return None
        rk = _expand_key(bytes(key))
        out = bytearray()
        prev = bytes(iv)
        for i in range(0, len(data), 16):
            blk = bytes(data[i:i + 16])
            dec = _dec_block(blk, rk)
            out += bytes(a ^ b for a, b in zip(dec, prev))
            prev = blk
        if not out:
            return None
        n = out[-1]
        if n < 1 or n > 16 or out[-n:] != bytes([n]) * n:
            return None
        return bytes(out[:-n])
    except Exception:
        return None


class Spider(_Base):
    name = "51暗网"
    PUBLISH = "https://51awn15.com"
    HOSTS = [
        "https://chair.axjojoqyz.cc",
        "https://bend.axjojoqyz.cc",
        "https://after.axjojoqyz.cc",
        "https://after.tcrhjtis.cc",
        "https://assign.tcrhjtis.cc",
        "https://actress.tcrhjtis.cc",
        "https://d1k5xjb7optcv0.cloudfront.net",
        "https://51aw.com",
    ]
    CLASSES = [
        ("jrrg", "今日吃瓜"), ("qwrs", "全网热搜"), ("awcg", "暗网爆料"),
        ("dywh", "暗网网红"), ("whhj", "网黄合集"), ("mrds", "每日大赛"),
        ("meiri-top", "每日top"), ("aidj", "AI短剧"), ("dmtt", "动漫天堂"),
        ("fcll", "暗网反差"), ("anwangluanlun", "暗网乱伦"), ("hwaw", "海外大片"),
        ("sxzq", "暗网视频"), ("awdz", "暗网AV解说"), ("cunzhi", "寸止挑战"),
        ("awlq", "暗网猎奇"), ("sjb", "暗网怪谈"), ("dark-history", "暗史档案"),
        ("tanhua", "精选探花"),
    ]
    UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    BAD = ("萝莉", "幼女", "未成年", "小学生", "初中生", "儿童色情")
    _win_host = ""
    _html_cache = {}  # path -> (ts, host, html) 90秒,首页/返回秒开
    _img_cache = {}   # url -> (mime, bytes) 封面解密缩略缓存

    def __init__(self):
        try:
            super().__init__()
        except Exception:
            pass
        self.host = Spider._win_host or self.HOSTS[0]
        self._diag = ""
        self._ext_host = ""

    def getName(self):
        return self.name

    def init(self, extend=""):
        try:
            cfg = extend if isinstance(extend, dict) else json.loads(extend or "{}")
        except Exception:
            cfg = {}
        host = str(cfg.get("host") or cfg.get("siteUrl") or "").strip().rstrip("/")
        if host.startswith(("http://", "https://")):
            self._ext_host = host
            self.host = host
        return None

    def destroy(self):
        pass

    def getDependence(self):
        return []

    def homeLayout(self):
        return 0

    def isVideoFormat(self, url):
        return any(x in str(url or "").lower() for x in (".m3u8", ".mp4", ".m3u", ".mpd"))

    def manualVideoCheck(self):
        return False

    def _headers(self, referer=None):
        return {"User-Agent": self.UA, "Accept-Encoding": "gzip",
                "Referer": referer or (self.host + "/")}

    def _http(self, url, timeout=8):
        req = urllib.request.Request(url, headers=self._headers())
        with urllib.request.urlopen(req, timeout=max(0.5, timeout), context=_SSL) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
                try:
                    raw = gzip.decompress(raw)
                except Exception:
                    pass
            return r.status, raw

    def _discover(self, deadline):
        hosts = []
        try:
            _, raw = self._http(self.PUBLISH + "/", timeout=min(5, max(0.5, deadline - time.time())))
            page = raw.decode("utf-8", "ignore")
            m = re.search(r'href=["\'](https?://[^"\']+)["\']', page)
            if m and "51awn15" not in m.group(1):
                _, raw2 = self._http(m.group(1), timeout=min(5, max(0.5, deadline - time.time())))
                page = raw2.decode("utf-8", "ignore")
            for arr in re.findall(r'(?:lineAry|backupLine)\s*=.*?\[(.*?)\]', page, re.S):
                for h in re.findall(r'["\']([a-zA-Z0-9.-]+\.[a-z]{2,})["\']', arr):
                    hosts.append("https://" + h)
            for h in re.findall(r'line4Target\s*=\s*["\']([a-zA-Z0-9.-]+)', page):
                hosts.append("https://" + h)
        except Exception as e:
            self._diag = "发布页发现失败:" + type(e).__name__
        return list(dict.fromkeys(hosts))

    def _fetch(self, path, marker=("post-card-title", "/archives/")):
        hit = Spider._html_cache.get(path)
        if hit and time.time() - hit[0] < 90:
            self.host = hit[1]
            return hit[2]
        deadline = time.time() + 9
        if self._ext_host:
            order = [self._ext_host]
        else:
            order = list(dict.fromkeys([Spider._win_host, self.host] + self.HOSTS))
            order = [h for h in order if h]
        html = self._race(order, path, marker, deadline)
        if html is None and not self._ext_host and time.time() < deadline - 2:
            extra = [h for h in self._discover(deadline) if h not in order]
            if extra:
                html = self._race(extra, path, marker, deadline)
        if html is None:
            self._diag = self._diag or "全部线路连不上/超时"
        else:
            Spider._html_cache[path] = (time.time(), self.host, html)
            if len(Spider._html_cache) > 40:
                Spider._html_cache.pop(next(iter(Spider._html_cache)))
        return html

    def _race(self, hosts, path, marker, deadline):
        # 前4条线路并行竞速(胜者排第一),其余1.2秒没结果再加入;
        # 旧版先串行试第一条,手机上那条慢就要干等到超时才竞速
        results = {}
        lock = threading.Lock()
        done = threading.Event()

        def work(host):
            try:
                status, raw = self._http(host + path, timeout=min(4, max(0.5, deadline - time.time())))
                text = raw.decode("utf-8", "ignore")
                if status == 200 and len(text) > 3000 and any(mk in text for mk in marker):
                    with lock:
                        if not results.get("html"):
                            results["host"] = host
                            results["html"] = text
                    done.set()
            except Exception as e:
                with lock:
                    results.setdefault("err", type(e).__name__)

        def spawn(batch):
            ts = []
            for h in batch:
                t = threading.Thread(target=work, args=(h,), daemon=True)
                try:
                    t.start()
                except Exception:
                    continue
                if t.ident is not None:
                    ts.append(t)
            return ts

        threads = spawn(hosts[:4])
        if not threads:  # 线程起不来串行兜底
            for h in hosts:
                work(h)
                if results.get("html"):
                    break
        else:
            if len(hosts) > 4 and not done.wait(timeout=1.2):
                threads += spawn(hosts[4:])
            while time.time() < deadline and not done.is_set():
                if not any(t.is_alive() for t in threads):
                    break
                done.wait(timeout=0.1)
        if results.get("html"):
            self.host = results["host"]
            Spider._win_host = self.host
            return results["html"]
        if results.get("err"):
            self._diag = "线路错误:" + results["err"]
        return None

    def _diag_card(self, what="列表失败"):
        return [{"vod_id": "diag", "vod_name": "51暗网 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + self._diag)[:90]}]

    def _strip(self, text):
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", unescape(str(text or "")))).strip()

    def _pic(self, url):
        if not url:
            return ""
        real = urljoin(self.host + "/", unescape(str(url)).replace("\\/", "/"))
        try:
            proxy = self.getProxyUrl()
        except Exception:
            proxy = ""
        if proxy:
            enc = base64.urlsafe_b64encode(real.encode("utf-8")).decode("ascii")
            return "%s&url=%s&type=img&f=cover.jpg" % (proxy, enc)
        return real

    def _articles(self, html):
        out, seen = [], set()
        if not html:
            return out
        for art in re.findall(r"<article[^>]*>(.*?)</article>", html, re.S):
            lm = re.search(r'href=["\'](?:https?://[^/]+)?(/archives/\d+/)["\']', art, re.I)
            tm = re.search(r'<h2[^>]*class="[^"]*post-card-title[^"]*"[^>]*>(.*?)</h2>', art, re.S)
            if not lm or not tm:
                continue
            link, title = lm.group(1), self._strip(tm.group(1))
            if not title or link in seen or any(b in title for b in self.BAD):
                continue
            seen.add(link)
            pm = re.search(r"(?:loadBannerDirect|loadImage)\(['\"]([^'\"]+)", art) or \
                re.search(r'<img[^>]+(?:data-original|data-src|src)=["\']([^"\']+)', art, re.I)
            dm = re.search(r"(\d{4}\s*年\s*\d{2}\s*月\s*\d{2}\s*日)", art)
            out.append({"vod_id": link, "vod_name": title,
                        "vod_pic": self._pic(pm.group(1)) if pm else "",
                        "vod_remarks": dm.group(1).replace(" ", "") if dm else ""})
        return out

    def _pagecount(self, html):
        if not html:
            return 1
        m = re.search(r'page-current[^>]*>\s*\d+\s*/\s*(\d+)', html)
        if m:
            return max(1, int(m.group(1)))
        pages = re.findall(r'href="[^"]*page/(\d+)[^"]*"', html)
        return max([int(p) for p in pages], default=1)

    def _videos(self, html):
        urls, seen = [], set()
        if not html:
            return urls
        for _, raw in re.findall(r'data-config\s*=\s*(["\'])(.*?)\1', html, re.I | re.S):
            try:
                cfg = json.loads(unescape(raw))
                url = str((cfg.get("video") or {}).get("url") or "")
                if not url:
                    h265 = cfg.get("video_h265")
                    if isinstance(h265, dict):
                        url = str(h265.get("url") or "")
                    elif isinstance(h265, list):
                        url = next((str(x.get("url")) for x in h265 if isinstance(x, dict) and x.get("url")), "")
                url = unescape(url).replace("\\/", "/")
                if url.startswith("http") and url not in seen:
                    seen.add(url)
                    urls.append(url)
            except Exception:
                pass
        if not urls:
            decoded = unescape(html).replace("\\/", "/")
            for url in re.findall(r'["\']url["\']\s*:\s*["\']([^"\']+\.(?:m3u8|mp4)[^"\']*)', decoded, re.I):
                if url.startswith("http") and url not in seen:
                    seen.add(url)
                    urls.append(url)
        return urls

    def homeContent(self, filter=False):
        classes = [{"type_id": s, "type_name": n} for s, n in self.CLASSES]
        videos = self._articles(self._fetch("/"))
        return {"class": classes, "filters": {}, "list": videos[:24] or self._diag_card("首页失败")}

    def homeVideoContent(self):
        return {"list": self._articles(self._fetch("/"))[:24]}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        pg = int(pg) if str(pg).isdigit() else 1
        slug = str(tid)
        if slug not in [s for s, _ in self.CLASSES]:
            slug = self.CLASSES[0][0]
        path = "/category/%s/" % slug if pg == 1 else "/category/%s/%d/" % (slug, pg)
        html = self._fetch(path)
        lst = self._articles(html)
        pc = self._pagecount(html)
        if not lst and pg == 1:
            lst = self._diag_card("列表失败/解析空")
        return {"list": lst, "page": pg, "pagecount": pc, "limit": 20, "total": pc * 20}

    def _subs(self, html, path):
        # 合集帖子帖链接:正文区优先,结构变体时全页兜底;图片链接文字为空也认
        if not html:
            return []
        zones = []
        mm = re.search(r'<div class="post-content" itemprop="articleBody">(.*?)'
                       r'<div class="post-content ssp-article-bottom', html, re.S)
        if mm:
            zones.append(mm.group(1))
        mm2 = re.search(r'itemprop="articleBody"[^>]*>(.*?)</article>', html, re.S)
        if mm2:
            zones.append(mm2.group(1))
        zones.append(html)
        for zone in zones:
            subs, seen = [], set()
            for m in re.finditer(
                    r'<a([^>]*)href="(?:https?://[^/]+)?(/archives/\d+/)"([^>]*)>(.*?)</a>',
                    zone, re.S):
                link, text = m.group(2), self._strip(m.group(4))
                title_attr = re.search(r'title="([^"]*)"', m.group(1) + m.group(3))
                label = text or (self._strip(title_attr.group(1)) if title_attr else "")
                if link == path or label.startswith("每日top"):
                    if subs:
                        break
                    continue
                if link in seen or any(b in label for b in self.BAD):
                    continue
                # 全页兜底时只认带文字/标题的链接,防相关推荐图片串入
                if zone is html and not label:
                    continue
                seen.add(link)
                subs.append(link)
                if len(subs) >= 20:
                    break
            if subs:
                return subs
        return []

    def detailContent(self, ids):
        vod_id = ids if isinstance(ids, str) else (ids[0] if ids else "")
        if not vod_id or vod_id == "diag":
            return {"list": [{"vod_id": vod_id or "diag", "vod_name": "51暗网 诊断", "vod_pic": "",
                              "vod_content": self._diag or "诊断卡", "vod_play_from": "51暗网专线",
                              "vod_play_url": "提示$diag"}]}
        path = vod_id if vod_id.startswith("/") else re.sub(r"^https?://[^/]+", "", vod_id)
        html = self._fetch(path, marker=("post-title", "data-config", "/archives/"))
        if not html:
            return {"list": [{"vod_id": vod_id, "vod_name": "51暗网 诊断", "vod_pic": "",
                              "vod_content": self._diag, "vod_play_from": "51暗网专线",
                              "vod_play_url": "提示$diag"}]}
        tm = re.search(r'<h1[^>]*class="[^"]*post-title[^"]*"[^>]*>(.*?)</h1>', html, re.S)
        title = self._strip(tm.group(1)) if tm else "51暗网"
        pm = re.search(r"(?:loadBannerDirect|loadImage)\(['\"]([^'\"]+)", html)
        if not pm:
            og = re.search(r'og:image"\s+content="([^"]+)"', html)
            pm = og if og and "social-default" not in og.group(1) else None
        dm = re.search(r"(\d{4}\s*年\s*\d{2}\s*月\s*\d{2}\s*日)", html)
        date = dm.group(1).replace(" ", "") if dm else ""
        cats = re.findall(r'<a[^>]+href="/category/[^"]+"[^>]*>([^<]+)</a>', html)
        desc = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', html)
        vids = self._videos(html)
        if vids:
            play = "#".join("第%d集$%s" % (i + 1, u) for i, u in enumerate(vids))
        else:
            subs = self._subs(html, path)
            play = "#".join("第%d集$%s" % (i + 1, u) for i, u in enumerate(subs)) or "暂无视频$diag"
        return {"list": [{"vod_id": vod_id, "vod_name": title,
                          "vod_pic": self._pic(pm.group(1)) if pm else "",
                          "vod_year": date[:4], "vod_area": "", "vod_actor": "",
                          "vod_director": "", "vod_type": cats[0] if cats else "",
                          "vod_remarks": date,
                          "vod_content": unescape(desc.group(1))[:300] if desc else "",
                          "vod_play_from": "51暗网专线", "vod_play_url": play}]}

    def searchContent(self, key, pg, filter=False):
        pg = int(pg) if str(pg).isdigit() else 1
        if not key or any(b in str(key) for b in self.BAD):
            return {"list": [], "page": pg, "pagecount": 1, "limit": 20, "total": 0}
        kw = quote(str(key), safe="")
        path = "/search/%s/" % kw if pg == 1 else "/search/%s/%d/" % (kw, pg)
        html = self._fetch(path)
        lst = self._articles(html)
        pc = self._pagecount(html)
        if not lst and pg == 1:
            lst = self._diag_card("搜索无结果/失败")
        return {"list": lst, "page": pg, "pagecount": pc, "limit": 20, "total": pc * 20}

    def _decrypt_img(self, data):
        if not data or data.startswith((b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF")):
            return data
        for k, v in ((b"f5d965df75336270", b"97b60394abc2fbe1"),
                     (b"75336270f5d965df", b"abc2fbe197b60394")):
            if HAS_CRYPTO:
                for mode, args in ((AES.MODE_CBC, (v,)), (AES.MODE_ECB, ())):
                    try:
                        dec = unpad(AES.new(k, mode, *args).decrypt(data), 16)
                        if dec.startswith((b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF")):
                            return dec
                    except Exception:
                        pass
            try:
                dec = _py_aes_cbc_decrypt(k, v, data)
                if dec and dec.startswith((b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF")):
                    return dec
            except Exception:
                pass
        return data

    def localProxy(self, param):
        try:
            if str(param.get("type") or "") != "img":
                return [404, "text/plain", b""]
            enc = str(param.get("url") or "")
            try:
                url = base64.urlsafe_b64decode(enc.encode("ascii")).decode("utf-8")
            except Exception:
                url = enc
            if not url.startswith(("http://", "https://")):
                return [404, "text/plain", b""]
            hit = Spider._img_cache.get(url)
            if hit:
                return [200, hit[0], hit[1]]
            status, raw = self._http(url, timeout=8)
            if status != 200:
                return [status, "text/plain", b""]
            content = self._decrypt_img(raw)
            mime = "image/png" if content.startswith(b"\x89PNG") else \
                "image/webp" if content.startswith(b"RIFF") else "image/jpeg"
            # 原图1300px/50KB,缩到400px约11KB,列表渲染快得多;没PIL就原样
            try:
                from PIL import Image
                import io
                im = Image.open(io.BytesIO(content)).convert("RGB")
                if im.width > 400:
                    im.thumbnail((400, 400))
                    buf = io.BytesIO()
                    im.save(buf, "JPEG", quality=70)
                    content, mime = buf.getvalue(), "image/jpeg"
            except Exception:
                pass
            if len(Spider._img_cache) > 80:
                Spider._img_cache.clear()
            Spider._img_cache[url] = (mime, content)
            return [200, mime, content]
        except Exception:
            return [404, "text/plain", b""]

    def proxy(self, param):
        return self.localProxy(param)

    def playerContent(self, flag, id, vipFlags=None):
        url = unescape(str(id or ""))
        if url == "diag" or not url:
            return {"parse": 0, "url": "", "header": {}, "msg": "暂无播放地址 " + self._diag}
        if ".m3u8" in url or ".mp4" in url:
            return {"parse": 0, "url": url,
                    "header": {"User-Agent": self.UA, "Referer": self.host + "/"}}
        path = url if url.startswith("/") else re.sub(r"^https?://[^/]+", "", url)
        vids = []
        for _ in range(3):  # 子帖也可能是合集,往下钻
            html = self._fetch(path, marker=("data-config", "post-title"))
            vids = self._videos(html)
            if vids or not html:
                break
            subs = self._subs(html, path)
            nxt = subs[0] if subs else ""
            if not nxt:
                break
            path = nxt
        if vids:
            return {"parse": 0, "url": vids[0],
                    "header": {"User-Agent": self.UA, "Referer": self.host + "/"}}
        return {"parse": 1, "url": self.host + path,
                "header": {"User-Agent": self.UA, "Referer": self.host + "/"}}
