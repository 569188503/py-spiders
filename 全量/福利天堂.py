#!/usr/bin/python
# -*- coding: utf-8 -*-
import re, json, base64, time, requests
from urllib.parse import quote, unquote
from lxml import etree
from base.spider import Spider

class Spider(Spider):
    def getName(self): return "福利天堂"
    def init(self, extend=""):
        self.host = "https://ph838.qians.cfd"
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36", "Referer": self.host + "/"}
        self._last_err = ""
        self._deadline = 0
        self.categories = [{"type_id":"1","type_name":"偷拍"},{"type_id":"6","type_name":"国产"},{"type_id":"3","type_name":"韩国"},{"type_id":"4","type_name":"无码"},{"type_id":"5","type_name":"动漫"},{"type_id":"7","type_name":"中文"},{"type_id":"8","type_name":"91"},{"type_id":"9","type_name":"欧美"},{"type_id":"10","type_name":"有码"},{"type_id":"11","type_name":"强奸"},{"type_id":"12","type_name":"制服"},{"type_id":"13","type_name":"主播"},{"type_id":"17","type_name":"明星"},{"type_id":"14","type_name":"抖音"},{"type_id":"18","type_name":"女优"},{"type_id":"15","type_name":"调教"},{"type_id":"16","type_name":"少女"}]
    def _diag(self, why=""):
        return {"vod_id": "diag@fuli", "vod_name": "⚠️ 暂无内容（点开看原因）", "vod_pic": "",
                "vod_remarks": "诊断",
                "vod_content": "福利天堂没返回数据。%s 常见原因：移动网络打不开 ph838.qians.cfd、"
                               "站点临时故障。换网络/挂 VPN 后重试；一直不行说明域名已轮换，需更新源。" % why}
    def _get(self, url):
        remain = (self._deadline - time.time()) if getattr(self, "_deadline", 0) else 8
        if remain < 1.0:
            self._last_err = "超过总时限"
            return ""
        try:
            r = requests.get(url, headers=self.headers, timeout=max(1.0, min(8.0, remain)))
            r.encoding = r.apparent_encoding or "utf-8"
            if r.status_code != 200:
                self._last_err = "HTTP %s" % r.status_code
                return ""
            return r.text
        except Exception as e:
            self._last_err = "%s: %s" % (type(e).__name__, str(e)[:80])
            return ""
    def _pic(self, pic):
        if not pic or not pic.startswith("http"):
            return pic or ""
        try:
            base = self.getProxyUrl() or ""
        except Exception:
            base = ""
        if str(base).startswith("http"):
            sep = "&" if "?" in base else "?"
            return base + sep + "type=img&url=" + quote(base64.urlsafe_b64encode(pic.encode()).decode(), safe="") + "&f=cover.jpg"
        return pic
    def localProxy(self, param):
        try:
            p = param if isinstance(param, dict) else {}
            url = str(p.get("url") or p.get("u") or "")
            if url and not url.startswith("http"):
                try:
                    url = base64.urlsafe_b64decode(url + "=" * (-len(url) % 4)).decode("utf-8", "ignore")
                except Exception:
                    url = unquote(url)
            if not url.startswith("http"):
                return [404, "text/plain", b""]
            r = requests.get(url, headers=self.headers, timeout=8)
            if r.status_code != 200:
                return [r.status_code, "text/plain", b""]
            return [200, r.headers.get("Content-Type", "image/jpeg"), r.content]
        except Exception:
            return [502, "text/plain", b""]
    proxy = localProxy
    def _fix(self, u): return "https:" + u if u and u.startswith("//") else self.host + u if u and u.startswith("/") else u or ""
    def _txt(self, x): return re.sub(r"\s+", " ", "".join(x).strip())
    def _parse_list(self, html):
        if not html:
            return []
        tree = etree.HTML(html)
        if tree is None:
            return []
        items = tree.xpath('//a[contains(@class,"thumbnail") and contains(@href,"/vod/detail/id/")]') or tree.xpath('//a[contains(@href,"/vod/detail/id/") and .//img]') or tree.xpath('//li[.//a[contains(@href,"/vod/detail/id/")]]//a[contains(@href,"/vod/detail/id/")]')
        data, seen = [], set()
        for a in items:
            href = a.get("href", "")
            m = re.search(r"/vod/detail/id/(\d+)\.html", href)
            if not m or m.group(1) in seen: continue
            seen.add(m.group(1))
            img = a.xpath(".//img")
            pic = self._fix(img[0].get("data-original") or img[0].get("data-src") or img[0].get("data-lazyload") or img[0].get("src", "")) if img else ""
            name = a.get("title", "") or (img[0].get("alt", "") if img else "") or self._txt(a.xpath(".//text()"))
            if name: data.append({"vod_id": m.group(1), "vod_name": name, "vod_pic": self._pic(pic)})
        return data
    def homeContent(self, filter):
        self._deadline = time.time() + 11
        html = self._get(self.host + "/")
        return {"class": self.categories, "list": self._parse_list(html) or [self._diag(self._last_err)], "filters": {}}
    def categoryContent(self, tid, pg, filter, extend):
        self._deadline = time.time() + 11
        pg = str(pg or "1")
        url = f"{self.host}/vod/type/id/{tid}.html" if pg == "1" else f"{self.host}/vod/type/id/{tid}/page/{pg}.html"
        data = self._parse_list(self._get(url))
        if not data and pg == "1":
            data = [self._diag(self._last_err)]
            return {"page": 1, "pagecount": 1, "limit": 24, "total": 1, "list": data}
        return {"page": int(pg), "pagecount": 999 if data else int(pg), "limit": 24, "total": 9999 if data else 0, "list": data}
    def detailContent(self, ids):
        self._deadline = time.time() + 11
        result = []
        for vid in ids:
            html = self._get(f"{self.host}/vod/detail/id/{vid}.html")
            tree = etree.HTML(html) if html else None
            if tree is None:
                v = self._diag(self._last_err); v["vod_id"] = vid
                v["vod_play_from"] = "诊断"; v["vod_play_url"] = "提示$" + self.host + "/"
                result.append(v); continue
            name = self._txt(tree.xpath('//div[contains(@class,"breadcrumbs")]//span/text()')) or self._txt(tree.xpath('//div[contains(@class,"detail-info")]//li[1]/text()')) or vid
            pic = self._fix(self._txt(tree.xpath('//div[contains(@class,"detail-poster")]//img/@data-original')) or self._txt(tree.xpath('//div[contains(@class,"detail-poster")]//img/@data-src')) or self._txt(tree.xpath('//div[contains(@class,"detail-poster")]//img/@src')))
            tabs = tree.xpath('//ul[contains(@class,"ff-playurl-tab")]//li')
            lists = tree.xpath('//ul[contains(@class,"detail-play-list")]') or tree.xpath('//ul[contains(@class,"ff-playurl")]')
            sources, urls = [], []
            for i, ul in enumerate(lists):
                s = self._txt(tabs[i].xpath(".//text()")) if i < len(tabs) else f"线路{i+1}"
                eps = []
                for a in ul.xpath('.//a[contains(@href,"/vod/play/")]'):
                    t = self._txt(a.xpath(".//text()")) or a.get("title", "") or "播放"
                    u = self._fix(a.get("href", ""))
                    if u: eps.append(f"{t}${u}")
                if eps: sources.append(s or f"线路{i+1}"); urls.append("#".join(eps))
            if not urls:
                m = re.search(r'(/vod/play/id/%s/sid/\d+/nid/\d+\.html)' % vid, html)
                if m: sources.append("默认"); urls.append("在线播放$" + self._fix(m.group(1)))
            if not urls:
                sources, urls = ["诊断"], ["提示$" + self.host + "/"]
                name = name if name != vid else "⚠️ 暂无内容（点开看原因）"
            result.append({"vod_id": vid, "vod_name": name, "vod_pic": self._pic(pic), "vod_play_from": "$$$".join(sources), "vod_play_url": "$$$".join(urls), "vod_content": self._diag(self._last_err)["vod_content"] if sources == ["诊断"] else ""})
        return {"list": result}
    def searchContent(self, key, quick, pg="1"):
        self._deadline = time.time() + 11
        html = self._get(f"{self.host}/vod/search.html?wd={quote(key)}")
        lst = self._parse_list(html)
        return {"list": lst or ([self._diag("没搜到「%s」，也可能是站点没返回。" % key)] if int(pg or "1") == 1 else []), "page": int(pg or "1")}
    def playerContent(self, flag, id, vipFlags):
        url = id if str(id).startswith("http") else self._fix(id)
        if ".m3u8" in url or ".mp4" in url:
            return {"parse": 0, "url": url, "header": self.headers}
        self._deadline = time.time() + 11
        html = self._get(url)
        m = re.search(r'player_(?:aaaa|data)\s*=\s*(\{[^<]*\})', html or "")
        if m:
            try:
                pd = json.loads(m.group(1))
                media = str(pd.get("url") or "")
                enc = pd.get("encrypt")
                if enc in (2, "2") and media:
                    media = unquote(base64.b64decode(media).decode("ascii", "ignore"))
                elif enc in (1, "1") and media:
                    media = unquote(media)
                media = media.replace("\\/", "/")
                if media.startswith("http"):
                    return {"parse": 0, "url": media,
                            "header": {"User-Agent": self.headers["User-Agent"], "Referer": url}}
            except Exception:
                pass
        m = re.search(r'https?://[^\s"\'<>]+\.m3u8[^\s"\'<>]*', (html or "").replace("\\/", "/"))
        if m:
            return {"parse": 0, "url": m.group(0),
                    "header": {"User-Agent": self.headers["User-Agent"], "Referer": url}}
        return {"parse": 1, "url": url, "header": self.headers}