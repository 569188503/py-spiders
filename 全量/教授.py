#!/usr/bin/python
# -*- coding: utf-8 -*-
import json
import time
import re
import requests
import urllib3
from urllib.parse import quote, unquote
from concurrent.futures import ThreadPoolExecutor, as_completed
from base.spider import Spider

class Spider(Spider):
    def getName(self):
        return "教授"

    def init(self, extend=""):
        self.hosts = [
            "https://zrq.jsaa100.vip:8601",
            "https://zrq.jsaa100.vip",
            "https://jsaa100.vip:8601",
        ]
        self.host = self.hosts[0]
        self.ua = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120.0 Mobile Safari/537.36"
        self.t = "260210"
        self.group = {}
        self.css = ""
        self.path = ""
        self.domain = ""
        self.img_cache = {}
        self.headers = {
            "User-Agent": self.ua,
            "Referer": self.host + "/",
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
        }
        self.s = requests.Session()
        self.s.headers.update(self.headers)
        self.page_size = 24
        self.real_pic_count = 999
        self.workers = 6
        self.dk = {
            "e": "P", "w": "D", "T": "y", "+": "J", "l": "!", "t": "L", "E": "E",
            "@": "2", "d": "a", "b": "%", "q": "l", "X": "v", "~": "R", "5": "r",
            "&": "X", "C": "j", "]": "F", "a": ")", "^": "m", ",": "~", "}": "1",
            "x": "C", "c": "(", "G": "@", "h": "h", ".": "*", "L": "s", "=": ":",
            "p": "g", "I": "Q", "1": "7", "_": "u", "K": "6", "F": "t", "2": "n",
            "8": "=", "k": "G", "Z": "]", ")": "b", "P": "}", "B": "U", "S": "k",
            "6": "i", "g": ":", "N": "N", "i": "S", "%": "+", "-": "Y", "?": "|",
            "4": "z", "*": "-", "3": "^", "[": "{", "(": "c", "u": "B", "y": "M",
            "U": "Z", "H": "[", "z": "K", "9": "H", "7": "f", "R": "x", "v": "&",
            "!": ";", "M": "_", "Q": "9", "Y": "e", "o": "4", "r": "A", "m": ".",
            "O": "o", "V": "W", "J": "p", "f": "d", ":": "q", "{": "8", "W": "I",
            "j": "?", "n": "5", "s": "3", "|": "T", "A": "V", "D": "w", ";": "O"
        }
        self._dl = 0
        self._group_tried = 0
        # init 轻量: 域名竞速/group 拉取懒加载到首次业务调用

    def _begin(self, budget=12, soft=False):
        if soft and getattr(self, '_dl', 0) > time.time():
            return
        self._dl = time.time() + budget
    def _remain(self):
        dl = getattr(self, '_dl', 0)
        return max(0.0, dl - time.time()) if dl else 12.0
    def _diag(self, msg, pg=1):
        return {'list': [{'vod_id': 'diagnostic', 'vod_name': '⚠ 教授 暂无内容/加载失败', 'vod_pic': '', 'vod_remarks': msg}], 'page': pg, 'pagecount': 1, 'limit': 1, 'total': 1}

    def isVideoFormat(self, url):
        return url.endswith(".m3u8") or url.endswith(".mp4") or ".m3u8" in url or ".mp4" in url

    def manualVideoCheck(self):
        return True

    def homeContent(self, filter):
        self._begin(12)
        self._load_group()
        data = self._json_path("/index.json?" + self.t)
        idx = data.get("index_videos", {})
        vals = list(idx.values()) if isinstance(idx, dict) else idx if isinstance(idx, list) else []
        classes = []
        videos = []
        for x in vals:
            if not isinstance(x, dict):
                continue
            tid = str(x.get("id", ""))
            name = self._dec(x.get("name") or x.get("title") or tid)
            if tid and name and "推荐" not in name and tid not in ["0", "1", "recommend", "tj"]:
                classes.append({"type_id": tid, "type_name": name})
            if "推荐" not in name and tid not in ["0", "1", "recommend", "tj"]:
                videos += self._arr(x.get("videos"))
        if not videos and classes:
            videos = self._raw_category(classes[0]["type_id"], 1)
        lst = self._vods(videos[:self.page_size])
        if not lst:
            lst = self._diag("首页无返回：域名/网络异常，稍后重试或检查 VPN")["list"]
        return {"class": classes, "filters": {}, "list": lst}

    def homeVideoContent(self):
        return []

    def categoryContent(self, tid, pg, filter, extend):
        self._begin(12)
        if str(tid) in ["0", "1", "recommend", "tj"]:
            return self._diag("该分类无内容，请选其他分类", int(pg)) if int(pg) <= 1 else {"page": int(pg), "pagecount": int(pg), "limit": 0, "total": 0, "list": []}
        self._load_group()
        data = self._json_path("/type/" + str(tid) + "_" + str(pg) + ".json?" + self.t)
        box = data.get("data", data) if isinstance(data, dict) else {}
        arr = self._arr(box.get("videos") or box.get("list") or box.get("data"))
        pc = int(box.get("page_count") or box.get("pagecount") or 999)
        if not arr and int(pg) <= 1:
            return self._diag("分类无返回：域名/网络异常，稍后重试或检查 VPN", int(pg))
        return {
            "page": int(pg),
            "pagecount": pc if arr else int(pg),
            "limit": len(arr[:self.page_size]),
            "total": pc * len(arr) if arr else 0,
            "list": self._vods(arr[:self.page_size])
        }

    def detailContent(self, ids):
        self._begin(12)
        self._load_group()
        vid = str(ids[0])
        data = self._json_path("/video/" + vid + ".json?" + self.t)
        v = data.get("video", data) if isinstance(data, dict) else {}
        if not v or not (v.get("title") or v.get("name")):
            return self._diag("详情无返回：域名/网络异常，稍后重试")
        sid = str(v.get("serial_number") or vid)
        name = self._dec(v.get("title") or v.get("name") or vid)
        remarks = str(v.get("date") or v.get("second") or "")
        genres = v.get("genres", [])
        acts = v.get("actresses", [])
        type_name = ",".join([self._dec(i.get("name", "")) if isinstance(i, dict) else self._dec(i) for i in genres]) if isinstance(genres, list) else ""
        actor = ",".join([self._dec(i.get("name", "")) if isinstance(i, dict) else self._dec(i) for i in acts]) if isinstance(acts, list) else ""
        vod = {
            "vod_id": vid,
            "vod_name": name,
            "vod_pic": self._img(sid),
            "type_name": type_name,
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": remarks,
            "vod_actor": actor,
            "vod_director": "",
            "vod_content": name,
            "vod_play_from": "zrq",
            "vod_play_url": name + "$" + sid
        }
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        return self.searchContentPage(key, quick, pg)

    def searchContentPage(self, key, quick, pg):
        self._begin(12)
        self._load_group()
        data = self._json_path("/search.json?search=" + quote(key) + "&page=" + str(pg))
        box = data.get("data", data) if isinstance(data, dict) else data
        arr = self._arr(box.get("videos") or box.get("list") or box.get("data") if isinstance(box, dict) else box)
        if not arr and int(pg) <= 1:
            return self._diag("未找到「%s」或搜索无返回：换词或稍后重试" % key, int(pg))
        return {"page": int(pg), "pagecount": 999 if arr else int(pg), "limit": len(arr[:self.page_size]), "total": 999999, "list": self._vods(arr[:self.page_size])}

    def playerContent(self, flag, id, vipFlags):
        self._begin(12)
        self._load_group()
        sid = str(id).strip()

        play_headers = dict(self.headers)
        play_headers.update({
            "Accept": "*/*",
            "Accept-Encoding": "gzip, deflate, br",
            "Origin": self.host,
            "sec-fetch-dest": "empty",
            "sec-fetch-mode": "cors",
            "sec-fetch-site": "cross-site"
        })

        try:
            data = self._json_path("/video/" + sid + ".json?" + self.t)
            v = data.get("video", data) if isinstance(data, dict) else {}
            real_url = (v.get("play_url") or 
                       v.get("m3u8") or 
                       v.get("url") or 
                       v.get("video_url") or
                       v.get("playUrl") or
                       v.get("source"))
            if real_url and isinstance(real_url, str) and real_url.startswith("http"):
                return {"parse": 0, "playUrl": "", "url": real_url, "header": play_headers}
        except Exception as e:
            print(f"[player] API获取播放地址失败: {e}")

        domains = []
        for key in ["novel_domain", "index_domain", "play_domain", "m3u8_domain", "video_domain"]:
            d = self.group.get(key)
            if d and isinstance(d, str) and d.startswith("http"):
                domains.append(d.rstrip("/"))
        if not domains:
            domains = [
                "https://jsqp.wcyqdfy.com",
                "https://jsqp.jsaa100.vip",
                "https://play.jsaa100.vip",
            ]

        url_patterns = [
            "/m3u8/{sid}/index_domain.m3u8",
            "/m3u8/{sid}/index.m3u8",
            "/m3u8/{sid}/master.m3u8",
            "/video/{sid}/index.m3u8",
            "/play/{sid}.m3u8",
            "/{sid}/index.m3u8",
        ]

        # 域名×路径并行竞速 HEAD, 第一个 200 胜出 (原串行最坏 18×5s)
        cands = [d + pat.replace("{sid}", sid) + "?" + self.t
                 for d in domains for pat in url_patterns]
        def _head(u):
            try:
                r = self.s.head(u, headers=play_headers, timeout=min(4, max(1, self._remain())),
                                verify=False, allow_redirects=True)
                return u if r.status_code in (200, 206, 301, 302, 307, 308) else ""
            except Exception:
                return ""
        ex = ThreadPoolExecutor(max_workers=8)
        try:
            futs = [ex.submit(_head, u) for u in cands]
            for fut in as_completed(futs, timeout=max(1, self._remain())):
                try:
                    u = fut.result()
                except Exception:
                    u = ""
                if u:
                    return {"parse": 0, "playUrl": "", "url": u, "header": play_headers}
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False)

        default_domain = domains[0] if domains else "https://jsqp.wcyqdfy.com"
        default_url = default_domain + "/m3u8/" + sid + "/index_domain.m3u8?" + self.t

        return {
            "parse": 1,
            "playUrl": "",
            "url": default_url,
            "header": play_headers
        }

    def localProxy(self, param):
        url = unquote(param.get("url", ""))
        if not url:
            return [404, "text/plain", ""]
        try:
            r = requests.get(url, headers=self.headers, timeout=8, verify=False)
            if r.status_code != 200 or not r.content:
                return [502, 'text/plain', b'cover fetch failed']
            b = bytes([x ^ 0x88 for x in r.content])
            mime = "image/jpeg"
            if b[:8].startswith(b"\x89PNG"):
                mime = "image/png"
            elif b[:4] == b"RIFF":
                mime = "image/webp"
            return [200, mime, b]
        except Exception:
            return [500, "text/plain", ""]

    def _raw_category(self, tid, pg):
        data = self._json_path("/type/" + str(tid) + "_" + str(pg) + ".json?" + self.t)
        box = data.get("data", data) if isinstance(data, dict) else {}
        return self._arr(box.get("videos") or box.get("list") or box.get("data"))

    def _load_group(self):
        if self.group:
            return
        if time.time() - getattr(self, "_group_tried", 0) < 60 and getattr(self, "_group_tried", 0):
            return  # 刚失败过, 别每张封面重试一遍
        self._group_tried = time.time()
        self._begin(12, soft=True)
        def _try(h):
            g = self._json(h + "/data.json?0571")
            return (h, g) if isinstance(g, dict) and g else None
        win = None
        ex = ThreadPoolExecutor(max_workers=len(self.hosts))
        try:
            futs = [ex.submit(_try, h) for h in self.hosts]
            for fut in as_completed(futs, timeout=max(1, self._remain())):
                try:
                    win = fut.result()
                except Exception:
                    win = None
                if win:
                    break
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False)
        if win:
            h, g = win
            self.group = g
            self.host = h
            self.css = str(self.group.get("css_domain") or self.host).rstrip("/")
            self.path = str(self.group.get("path") or "").strip("/")
            self.domain = str(self.group.get("novel_domain") or self.group.get("index_domain") or self.host).strip("/")
            self.headers["Referer"] = self.host + "/"
            self.s.headers.update(self.headers)
            return
        self.group = {}

    def _json_path(self, path):
        """主域名优先; 空响应时其余候选域名并行竞速同一路径, 真实 JSON 胜出并记住。"""
        data = self._json(self.host + path)
        if data:
            return data
        alts = [h for h in self.hosts if h != self.host]
        if not alts or self._remain() < 1:
            return {}
        ex = ThreadPoolExecutor(max_workers=len(alts))
        try:
            futs = {ex.submit(self._json, h + path): h for h in alts}
            for fut in as_completed(futs, timeout=max(1, self._remain())):
                try:
                    d = fut.result()
                except Exception:
                    d = {}
                if d:
                    self.host = futs[fut]
                    return d
        except Exception:
            pass
        finally:
            ex.shutdown(wait=False)
        return {}

    def _vods(self, arr):
        arr = [x for x in arr if isinstance(x, dict)]
        return [self._vod(x) for x in arr]

    def _vod(self, x, pics=None):
        vid = str(x.get("id") or x.get("vod_id") or "")
        sid = str(x.get("serial_number") or vid)
        name = self._dec(x.get("title") or x.get("name") or vid)
        pic = pics.get(sid) if isinstance(pics, dict) else ""
        if not pic:
            pic = self._img(sid)
        return {"vod_id": vid, "vod_name": name, "vod_pic": pic, "vod_remarks": str(x.get("date") or x.get("second") or "")}

    def _pic_url(self, sid):
        self._load_group()
        pic = str(self.group.get("pic_domain") or "https://jsqp.wcyqdfy.com").rstrip("/")
        return pic + "/pic/" + str(sid) + "/thumbnail.css" if pic and sid else ""

    def _img(self, sid):
        if sid in self.img_cache:
            return self.img_cache[sid]
        src = self._pic_url(sid)
        if not src:
            return self._placeholder()
        url = self.getProxyUrl() + "&url=" + quote(src) + "&f=cover.jpg"
        if len(self.img_cache) < 120:
            self.img_cache[sid] = url
        return url

    def _arr(self, x):
        if isinstance(x, list):
            return x
        if isinstance(x, dict):
            return list(x.values())
        return []

    def _placeholder(self):
        return (self.css + "/" + self.path + "/images/load320.png?0507").replace("//images", "/images") if self.css else "https://inews.gtimg.com/newsapp_ls/0/13263837859/0"

    def _json(self, url):
        s = self._get(url).strip()
        if not s:
            return {}
        s = self._obj(s) if s.startswith("var ") or s.find("{") > 0 else s
        try:
            return json.loads(s)
        except Exception:
            return {}

    def _obj(self, s):
        a = s.find("{")
        if a < 0:
            return s
        q = False
        esc = False
        dep = 0
        for i, ch in enumerate(s[a:], a):
            if q:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    q = False
            else:
                if ch == '"':
                    q = True
                elif ch == "{":
                    dep += 1
                elif ch == "}":
                    dep -= 1
                    if dep == 0:
                        return s[a:i+1]
        return s[a:]

    def _get(self, url):
        try:
            r = self.s.get(url, timeout=min(8, max(1, self._remain())), verify=False)
            if r.status_code != 200:
                return ""
            r.encoding = "utf-8"
            return r.text
        except Exception:
            return ""

    def _dec(self, s):
        s = "".join([self.dk.get(i, i) for i in str(s or "")])
        def f(m):
            try:
                return chr(int(m.group(1)))
            except Exception:
                return m.group(0)
        return re.sub(r"&#(\d+);?", f, s).strip()
