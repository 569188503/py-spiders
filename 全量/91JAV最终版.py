#!/usr/bin/python
import base64
import json
import time
import re
import requests
from urllib.parse import quote, urljoin
from base.spider import Spider

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    _HAS_CRYPTO = True
except Exception:
    _HAS_CRYPTO = False

class Spider(Spider):
    def __init__(self):
        # 巡查20261223: 壳未调init就调home/homeVideo时不崩(init零网络,壳再调init(extend)覆盖)
        try:
            self.init("")
        except Exception:
            pass
    def getName(self):
        return "91JAV"
    def init(self, extend=""):
        self.name = "91JAV"
        self.host = "https://cabin.zbywlcc.com"
        self.backup_hosts = ["https://born.zbywlcc.com", "https://d1nqsse6ono4lc.cloudfront.net"]
        self.shield = []
        self.readmes = ["https://gitlab.com/91JAV2/dz/-/raw/main/README.md", "https://gitlab.com/91jav1/dz/-/raw/main/README.md"]
        self._readme_done = False
        self._img_cache = {}
        self.aes_key = b"f5d965df75336270"
        self.aes_iv = b"97b60394abc2fbe1"
        if isinstance(extend, str) and extend.strip():
            s = extend.strip()
            if s.startswith("{"):
                try:
                    cfg = json.loads(s)
                    self.host = cfg.get("host", self.host)
                    self.backup_hosts = cfg.get("backup_hosts", []) or []
                    self.shield = cfg.get("shield", []) or []
                except Exception:
                    pass
            elif "://" in s:
                self.host = s
        self.headers = {"User-Agent": "Mozilla/5.0 (Linux; Android 10; SM-G981B) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36", "Referer": self.host + "/"}
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        self.themes = [("2", "角色剧情"), ("3", "中文字幕"), ("4", "制服诱惑"), ("5", "直接开啪"), ("6", "丝袜美腿"), ("7", "捆绑调教"), ("8", "多P群交"), ("10", "羞辱强暴"), ("11", "无码高清"), ("14", "乱伦伦理"), ("15", "人妻诱惑"), ("17", "网黄精选")]
        self.theme_sorts = [{"n": "近期最佳", "v": "hot"}, {"n": "今日更新", "v": "update"}, {"n": "最多观看", "v": "watch"}, {"n": "最高收藏", "v": "favorite"}]
        self.categories = [{"type_id": "/new", "type_name": "最新更新"}, {"type_id": "/theme/detail/3/update", "type_name": "中文字幕"}, {"type_id": "/theme/detail/11/hot", "type_name": "无码高清"}, {"type_id": "/theme", "type_name": "专题合集"}, {"type_id": "/actress/hot", "type_name": "热门女优"}]
        self.filters = {
            "/theme/detail/3/update": [{"key": "sort", "name": "排序", "value": self.theme_sorts}],
            "/theme/detail/11/hot": [{"key": "sort", "name": "排序", "value": self.theme_sorts}],
            "/theme": [{"key": "sort", "name": "排序", "value": [{"n": "预设排序", "v": "sort"}, {"n": "热度优先", "v": "check_num"}, {"n": "最多影片", "v": "count"}]}],
            "/actress/hot": [{"key": "sort", "name": "排序", "value": [{"n": "热度优先", "v": "hot"}, {"n": "最多影片", "v": "count"}]}],
        }
        self.tids = {"/new": "/new", "/theme": "/theme", "/actress/hot": "/actress/hot"}
        self._filters_actress = []
        for tid, name in self.themes:
            self.tids["/theme/detail/%s/update" % tid] = "/theme/detail/%s/update" % tid
            self.tids["/theme/detail/%s/hot" % tid] = "/theme/detail/%s/hot" % tid
    def _set_host(self, h):
        self.host = h.rstrip("/")
        self.headers["Referer"] = self.host + "/"
        self.session.headers.update(self.headers)
    def _hosts(self):
        return list(dict.fromkeys([self.host] + self.backup_hosts + self.shield))
    def _diag_card(self, what="列表失败"):
        return [{"vod_id": "diag", "vod_name": "91JAV 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + getattr(self, "_diag", ""))[:90]}]

    def _resolve_readme(self, deadline=None):
        """两份 README 并行读(共用时限);只抠候选域名不逐个探测,
        真伪由随后 _get 竞速真实列表判定。原串行 15+10xN 可达分钟级。"""
        if self._readme_done:
            return
        self._readme_done = True
        deadline = deadline or (time.time() + 6)

        def one(ru):
            try:
                r = requests.get(ru, headers=self.headers,
                                 timeout=max(0.5, min(5.0, deadline - time.time())), verify=False)
                return r.text if r.status_code == 200 else ""
            except Exception:
                return ""

        from concurrent.futures import ThreadPoolExecutor, as_completed
        ex = ThreadPoolExecutor(max_workers=2)
        texts = []
        try:
            futs = [ex.submit(one, ru) for ru in self.readmes]
            for f in as_completed(futs, timeout=max(0.5, deadline - time.time())):
                texts.append(f.result())
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False, cancel_futures=True)
        for txt in texts:
            for u in re.findall(r"https?://[^\s<>\"'\)]+", txt or ""):
                u = u.rstrip("/.,;")
                m = re.match(r"(https?://[^/]+)", u)
                if not m:
                    continue
                origin = m.group(1)
                if any(x in origin for x in ("gitlab", "t.me", "pm.me")):
                    continue
                if any(k in origin for k in ("zbywlcc", "cloudfront", "okknubyz", "gyqspl")) \
                        and origin not in self.backup_hosts and origin != self.host:
                    self.backup_hosts.append(origin)

    def _get(self, url, deadline=None):
        """候选域名并行竞速+共享总时限12s;真实页面(>1500字含站内标记)才算活。
        原串行 2轮x域名x20s + README串行探测,死域名时分钟级转圈。"""
        url = self._fix(url)
        deadline = deadline or (time.time() + 12)
        path = re.sub(r"^https?://[^/]+", "", url) if url.startswith("http") else url

        def race(hosts):
            from concurrent.futures import ThreadPoolExecutor, as_completed
            hosts = list(dict.fromkeys([h for h in hosts if h]))
            if not hosts or time.time() > deadline - 0.5:
                return ""
            def one(h):
                try:
                    r = requests.get(h + path, headers=self.headers,
                                     timeout=max(0.5, min(7.0, deadline - time.time())), verify=False)
                    r.encoding = r.apparent_encoding or "utf-8"
                    t = r.text or ""
                    if r.status_code == 200 and len(t) > 1500 and \
                            any(k in t for k in ("bind_video_img", "/videos/", "/theme/", "/actress/")):
                        return t, h
                except Exception:
                    pass
                return "", h
            ex = ThreadPoolExecutor(max_workers=min(8, len(hosts)))
            try:
                futs = [ex.submit(one, h) for h in hosts]
                for f in as_completed(futs, timeout=max(0.5, deadline - time.time())):
                    t, h = f.result()
                    if t:
                        if h != self.host:
                            self._set_host(h)
                        return t
            except Exception:
                pass
            finally:
                ex.shutdown(wait=False, cancel_futures=True)
            return ""

        html = race([self.host])  # 当前域名先单试,失败再全竞速(少打无谓请求)
        if html:
            return html
        if time.time() < deadline - 1:
            html = race([h for h in self._hosts() if h != self.host])
            if html:
                return html
        if time.time() < deadline - 3:
            before = list(self.backup_hosts)
            self._resolve_readme(deadline=min(deadline - 2, time.time() + 5))
            new = [h for h in self.backup_hosts if h not in before]
            if new:
                html = race(new + self._hosts())
                if html:
                    return html
        self._diag = "全部域名不可用/超时 " + ",".join(self._hosts())
        return ""

    def _fix(self, url):
        return urljoin(self.host + "/", (url or "").strip().replace("`", "").replace("\\/", "/"))
    def _aes_dec(self, data):
        if not data or not _HAS_CRYPTO:
            return b""
        try:
            return unpad(AES.new(self.aes_key, AES.MODE_CBC, self.aes_iv).decrypt(data), AES.block_size)
        except Exception:
            return b""
    def _pic(self, url):
        u = self._fix(url)
        if not u.startswith("http"):
            return u
        if "assets/images/categories" in u:
            return u
        b64 = base64.b64encode(u.encode()).decode()
        try:
            proxy = self.getProxyUrl() + "&url=" + b64 + "&type=img&f=cover.jpg"
        except Exception:
            proxy = ""
        if proxy and proxy.startswith("http"):
            return proxy
        return "localProxy?type=img&url=" + b64 + "&f=cover.jpg"
    def localProxy(self, param):
        if not param or str(param.get("type") or "") != "img":
            return [404, "text/plain", "", ""]
        try:
            u = base64.b64decode(str(param.get("url") or "")).decode("utf-8")
            if u in self._img_cache:
                return [200, "image/jpeg", self._img_cache[u], ""]
            r = self.session.get(u, headers={"User-Agent": self.headers.get("User-Agent", "Mozilla/5.0"), "Referer": self.host + "/"}, timeout=10, verify=False, proxies=self.session.proxies or None)
            data = r.content or b""
            if not data:
                return [404, "text/plain", "", ""]
            dec = self._aes_dec(data)
            if dec and (dec[:3] == b"\xff\xd8\xff" or dec[:4] == b"\x89PNG" or dec[:3] == b"GIF"):
                self._img_cache[u] = dec
                return [200, "image/jpeg", dec, ""]
            self._img_cache[u] = data
            return [200, "image/jpeg", data, ""]
        except Exception:
            return [500, "text/plain", "", ""]
    def _ext(self, extend):
        if isinstance(extend, dict):
            return extend
        if isinstance(extend, str) and extend.strip().startswith("{"):
            try:
                return json.loads(extend)
            except Exception:
                return {}
        return {}
    def _pagecount(self, html, pg):
        nums = []
        for m in re.finditer(r'<a[^>]*class="[^"]*page-link[^"]*"[^>]*href="([^"]*)"', html):
            mm = re.search(r"/(\d+)(?:[;?]|$)", m.group(1))
            if mm:
                nums.append(int(mm.group(1)))
        for m in re.finditer(r'<a[^>]*class="[^"]*page-link[^"]*"[^>]*>\s*(\d+)\s*</a>', html):
            nums.append(int(m.group(1)))
        nxt = re.search(r'<a[^>]*rel="next"[^>]*>', html) or ("下一页" in html)
        return max(nums + [pg + 1 if nxt else pg])
    def _list(self, html):
        out = []
        seen = set()
        for b in re.split(r'bind_video_img', html or "")[1:]:
            try:
                m = re.search(r'<a\s+href="([^"]*videos/[^"]+)"[^>]*>', b)
                if not m:
                    continue
                href = self._fix(m.group(1))
                if href in seen:
                    continue
                seen.add(href)
                im = re.search(r'<img[^>]*?(?:z-image-loader-url|data-src|src)="([^"]*)"', b)
                pic = self._pic(im.group(1)) if im else ""
                nm = re.search(r'<h3[^>]*class="[^"]*title[^"]*"[^>]*>\s*<a[^>]*>([^<]+)</a>', b)
                name = ""
                if nm:
                    name = re.sub(r"\s+", " ", nm.group(1)).strip()
                if not name:
                    am = re.search(r'<img[^>]*alt="([^"]*)"', b)
                    name = am.group(1) if am else ""
                if not name:
                    name = href.rsplit("/", 1)[-1]
                rm = re.search(r'<span class="label">([^<]+)</span>', b)
                remarks = rm.group(1) if rm else ""
                if "广告" in remarks:
                    remarks = ""
                out.append({"vod_id": href, "vod_name": name, "vod_pic": pic, "vod_remarks": remarks})
            except Exception:
                continue
        return out
    def _theme_list(self, html):
        out = []
        seen = set()
        for m in re.finditer(r'<a href="/theme/detail/(\d+)/([a-z]*)"[^>]*>\s*<div class="overlay"></div>\s*<img[^>]*src="([^"]*)"[^>]*alt="([^"]*)"(.*?)</a>', html, re.S):
            try:
                tid = m.group(1)
                if tid in seen:
                    continue
                seen.add(tid)
                name = m.group(4).strip()
                pic = self._fix(m.group(3))
                seg = m.group(5)
                cm = re.search(r'<span class="label">(\d+)\s*部影片</span>', seg)
                remarks = (cm.group(1) + " 部影片") if cm else ""
                out.append({"vod_id": "theme$" + tid, "vod_name": name, "vod_pic": pic, "vod_remarks": remarks, "vod_tag": "folder"})
            except Exception:
                continue
        return out
    def _actress_list(self, html):
        out = []
        seen = set()
        for m in re.finditer(r'<a href="/actress/detail/(\d+)/([a-z]+)"[^>]*>\s*<div class="media">(.*?)</a>', html, re.S):
            try:
                aid = m.group(1)
                if aid in seen:
                    continue
                seen.add(aid)
                if aid not in self._filters_actress:
                    self._filters_actress.append(aid)
                seg = m.group(3)
                nm = re.search(r'alt="([^"]*)"', seg)
                name = nm.group(1) if nm else "女优" + aid
                pm = re.search(r'z-image-loader-url="([^"]*)"', seg)
                pic = self._pic(pm.group(1)) if pm else ""
                cm = re.search(r'<span>(\d+)\s*部影片</span>', seg)
                remarks = (cm.group(1) + " 部影片") if cm else ""
                out.append({"vod_id": "actress$" + aid, "vod_name": name, "vod_pic": pic, "vod_remarks": remarks, "vod_tag": "folder"})
            except Exception:
                continue
        return out
    def homeContent(self, filter):
        fl = dict(self.filters)
        for t, n in self.themes:
            fl["theme$" + t] = [{"key": "sort", "name": "排序", "value": self.theme_sorts}]
        for t in self._filters_actress:
            fl["actress$" + t] = [{"key": "sort", "name": "排序", "value": [{"n": "近期最佳", "v": "hot"}, {"n": "今日更新", "v": "latest"}, {"n": "最多观看", "v": "watch"}, {"n": "最高收藏", "v": "favorite"}]}]
        items = self._list(self._get(self.host))
        return {"class": self.categories, "list": items or self._diag_card("首页失败"), "filters": fl}
    def homeVideoContent(self):
        return {"list": self._list(self._get(self.host + "/new"))}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        tid = str(tid)
        ex = self._ext(extend)
        sort = ex.get("sort", "") or ""
        if tid.startswith("theme$"):
            t = tid.split("$")[1]
            st = sort if sort in ("hot", "update", "watch", "favorite") else "update"
            ht = self._get(self.host + "/theme/detail/%s/%s/" % (t, st))
            items = self._list(ht)
            return {"page": pg, "pagecount": self._pagecount(ht, pg), "limit": len(items) or 24, "total": 0, "list": items or (self._diag_card() if pg == 1 else [])}
        if tid.startswith("actress$"):
            aid = tid.split("$")[1]
            st = sort if sort in ("hot", "latest", "watch", "favorite") else "latest"
            ht = self._get(self.host + "/actress/detail/%s/%s/" % (aid, st))
            items = self._list(ht)
            if "actress$" + aid not in self.filters:
                self.filters["actress$" + aid] = [{"key": "sort", "name": "排序", "value": [{"n": "近期最佳", "v": "hot"}, {"n": "今日更新", "v": "latest"}, {"n": "最多观看", "v": "watch"}, {"n": "最高收藏", "v": "favorite"}]}]
            return {"page": pg, "pagecount": self._pagecount(ht, pg), "limit": len(items) or 24, "total": 0, "list": items or (self._diag_card() if pg == 1 else [])}
        if tid == "/theme":
            st = sort if sort in ("sort", "check_num", "count") else "sort"
            ht = self._get(self.host + "/theme/%s" % st)
            items = self._theme_list(ht)
            return {"page": pg, "pagecount": pg, "limit": len(items) or 12, "total": len(items), "list": items or (self._diag_card() if pg == 1 else [])}
        if tid == "/actress/hot":
            st = sort if sort in ("hot", "count") else "hot"
            ht = self._get(self.host + "/actress/%s/" % st)
            items = self._actress_list(ht)
            return {"page": pg, "pagecount": self._pagecount(ht, pg) or 1, "limit": len(items) or 24, "total": 0, "list": items or (self._diag_card() if pg == 1 else [])}
        base = self.tids.get(tid, tid)
        if sort in ("hot", "update", "watch", "favorite"):
            base = re.sub(r"/(?:hot|update|watch|favorite)$", "/" + sort, base)
        url = self.host + base + (("/" + str(pg)) if pg > 1 else "/")
        ht = self._get(url)
        items = self._list(ht)
        return {"page": pg, "pagecount": self._pagecount(ht, pg), "limit": len(items) or 24, "total": 0, "list": items or (self._diag_card() if pg == 1 else [])}
    def detailContent(self, ids):
        out = []
        for vid in ids if isinstance(ids, list) else [ids]:
            try:
                sv = str(vid)
                if sv.startswith("theme$") or sv.startswith("actress$"):
                    continue
                url = self._fix(sv)
                html = self._get(url)
                title = ""
                pic = ""
                desc = ""
                tags = ""
                dur = ""
                v = re.search(r'<video[^>]*id="player"[^>]*>', html) or re.search(r'<video[^>]*class="[^"]*dplayer[^"]*"[^>]*>', html)
                if v:
                    tag = v.group(0)
                    tm = re.search(r'data-video_title="([^"]*)"', tag)
                    if tm:
                        title = tm.group(1)
                    pm = re.search(r'data-src="([^"]*)"', tag)
                    if pm:
                        pic = pm.group(1)
                    tg = re.search(r'data-video_tag_name="([^"]*)"', tag)
                    if tg:
                        tags = tg.group(1)
                if not title:
                    hm = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.S) or re.search(r'<h2[^>]*>(.*?)</h2>', html, re.S)
                    if hm:
                        title = re.sub(r"<[^>]+>", "", hm.group(1)).strip()
                if not title:
                    title = sv
                if not pic:
                    pm = re.search(r'<img[^>]*?z-image-loader-url="([^"]*)"', html)
                    if pm:
                        pic = pm.group(1)
                jd = re.search(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S)
                if jd:
                    m2 = re.search(r'"description"\s*:\s*"([^"]+)"', jd.group(1))
                    if m2:
                        desc = m2.group(1)
                    m2 = re.search(r'"duration"\s*:\s*"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?"', jd.group(1))
                    if m2:
                        hh = int(m2.group(1) or 0)
                        mm = int(m2.group(2) or 0)
                        ss = int(m2.group(3) or 0)
                        dur = ("%02d:%02d:%02d" % (hh, mm, ss)) if hh else ("%02d:%02d" % (mm, ss))
                if not desc:
                    m2 = re.search(r'<meta[^>]*name="description"[^>]*content="([^"]*)"', html)
                    if m2:
                        desc = m2.group(1)
                desc = (desc or "")[:500]
                remarks = " ".join(x for x in [dur, tags] if x)
                out.append({"vod_id": sv, "vod_name": title, "vod_pic": self._pic(pic), "vod_content": desc, "vod_remarks": remarks, "vod_play_from": "91JAV", "vod_play_url": "正片$" + sv})
            except Exception:
                continue
        return {"list": out}
    def searchContent(self, key, quick, pg="1"):
        try:
            html = self._get(self.host + "/cn/search/" + quote(str(key)))
            i = html.find('list_videos_common_videos_list')
            if i >= 0:
                j = html.find("</section>", i)
                if j > i:
                    html = html[i:j]
            items = self._list(html)
            return {"list": items or self._diag_card("搜索无结果/失败"), "page": int(pg)}
        except Exception:
            return {"list": self._diag_card("搜索失败"), "page": int(pg)}
    def _m3u8(self, body):
        m = re.search(r'var\s+hlsUrl\s*=\s*["\']([^"\']+)', body)
        if m:
            return m.group(1).replace("&amp;", "&")
        ms = re.findall(r'https?://[^"\'\s<>]+\.(?:m3u8|mp4)[^"\'\s<>]*', body, re.I)
        if ms:
            return ms[0].replace("&amp;", "&")
        return ""
    def _probe(self, url, deadline=None):
        try:
            _to = 6 if deadline is None else max(0.5, min(6.0, deadline - time.time()))
            r = self.session.get(url, headers={**self.headers, "Range": "bytes=0-4096"}, timeout=_to, verify=False, stream=True, proxies=self.session.proxies or None)
            data = next(r.iter_content(4096), b"")
            if r.ok and b"#EXTM3U" in data:
                return r.url
            if r.ok and ("video/" in r.headers.get("Content-Type", "").lower() or data[4:12].find(b"ftyp") >= 0):
                return r.url
        except Exception:
            pass
        return ""
    def playerContent(self, flag, id, vipFlags):
        last = ""
        hd = dict(self.headers)
        deadline = time.time() + 13
        for h in self._hosts():
            if time.time() > deadline - 1:
                break
            try:
                u = id if str(id).startswith("http") else h + str(id)
                if str(u).endswith(".m3u8") or ".m3u8?" in str(u) or str(u).endswith(".mp4"):
                    ok = self._probe(u, deadline)
                    if ok:
                        return {"parse": 0, "url": ok, "header": hd}
                    last = u
                    continue
                for attempt in range(2):
                    body = self._get(u, deadline)
                    url = self._m3u8(body)
                    if url:
                        url = url if url.startswith("http") else h + url
                        ok = self._probe(url, deadline)
                        if ok:
                            return {"parse": 0, "url": ok, "header": hd}
                        last = url
                    else:
                        break
            except Exception:
                continue
        return {"parse": 0 if last.startswith("http") else 1, "url": last, "header": hd}