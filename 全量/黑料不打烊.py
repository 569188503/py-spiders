#!/usr/bin/python
# -*- coding: utf-8 -*-
import json
import re
import base64
import html as html_lib
from urllib.parse import urljoin, urlparse, quote, unquote
import requests
from base.spider import Spider

class Spider(Spider):
    def getName(self):
        return "黑料不打烊"

    def init(self, extend=""):
        self.name = "黑料不打烊"
        self.fixed = ["https://d3llqve3gyxvvz.cloudfront.net", "https://dta4urota3ex8.cloudfront.net"]
        self.host = self.fixed[0]
        self.ua = "Mozilla/5.0 (Linux; Android 16; 2510DRK44C Build/BP2A.250605.031.A3; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.7499.192 Mobile Safari/537.36"
        self.headers = {"User-Agent": self.ua, "Origin": self.host, "Referer": self.host + "/"}
        self.categories = [
            {"type_id": "24hcg", "type_name": "今日看料"},
            {"type_id": "mrds", "type_name": "每日大赛"},
            {"type_id": "swdj", "type_name": "AI短剧"},
            {"type_id": "rgtj", "type_name": "热门吃瓜"},
            {"type_id": "mrrg", "type_name": "每日热瓜"},
            {"type_id": "hlda", "type_name": "黑料大事"},
            {"type_id": "fcns", "type_name": "反差女神"},
            {"type_id": "xyrg", "type_name": "学院热瓜"},
            {"type_id": "whhl", "type_name": "网红吃瓜"},
            {"type_id": "hlzt", "type_name": "黑料杂谈"},
            {"type_id": "mxbg", "type_name": "明星吃瓜"},
            {"type_id": "gcmw", "type_name": "官场秘闻"},
            {"type_id": "lydt", "type_name": "撸友看片"},
            {"type_id": "llsq", "type_name": "海角乱伦"},
            {"type_id": "avjs", "type_name": "av解说"},
            {"type_id": "mrst", "type_name": "禁播动漫"},
            {"type_id": "thdq", "type_name": "探花大全"},
            {"type_id": "whzj", "type_name": "网黄专辑"},
            {"type_id": "qgzq", "type_name": "原创投稿"},
            {"type_id": "wyxs", "type_name": "性爱技巧"},
            {"type_id": "pmv", "type_name": "PMV混剪"},
            {"type_id": "chjlb", "type_name": "偷拍盗摄"}
        ]
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        self._hosts = list(self.fixed)
        self._hosts_ok = False
        self._pubs = ["https://cbdy6.com", "https://bbdy29.com", "https://www.mafldtau.cc", "https://hl365.com"]
        self._pic_cache = {}
        self._discover_t = 0

    def _discover_hosts(self):
        import time as _t
        now = _t.time()
        if now - self._discover_t < 30:
            return
        self._discover_t = now
        lines = list(self.fixed)
        for p in self._pubs:
            try:
                r = self.session.get(p, headers=self.headers, timeout=5, verify=False, allow_redirects=True)
                body = r.text
                if "words" in body and "Vx.map" in body:
                    words = []
                    mw = re.search(r"words\s*=\s*\"([^\"]+)\"", body)
                    if mw: words = [w for w in mw.group(1).split(",") if w]
                    for s in re.findall(r"words\.random\(\)\s*\+\s*\"\.([a-z0-9.]+)\"", body):
                        for i in range(4):
                            if words:
                                lines.append("https://" + words.pop() + "." + s)
                    mf = re.search(r"fixedLineFour\s*=\s*\"([^\"]+)\"", body)
                    if mf:
                        lines.append("https://" + mf.group(1).replace("https://", "").replace("http://", "").rstrip("/"))
                    break
            except Exception:
                continue
        self._hosts = list(dict.fromkeys(lines))
        self._hosts_ok = True

    def _switch(self):
        if not self._hosts:
            self._discover_hosts()
        if self._hosts:
            self._hosts.append(self._hosts.pop(0))
            self.host = self._hosts[0]
            self.headers["Origin"] = self.host
            self.headers["Referer"] = self.host + "/"
            self.session.headers.update(self.headers)

    def _get(self, url, retry=2):
        pu = urlparse(url)
        path = pu.path + ("?" + pu.query if pu.query else "")
        for _ in range(2):
            try:
                u = self.host.rstrip("/") + path
                r = self.session.get(u, headers=self.headers, timeout=10, verify=False)
                r.encoding = r.apparent_encoding or "utf-8"
                if r.status_code == 200 and r.text and len(r.text) > 500:
                    return r.text
            except Exception:
                pass
        if not self._hosts_ok:
            self._discover_hosts()
        for _ in range(min(len(self._hosts), 4)):
            try:
                u = self.host.rstrip("/") + path
                r = self.session.get(u, headers=self.headers, timeout=10, verify=False)
                r.encoding = r.apparent_encoding or "utf-8"
                if r.status_code == 200 and r.text and len(r.text) > 500:
                    return r.text
            except Exception:
                pass
            self._switch()
        self._hosts_ok = False
        self._hosts = []
        return ""

    def _fix(self, url):
        return urljoin(self.host + "/", url or "")

    def _pic(self, url):
        if not url:
            return ""
        if url in self._pic_cache:
            return self._pic_cache[url]
        try:
            r = self.session.get(url, headers={"User-Agent": self.headers["User-Agent"]}, timeout=10, verify=False)
            if r.status_code != 200 or not r.content:
                return ""
            from Crypto.Cipher import AES
            c = AES.new(b"f5d965df75336270", AES.MODE_CBC, b"97b60394abc2fbe1")
            data = c.decrypt(r.content)
            i = data.rfind(b"\xff\xd9")
            if i > 0:
                data = data[:i + 2]
            elif data[:3] == b"\xff\xd8\xff":
                pad = data[-1]
                if pad and 1 <= pad <= 16:
                    data = data[:-pad]
            if data[:3] != b"\xff\xd8\xff" and data[:8] != b"\x89PNG\r\n\x1a\n" and data[:6] not in (b"GIF87a", b"GIF89a"):
                return ""
            try:
                from PIL import Image
                import io
                if data[:6] in (b"GIF87a", b"GIF89a"):
                    im = Image.open(io.BytesIO(data))
                    im.seek(0)
                    if getattr(im, "n_frames", 1) > 1:
                        return self._cache_pic(url, "data:image/gif;base64," + base64.b64encode(data).decode())
                im = Image.open(io.BytesIO(data))
                im.thumbnail((300, 450))
                buf = io.BytesIO()
                if im.mode in ("RGBA", "P", "LA"):
                    im = im.convert("RGBA")
                    im.save(buf, "PNG", optimize=True)
                    return self._cache_pic(url, "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode())
                im = im.convert("RGB")
                im.save(buf, "JPEG", quality=70)
                return self._cache_pic(url, "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode())
            except Exception:
                if data[:3] == b"\xff\xd8\xff":
                    return self._cache_pic(url, "data:image/jpeg;base64," + base64.b64encode(data).decode())
                if data[:8] == b"\x89PNG\r\n\x1a\n":
                    return self._cache_pic(url, "data:image/png;base64," + base64.b64encode(data).decode())
                if data[:6] in (b"GIF87a", b"GIF89a"):
                    return self._cache_pic(url, "data:image/gif;base64," + base64.b64encode(data).decode())
                return ""
        except Exception:
            return ""

    def _cache_pic(self, url, b64):
        if b64:
            self._pic_cache[url] = b64
        return b64

    def _pagecount(self, html, pg):
        nums = []
        for m in re.finditer(r"/category/[^/]+/(\d+)/", html):
            if m.group(1).isdigit(): nums.append(int(m.group(1)))
        m = re.search(r"pagination[^>]*>(.*?)</ul>", html, re.S)
        if m:
            for a in re.finditer(r">(\d+)</a>", m.group(1)):
                if a.group(1).isdigit(): nums.append(int(a.group(1)))
        return max(nums + [pg])

    def _list(self, html):
        out = []
        seen = set()
        for m in re.finditer(r'<a href="(https?://[^"]*/archives/(\d+)\.html|/archives/(\d+)\.html)"[^>]*>(.*?)</a>', html, re.S):
            vid = m.group(2) or m.group(3)
            name_html = m.group(4)
            if vid in seen: continue
            pm = re.search(r'<p class="post-card-bottom-text">(.*?)</p>', name_html, re.S)
            name = re.sub(r"<[^>]+>", "", pm.group(1)).strip() if pm else ""
            if not name:
                tm = re.search(r'<h2[^>]*>(.*?)</h2>', name_html, re.S)
                name = re.sub(r"<[^>]+>", "", tm.group(1)).strip() if tm else ""
            if not name: continue
            seen.add(vid)
            pic = ""
            im = re.search(r'<img[^>]*z-image-loader-url="([^"]+)"', name_html)
            if im:
                pic = im.group(1)
            out.append({"vod_id": vid, "vod_name": name, "vod_pic": self._fix(pic)})
        if out:
            from concurrent.futures import ThreadPoolExecutor
            urls = [(it["vod_id"], it["vod_pic"]) for it in out]
            with ThreadPoolExecutor(max_workers=8) as ex:
                results = list(ex.map(lambda x: (x[0], self._pic(x[1])), urls))
            bmap = dict(results)
            for it in out:
                b = bmap.get(it["vod_id"], "")
                if b:
                    it["vod_pic"] = b
        return out

    def homeContent(self, filter):
        return {"class": self.categories, "list": self._list(self._get(self.host + "/")), "filters": {}}

    def homeVideoContent(self):
        return {"list": self._list(self._get(self.host + "/"))}

    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        url = f"{self.host}/category/{tid}/" + (f"{pg}/" if pg > 1 else "")
        html = self._get(url)
        items = self._list(html)
        return {"page": pg, "pagecount": self._pagecount(html, pg), "limit": len(items) or 20, "total": 0, "list": items}

    def _eps(self, html):
        eps = []
        seen = set()
        for m in re.finditer(r'"ads_jump_time"[\s\S]{0,3000}?"video"\s*:\s*\{\s*"url"\s*:\s*"([^"]+)"', html):
            u = html_lib.unescape(m.group(1)).replace("\\/", "/")
            if u and u not in seen:
                seen.add(u)
                eps.append(u)
        if not eps:
            for m in re.finditer(r'"url"\s*:\s*"([^"]+\.m3u8[^"]*)"', html):
                u = html_lib.unescape(m.group(1)).replace("\\/", "/")
                if u and u not in seen:
                    seen.add(u)
                    eps.append(u)
        if not eps:
            for m in re.finditer(r'https?://[^"\'\s<>]+\.m3u8[^"\'\s<>]*', html):
                u = html_lib.unescape(m.group(0)).replace("\\/", "/")
                if u and u not in seen:
                    seen.add(u)
                    eps.append(u)
        return eps

    def detailContent(self, ids):
        out = []
        for vid in ids if isinstance(ids, list) else [ids]:
            try:
                vid = str(vid).split("/")[-1].replace(".html", "")
                html = self._get(f"{self.host}/archives/{vid}.html")
                if not html:
                    continue
                tm = re.search(r"<title>(.*?)</title>", html)
                name = re.sub(r"\s+", " ", tm.group(1)).replace(" - 黑料不打烊", "").strip() if tm else str(vid)
                pic = ""
                pm = re.search(r'<meta itemprop="image" content="([^"]+)"', html)
                if pm:
                    pic = pm.group(1)
                desc = ""
                dm = re.search(r'<meta name="description" content="([^"]+)"', html)
                if dm:
                    desc = dm.group(1)
                remark = ""
                rm = re.search(r'itemprop="datePublished"\s+content="([^"]+)"', html)
                if rm:
                    remark = rm.group(1)[:10].replace("-", "/")
                eps = self._eps(html)
                subs = self._subs(html)
                if eps:
                    play_url = "#".join(f"第{i+1}集${u}" for i, u in enumerate(eps))
                    pf = "默认线路"
                elif subs:
                    play_url = "#".join(subs)
                    pf = "今日合集"
                else:
                    play_url = ""
                    pf = "图文内容"
                out.append({"vod_id": str(vid), "vod_name": name, "vod_pic": self._pic(self._fix(pic)), "vod_content": desc, "vod_remarks": remark, "vod_play_from": pf, "vod_play_url": play_url})
            except Exception:
                continue
        return {"list": out}

    def _subs(self, html):
        out = []
        seen = set()
        for m in re.finditer(r'<a href="(/archives/\d+\.html)"[^>]*class="btn[^"]*"[^>]*>\s*(?:点击查看-?)?([^<]*)</a>', html):
            u = self._fix(m.group(1))
            t = (m.group(2) or "").strip()
            if not t or len(t) < 2:
                continue
            if len(t) > 20:
                t = t[:20]
            t = t.replace("#", " ").replace("$", " ")
            if u not in seen:
                seen.add(u)
                out.append(f"{t}${u}")
        return out

    def searchContent(self, key, quick, pg="1"):
        pg = int(pg) if str(pg).isdigit() else 1
        html = self._get(f"{self.host}/search/{quote(str(key))}/" + (f"{pg}/" if pg > 1 else ""))
        items = self._list(html)
        return {"page": pg, "pagecount": self._pagecount(html, pg), "limit": len(items) or 20, "total": 0, "list": items}

    def _hd(self):
        return {"User-Agent": self.headers["User-Agent"], "Origin": self.host, "Referer": self.host + "/"}

    def playerContent(self, flag, id, vipFlags):
        url = str(id)
        m = re.search(r"/archives/(\d+)", url)
        if m:
            html = self._get(f"{self.host}/archives/{m.group(1)}.html")
            eps = self._eps(html)
            if eps:
                url = eps[0]
            elif re.search(r"/archives/", str(id)):
                return {"parse": 1, "playUrl": "", "url": "", "header": self._hd()}
        if re.search(r"\.(?:m3u8|mp4)(?:$|[?#])", urlparse(url).path, re.I):
            try:
                r = self.session.get(url, headers={**self.headers, "Range": "bytes=0-4095"}, timeout=8, verify=False, stream=True)
                data = next(r.iter_content(4096), b"")
                final = r.url
                if r.ok and re.search(r"\.m3u8(?:$|[?#])", urlparse(final).path, re.I) and b"#EXTM3U" in data:
                    return {"parse": 0, "playUrl": "", "url": final, "header": self._hd()}
                if r.ok and ("video/" in r.headers.get("Content-Type", "").lower() or data[4:12].find(b"ftyp") >= 0):
                    return {"parse": 0, "playUrl": "", "url": final, "header": self._hd()}
            except Exception:
                pass
        return {"parse": 0, "playUrl": "", "url": url, "header": self._hd()}

    def localProxy(self, param):
        if isinstance(param, str):
            try:
                param = json.loads(param)
            except Exception:
                param = {}
        url = param.get("url", "") if isinstance(param, dict) else ""
        typ = param.get("type", "") if isinstance(param, dict) else ""
        if not url and isinstance(param, str):
            m = re.search(r"url=([^&]+)", param)
            url = m.group(1) if m else ""
        if url.startswith("http://127.0.0.1"):
            m = re.search(r"url=([^&]+)", url)
            if m:
                try:
                    url = base64.b64decode(unquote(m.group(1))).decode("utf-8")
                except Exception:
                    try:
                        url = base64.b64decode(m.group(1)).decode("utf-8")
                    except Exception:
                        return None
        if not url:
            return None
        try:
            if re.search(r"\.(?:jpe?g|png|gif|webp|bmp|avif)", urlparse(url).path, re.I) or typ == "hlimg":
                r = self.session.get(url, headers={"User-Agent": self.headers["User-Agent"], "Referer": self.host + "/"}, timeout=15, verify=False)
                if r.status_code != 200 or not r.content:
                    return None
                from Crypto.Cipher import AES
                c = AES.new(b"f5d965df75336270", AES.MODE_CBC, b"97b60394abc2fbe1")
                data = c.decrypt(r.content)
                i = data.rfind(b"\xff\xd9")
                if i > 0:
                    data = data[:i + 2]
                elif data[:3] == b"\xff\xd8\xff":
                    pad = data[-1]
                    if pad and 1 <= pad <= 16:
                        data = data[:-pad]
                ct = ""
                if data[:3] == b"\xff\xd8\xff":
                    ct = "image/jpeg"
                elif data[:8] == b"\x89PNG\r\n\x1a\n":
                    ct = "image/png"
                elif data[:6] in (b"GIF87a", b"GIF89a"):
                    ct = "image/gif"
                elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
                    ct = "image/webp"
                if not ct:
                    return None
                return [200, ct, data]
            if re.search(r"\.(?:m3u8)(?:$|[?#])", urlparse(url).path, re.I) or typ == "hls":
                r = self.session.get(url, headers=self.headers, timeout=20, verify=False)
                if r.status_code != 200:
                    return None
                return [200, "application/vnd.apple.mpegurl", r.content]
            if re.search(r"\.(?:ts|m4s|mp4|key|crypt\.key)(?:$|[?#])", urlparse(url).path, re.I) or typ in ("ts", "key"):
                r = self.session.get(url, headers=self.headers, timeout=20, verify=False)
                if r.status_code != 200:
                    return None
                return [200, "application/octet-stream", r.content]
            return None
        except Exception:
            return None