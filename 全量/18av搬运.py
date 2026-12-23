# -*- coding: utf-8 -*-
# 18av.pw / 18AV 系列  TVBox/FongMi base.spider (Python 3)

import re, sys, time, base64
from concurrent.futures import ThreadPoolExecutor, as_completed
from urllib.parse import urljoin, quote
sys.path.append('..')
from base.spider import Spider


class _AES:
    S = [0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,0xe7,0xc8,0x37,0x6d,0x8d,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16]
    SI = [0x52,0x09,0x6a,0xd5,0x30,0x36,0xa5,0x38,0xbf,0x40,0xa3,0x9e,0x81,0xf3,0xd7,0xfb,0x7c,0xe3,0x39,0x82,0x9b,0x2f,0xff,0x87,0x34,0x8e,0x43,0x44,0xc4,0xde,0xe9,0xcb,0x54,0x7b,0x94,0x32,0xa6,0xc2,0x23,0x3d,0xee,0x4c,0x95,0x0b,0x42,0xfa,0xc3,0x4e,0x08,0x2e,0xa1,0x66,0x28,0xd9,0x24,0xb2,0x76,0x5b,0xa2,0x49,0x6d,0x8b,0xd1,0x25,0x72,0xf8,0xf6,0x64,0x86,0x68,0x98,0x16,0xd4,0xa4,0x5c,0xcc,0x5d,0x65,0xb6,0x92,0x6c,0x70,0x48,0x50,0xfd,0xed,0xb9,0xda,0x5e,0x15,0x46,0x57,0xa7,0x8d,0x9d,0x84,0x90,0xd8,0xab,0x00,0x8c,0xbc,0xd3,0x0a,0xf7,0xe4,0x58,0x05,0xb8,0xb3,0x45,0x06,0xd0,0x2c,0x1e,0x8f,0xca,0x3f,0x0f,0x02,0xc1,0xaf,0xbd,0x03,0x01,0x13,0x8a,0x6b,0x3a,0x91,0x11,0x41,0x4f,0x67,0xdc,0xea,0x97,0xf2,0xcf,0xce,0xf0,0xb4,0xe6,0x73,0x96,0xac,0x74,0x22,0xe7,0xad,0x35,0x85,0xe2,0xf9,0x37,0xe8,0x1c,0x75,0xdf,0x6e,0x47,0xf1,0x1a,0x71,0x1d,0x29,0xc5,0x89,0x6f,0xb7,0x62,0x0e,0xaa,0x18,0xbe,0x1b,0xfc,0x56,0x3e,0x4b,0xc6,0xd2,0x79,0x20,0x9a,0xdb,0xc0,0xfe,0x78,0xcd,0x5a,0xf4,0x1f,0xdd,0xa8,0x33,0x88,0x07,0xc7,0x31,0xb1,0x12,0x10,0x59,0x27,0x80,0xec,0x5f,0x60,0x51,0x7f,0xa9,0x19,0xb5,0x4a,0x0d,0x2d,0xe5,0x7a,0x9f,0x93,0xc9,0x9c,0xef,0xa0,0xe0,0x3b,0x4d,0xae,0x2a,0xf5,0xb0,0xc8,0xeb,0xbb,0x3c,0x83,0x53,0x99,0x61,0x17,0x2b,0x04,0x7e,0xba,0x77,0xd6,0x26,0xe1,0x69,0x14,0x63,0x55,0x21,0x0c,0x7d]
    RCON = [0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36]

    @staticmethod
    def _xtime(a): return (((a << 1) ^ 0x1B) & 0xFF) if (a & 0x80) else ((a << 1) & 0xFF)

    @classmethod
    def _expand(cls, key):
        w = list(key)
        for i in range(4, 44):
            t = w[(i - 1) * 4:(i - 1) * 4 + 4]
            if i % 4 == 0: t = [cls.S[t[1]] ^ cls.RCON[i // 4 - 1], cls.S[t[2]], cls.S[t[3]], cls.S[t[0]]]
            for j in range(4): w.append(w[(i - 4) * 4 + j] ^ t[j])
        return w

    @classmethod
    def _mul(cls, a, b):
        p = 0
        for _ in range(8):
            if b & 1: p ^= a
            a = cls._xtime(a)
            b >>= 1
        return p & 0xFF

    @classmethod
    def _decrypt_block(cls, rk, block):
        s = list(block)
        for i in range(16): s[i] ^= rk[160 + i]
        for rnd in range(9, 0, -1):
            s[1], s[5], s[9], s[13] = s[13], s[1], s[5], s[9]
            s[2], s[6], s[10], s[14] = s[10], s[14], s[2], s[6]
            s[3], s[7], s[11], s[15] = s[7], s[11], s[15], s[3]
            s = [cls.SI[b] for b in s]
            off = rnd * 16
            for i in range(16): s[i] ^= rk[off + i]
            for c in range(4):
                i = c * 4
                a, b, d, e = s[i], s[i+1], s[i+2], s[i+3]
                s[i] = cls._mul(a,0x0e)^cls._mul(b,0x0b)^cls._mul(d,0x0d)^cls._mul(e,0x09)
                s[i+1] = cls._mul(a,0x09)^cls._mul(b,0x0e)^cls._mul(d,0x0b)^cls._mul(e,0x0d)
                s[i+2] = cls._mul(a,0x0d)^cls._mul(b,0x09)^cls._mul(d,0x0e)^cls._mul(e,0x0b)
                s[i+3] = cls._mul(a,0x0b)^cls._mul(b,0x0d)^cls._mul(d,0x09)^cls._mul(e,0x0e)
        s[1], s[5], s[9], s[13] = s[13], s[1], s[5], s[9]
        s[2], s[6], s[10], s[14] = s[10], s[14], s[2], s[6]
        s[3], s[7], s[11], s[15] = s[7], s[11], s[15], s[3]
        s = [cls.SI[b] for b in s]
        for i in range(16): s[i] ^= rk[i]
        return bytes(s)

    @classmethod
    def decrypt_cbc(cls, data, key, iv):
        rk = cls._expand(list(key))
        out = bytearray()
        prev = iv
        for i in range(0, len(data), 16):
            block = data[i:i+16]
            dec = cls._decrypt_block(rk, block)
            out.extend(bytes(dec[j] ^ prev[j] for j in range(16)))
            prev = block
        pad = out[-1]
        if 1 <= pad <= 16 and all(x == pad for x in out[-pad:]): out = out[:-pad]
        return bytes(out)


class Spider(Spider):
    def init(self, extend=""):
        self.HOSTS = ["https://www.18av.ws", "https://www.18av.pw", "https://www.18av01.net", "https://www.18av.nl"]
        if extend and str(extend).startswith("http"):
            self.HOSTS.insert(0, str(extend).rstrip("/"))
        self.host = self.HOSTS[0]
        self.headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                        "Referer": self.host + "/enter",
                        "Accept-Language": "zh-CN,zh;q=0.9",
                        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        self._play_cache = {}
        self._alive_hosts = []

    def getName(self): return "18AV"

    def _mark_alive(self, h):
        if h and h in self._alive_hosts:
            self._alive_hosts.remove(h)
        if h:
            self._alive_hosts.insert(0, h)
            self._alive_hosts = self._alive_hosts[:5]
            self.host = h
            self.headers["Referer"] = h + "/enter"

    def _ordered_hosts(self):
        seen = set()
        ordered = []
        for h in ([self.host] if self.host else []) + self._alive_hosts + self.HOSTS:
            if h and h not in seen:
                seen.add(h)
                ordered.append(h)
        return ordered

    def _fetch_one(self, h, path, timeout=3):
        url = path if str(path).startswith("http") else h.rstrip("/") + "/" + str(path).lstrip("/")
        try:
            headers = self.headers.copy()
            headers["Referer"] = h + "/enter"
            r = self.fetch(url, headers=headers, timeout=timeout, allow_redirects=True)
            if getattr(r, "status_code", 200) >= 500:
                return None
            text = r.text if hasattr(r, "text") else r.content.decode("utf-8", errors="ignore")
            if "Just a moment" in text or "cf_chl" in text or "Attention Required" in text or len(text) < 800 or ("站点维护中" in text and len(text) < 3000):
                return None
            return (text, h)
        except Exception:
            return None

    def _diag_card(self, what="列表失败"):
        return [{"vod_id": "diag", "vod_name": "18AV 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + getattr(self, "_diag", ""))[:90]}]

    def _request(self, path, deadline=None):
        # 共享总时限 12s;胜出即走不等慢域名(原 with 会等全部 future)
        deadline = deadline or (time.time() + 12)
        hosts = self._ordered_hosts()
        prefer = [h for h in ([self.host] if self.host else []) + self._alive_hosts if h][:3]
        batches = [prefer] if prefer else []
        rest = [h for h in hosts if h not in prefer][:8] or hosts
        batches += [rest[i:i + 4] for i in range(0, len(rest), 4)]
        for batch in batches:
            left = deadline - time.time()
            if left <= 0.5:
                break
            ex = ThreadPoolExecutor(max_workers=len(batch))
            try:
                futures = [ex.submit(self._fetch_one, h, path, min(4, left)) for h in batch]
                for f in as_completed(futures, timeout=max(0.5, deadline - time.time())):
                    res = f.result()
                    if res:
                        self._mark_alive(res[1])
                        return res
            except Exception:
                pass
            finally:
                ex.shutdown(wait=False, cancel_futures=True)
        self._diag = "全部域名不可用/超时 " + ",".join(hosts)
        raise Exception("所有HOST不可用")

    def _get(self, path):
        return self._request(path)[0]

    def _pagecount(self, html, pg):
        pg = int(pg) if pg.isdigit() else 1
        if html:
            nums = re.findall(r'href=["\']([^"\']*/(\d+)\.html)["\']', html)
            if nums:
                pg = max(int(x[1]) for x in nums)
        return pg

    def homeContent(self, filter):
        classes = [
            {"type_name": "中文字幕", "type_id": "chinese"},
            {"type_name": "有碼AV", "type_id": "censored"},
            {"type_name": "素人AV", "type_id": "amateur"},
            {"type_name": "無碼破解", "type_id": "reducing"},
            {"type_name": "H動畫", "type_id": "animation"},
            {"type_name": "國產自拍", "type_id": "dt"},
            {"type_name": "📌類別清單", "type_id": "categorylist"},
            {"type_name": "📌每日更新", "type_id": "news"},
            {"type_name": "自定義詞條", "type_id": "custom"},
        ]
        filters = {
            "reducing": {
                "key": "sub",
                "name": "類型",
                "value": [
                    {"n": "无码AV", "v": "uncensored_list/all"},
                    {"n": "一本道", "v": "uncensored_makersr/32/一本道(1pondo)"},
                    {"n": "Caribbeancom", "v": "uncensored_makersr/30/カリビアンコム(Caribbeancom)"},
                    {"n": "Caribbeancompr", "v": "uncensored_makersr/40/カリビアンコムPPV(Caribbeancompr)"},
                    {"n": "10musume", "v": "uncensored_makersr/31/天然むすめ(10musume)"},
                    {"n": "HEYZO", "v": "uncensored_makersr/17/HEYZO"},
                    {"n": "東京熱", "v": "uncensored_makersr/29/東京熱(Tokyo Hot)"},
                    {"n": "Gachinco", "v": "uncensored_makersr/35/ガチん娘！(Gachinco)"},
                    {"n": "pacopacomama", "v": "uncensored_makersr/36/パコパコママ(pacopacomama)"},
                    {"n": "エッチな4610", "v": "uncensored_makersr/34/エッチな4610"},
                    {"n": "人妻斬り0930", "v": "uncensored_makersr/38/人妻斬り0930"},
                    {"n": "エッチな0930", "v": "uncensored_makersr/39/エッチな0930"},
                    {"n": "XXX-AV", "v": "uncensored_makersr/126/トリプルエックス (XXX-AV)"},
                ]
            },
            "animation": {
                "key": "sub",
                "name": "類型",
                "value": [
                    {"n": "H动漫", "v": "animation_list/all"},
                    {"n": "H有碼動畫", "v": "CensoredAnimation_list/all"},
                    {"n": "H無碼動畫", "v": "UncensoredAnimation_list/all"},
                    {"n": "H_3D動畫", "v": "tdAnimation_list/all"},
                ]
            },
            "custom": {
                "key": "sub",
                "name": "關鍵詞",
                "value": [
                    {"n": "春药", "v": "春药"},
                    {"n": "人妻", "v": "人妻"},
                    {"n": "轮奸", "v": "轮奸"},
                    {"n": "媚药", "v": "媚药"},
                    {"n": "精油", "v": "精油"},
                    {"n": "按摩", "v": "按摩"},
                ]
            },
        }
        return {"class": classes, "filters": filters}

    def homeVideoContent(self):
        try:
            lst = self._parse_list(self._get("/enter"))
        except Exception:
            lst = []
        return {"list": lst or [{"vod_id": "diag", "vod_name": "18av搬运 诊断", "vod_pic": "", "vod_remarks": "首页推荐空,多半要挂VPN,进分类看诊断"}]}

    def categoryContent(self, tid, pg, filter, extend):
        pg = str(pg)
        try:
            if isinstance(tid, str) and tid.startswith("folder$"):
                folder_val = tid.split("$", 1)[1]
                if folder_val.startswith("category_"):
                    extend = extend or {}
                    extend["sub"] = folder_val
                    tid = "categorylist"
                elif folder_val.startswith("news_"):
                    extend = extend or {}
                    extend["sub"] = folder_val
                    tid = "news"
            elif isinstance(tid, str) and tid.startswith("category_"):
                extend = extend or {}
                extend["sub"] = tid
                tid = "categorylist"
            elif isinstance(tid, str) and tid.startswith("news_"):
                extend = extend or {}
                extend["sub"] = tid
                tid = "news"

            if tid == "chinese":
                path = f"/zh/chinese_list/all/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    if pg == "1":
                        html = self._get("/zh/chinese_random/all/index.html")
                    else:
                        return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                pagecount = self._pagecount(html, pg)
                return {"list": videos, "page": pg, "pagecount": pagecount, "limit": 24, "total": 99999}

            elif tid == "censored":
                path = f"/zh/censored_list/all/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    if pg == "1":
                        html = self._get("/zh/censored_random/all/index.html")
                    else:
                        return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                pagecount = self._pagecount(html, pg)
                return {"list": videos, "page": pg, "pagecount": pagecount, "limit": 24, "total": 99999}

            elif tid == "amateur":
                path = f"/zh/amateurjav_list/all/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    if pg == "1":
                        html = self._get("/zh/amateurjav_random/all/index.html")
                    else:
                        return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                pagecount = self._pagecount(html, pg)
                return {"list": videos, "page": pg, "pagecount": pagecount, "limit": 24, "total": 99999}

            elif tid == "reducing":
                sub = extend.get("sub", "uncensored_list/all") if extend else "uncensored_list/all"
                path = f"/zh/{sub}/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                return {"list": videos, "page": pg, "pagecount": self._pagecount(html, pg), "limit": 24, "total": 99999}

            elif tid == "animation":
                sub = extend.get("sub", "animation_list/all") if extend else "animation_list/all"
                path = f"/zh/{sub}/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                return {"list": videos, "page": pg, "pagecount": self._pagecount(html, pg), "limit": 24, "total": 99999}

            elif tid == "dt":
                path = f"/zh/dt_list/all/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    if pg == "1":
                        html = self._get("/zh/dt_random/all/index.html")
                    else:
                        return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                pagecount = self._pagecount(html, pg)
                return {"list": videos, "page": pg, "pagecount": pagecount, "limit": 24, "total": 99999}

            elif tid == "categorylist":
                if not extend or not extend.get("sub"):
                    html = self._get("/zh/chinese_categorylist/list/index.html")
                    if "站点维护中" in html or len(html) < 2000:
                        return {"list": [], "page": pg, "pagecount": 1, "limit": 24, "total": 99999}
                    videos = []
                    seen = set()
                    for m in re.finditer(r'<div class=[\'"]post[\'"]>\s*<span class=[\'"]categorylist[\'"]>\s*<a[^>]+href=[\'"]([^\'"]+)[\'"][^>]*>([^<]+)</a>', html, re.S | re.I):
                        href = m.group(1)
                        name = self._clean(m.group(2))
                        if not href or not name: continue
                        mm = re.search(r'/zh/chinese_category/(\d+)/([^/]+)/(\d+)\.html', href)
                        if mm:
                            vod_id = f"folder$category_{mm.group(1)}_{mm.group(2)}"
                            if vod_id not in seen:
                                seen.add(vod_id)
                                videos.append({"vod_id": vod_id, "vod_name": name, "vod_pic": "", "vod_remarks": "", "vod_tag": "folder"})
                    return {"list": videos, "page": pg, "pagecount": 1, "limit": 24, "total": 99999}
                else:
                    sub_val = extend.get("sub", "")
                    mm = re.match(r'category_(\d+)_(.+)', sub_val)
                    if mm:
                        cat_id, cat_name = mm.group(1), mm.group(2)
                        path = f"/zh/chinese_category/{cat_id}/{cat_name}/{pg}.html"
                        html = self._get(path)
                        if "站点维护中" in html or len(html) < 2000:
                            return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                        videos = self._parse_list(html)
                        return {"list": videos, "page": pg, "pagecount": self._pagecount(html, pg), "limit": 24, "total": 99999}
                    return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}

            elif tid == "news":
                if not extend or not extend.get("sub"):
                    html = self._get("/zh/content_news/all/2017-01-12.html")
                    if "站点维护中" in html or len(html) < 2000:
                        return {"list": [], "page": pg, "pagecount": 1, "limit": 24, "total": 99999}
                    blocks = re.findall(r'<td class=[\'"]history_update_cbg2[\'"][^>]*>(.*?)</td>', html, re.S | re.I)
                    page_num = int(pg) if pg.isdigit() else 1
                    batch_size = 3
                    start = (page_num - 1) * batch_size
                    end = start + batch_size
                    total = len(blocks)
                    pagecount = (total + batch_size - 1) // batch_size if total else 1
                    videos = []
                    seen = set()
                    for block in blocks[start:end]:
                        for m in re.finditer(r'<a href=[\'"]([^\'"]+)[\'"][^>]*>([^<]+)</a>', block):
                            href = m.group(1)
                            text = m.group(2)
                            dm = re.search(r'(\d{4}-\d{2}-\d{2})', text)
                            if dm:
                                date_str = dm.group(1)
                                count_m = re.search(r'\((\d+)筆\)', text)
                                count = count_m.group(1) + "筆" if count_m else ""
                                dm2 = re.search(r'/zh/content_news/all/(\d{4}-\d{2}-\d{2})\.html', href)
                                if dm2:
                                    vod_id = f"folder$news_{dm2.group(1)}"
                                    if vod_id not in seen:
                                        seen.add(vod_id)
                                        videos.append({"vod_id": vod_id, "vod_name": date_str, "vod_pic": "", "vod_remarks": count, "vod_tag": "folder"})
                    return {"list": videos, "page": pg, "pagecount": pagecount, "limit": 24, "total": 99999}
                else:
                    sub_val = extend.get("sub", "")
                    mm = re.match(r'news_(\d{4}-\d{2}-\d{2})', sub_val)
                    if mm:
                        date_val = mm.group(1)
                        path = f"/zh/content_news/all/{date_val}.html"
                        html = self._get(path)
                        if "站点维护中" in html or len(html) < 2000:
                            return {"list": [], "page": "1", "pagecount": 1, "limit": 24, "total": 99999}
                        return {"list": self._parse_list(html), "page": "1", "pagecount": 1, "limit": 24, "total": 99999}
                    return {"list": [], "page": "1", "pagecount": 1, "limit": 24, "total": 99999}

            elif tid == "custom":
                sub = extend.get("sub", "春药") if extend else "春药"
                path = f"/zh/fc_search/all/{quote(sub, safe='')}/{pg}.html"
                html = self._get(path)
                if "站点维护中" in html or len(html) < 2000:
                    return {"list": [], "page": pg, "pagecount": int(pg), "limit": 24, "total": 99999}
                videos = self._parse_list(html)
                return {"list": videos, "page": pg, "pagecount": self._pagecount(html, pg), "limit": 24, "total": 99999}

            else:
                return {"list": [], "page": pg, "pagecount": int(pg) if pg.isdigit() else 1, "limit": 24, "total": 99999}

        except Exception:
            return {"list": self._diag_card() if pg == "1" else [], "page": pg, "pagecount": int(pg) if pg.isdigit() else 1, "limit": 24, "total": 99999}

    def searchContent(self, key, quick, pg="1"):
        all_videos = []
        key_path = quote(key, safe="")
        deadline = time.time() + 12
        for p in range(1, 11):
            if time.time() > deadline:
                break
            try:
                html = self._request(f"/zh/searchform_search/all/{key_path}/{p}.html", deadline)[0]
                if "站点维护中" in html or len(html) < 2000:
                    break
                videos = self._parse_list(html)
                if not videos:
                    break
                all_videos.extend(videos)
                time.sleep(0.15)
            except Exception:
                break
        return {"list": all_videos or self._diag_card("搜索无结果/失败")}

    def detailContent(self, ids):
        try:
            vid = str(ids[0] if isinstance(ids, list) else ids)
            if '#' in vid and not vid.startswith("http"):
                ctype, num, slug = vid.split('#', 2)
                path = f'/zh/{ctype}_content/{num}/{slug}.html'
            else:
                url = vid if vid.startswith("http") else urljoin(self.host, vid)
                path = "/" + url.split("/", 3)[-1]
            try:
                html = self._get(path)
            except Exception:
                html = self.fetch(vid if vid.startswith("http") else urljoin(self.host, vid), headers=self.headers).text
            title = (self._re(r"<h1[^>]*>\s*<b>(.*?)</b>", html) or
                     self._re(r"<h1[^>]*>(.*?)</h1>", html) or
                     self._re(r"<title>(.*?)</title>", html) or "未知")
            title = re.sub(r"\s*18AV.*$", "", self._clean(title)).strip()
            pic = (self._re(r'<div id="player-wrap"[^>]*>[\s\S]*?<img[^>]+src=["\']([^"\']+)["\']', html) or
                   self._re(r'<img[^>]+src=["\']([^"\']+)["\'][^>]*class=["\'][^"\']*thumb', html) or "")
            if pic and not pic.startswith("http"):
                pic = urljoin(self.host, pic)
            parts = []
            code = self._re(r"番號[:：]\s*</[^>]+>\s*<[^>]+>([^<]+)", html) or self._re(r"番號[:：]\s*([A-Z0-9-]+)", html)
            if code: parts.append(f"番號: {code.strip()}")
            duration = self._re(r"影片時長[:：]\s*</[^>]+>\s*<[^>]+>([^<]+)", html)
            if duration: parts.append(f"時長: {duration.strip()}")
            studio = self._re(r"製作商[:：]\s*</[^>]+>\s*<[^>]+>(?:<[^>]+>)?([^<]+)", html)
            if studio: parts.append(f"製作商: {studio.strip()}")
            publisher = self._re(r"發行商[:：]\s*</[^>]+>\s*<[^>]+>(?:<[^>]+>)?([^<]+)", html)
            if publisher: parts.append(f"發行商: {publisher.strip()}")
            cats = re.findall(r'posts-headline">影片類別</li>\s*<li class="posts-message">(.*?)</li>', html, re.S)
            if cats:
                cat_names = [c.strip() for c in re.findall(r'>([^<]+)</a>', cats[0]) if c.strip()]
                if cat_names: parts.append("類別: " + " ".join(cat_names))
            lines = self._extract_play_lines(html)
            play_url = "#".join(f"{lab}${link}" for lab, link in lines) if lines else f"正片${vid if vid.startswith('http') else urljoin(self.host, vid)}"
            return {"list": [{"vod_id": vid, "vod_name": title, "vod_pic": pic, "vod_content": " | ".join(parts), "vod_play_from": "18AV", "vod_play_url": play_url}]}
        except Exception:
            return {"list": []}

    def playerContent(self, flag, id, vipFlags):
        result = {"parse": 0, "url": "", "header": {"User-Agent": self.headers["User-Agent"], "Referer": self.host + "/"}}
        try:
            if id in self._play_cache:
                result["url"] = self._play_cache[id]
                return result

            # 获取播放页面HTML
            if id.startswith("http") or '#' in id:
                play_page = id
            else:
                play_page = urljoin(self.host, id)

            if "play.php" not in play_page:
                if '#' in play_page and not play_page.startswith("http"):
                    parts = play_page.split('#', 2)
                    if len(parts) == 3:
                        ctype, num, slug = parts
                        path = f'/zh/{ctype}_content/{num}/{slug}.html'
                        try:
                            html = self._get(path)
                        except Exception:
                            html = self.fetch(f'{self.host}{path}', headers=self.headers).text
                    else:
                        result["parse"] = 1
                        result["url"] = play_page
                        return result
                elif play_page.startswith("http"):
                    path = "/" + play_page.split("/", 3)[-1]
                    try:
                        html = self._get(path)
                    except Exception:
                        html = self.fetch(play_page, headers=self.headers).text
                else:
                    html = self._get(play_page)
                lines = self._extract_play_lines(html)
                if not lines:
                    result["parse"] = 1
                    result["url"] = play_page
                    return result
                play_page = lines[0][1]

            # 获取播放页并提取m3u8候选
            if play_page.startswith("http"):
                phtml = self.fetch(play_page, headers={**self.headers, "Referer": self.host + "/"}).text
            else:
                phtml = self._get(play_page)

            candidates = []
            for u, sz in re.findall(r"src:\s*['\"](//[^'\"]+\.m3u8[^'\"]*|https?://[^'\"]+\.m3u8[^'\"]*)['\"]\s*,\s*type:[^}]*size:\s*(\d+)", phtml, re.I):
                candidates.append((int(sz), "https:" + u if u.startswith("//") else u))
            for u in re.findall(r"['\"](//[^'\"]+\.m3u8[^'\"]*|https?://[^'\"]+\.m3u8[^'\"]*)['\"]", phtml, re.I):
                u = "https:" + u if u.startswith("//") else u
                hint = 1080 if "/2/" in u or "1080" in u else (720 if "720" in u else 480)
                if not any(c[1] == u for c in candidates):
                    candidates.append((hint, u))

            if not candidates:
                result["parse"] = 1
                result["url"] = play_page
                return result

            # 去重并按分辨率排序
            seen = set()
            unique = []
            for hint, url in sorted(candidates, key=lambda x: x[0], reverse=True):
                if url not in seen:
                    seen.add(url)
                    unique.append((hint, url))

            best = self._probe_real_best(unique)
            if best:
                self._play_cache[id] = best
                result["url"] = best
                return result

            fallback = unique[0][1]
            self._play_cache[id] = fallback
            result["url"] = fallback
            return result
        except Exception:
            result["parse"] = 1
            result["url"] = id
            return result

    def _m3u8_ok(self, url, timeout=6):
        headers = dict(self.headers)
        m = re.search(r"https?://([^/]+)", url or "")
        if m:
            headers["Referer"] = "https://" + m.group(1) + "/"
        try:
            r = self.fetch(url, headers=headers, timeout=timeout)
            if getattr(r, "status_code", 0) == 200 and hasattr(r, "text") and "#EXT" in r.text[:200]:
                return True, r.text
        except Exception:
            pass
        return False, ""

    def _parse_m3u8_quality(self, text, base_url=""):
        if not text or "#EXTM3U" not in text:
            return 0, 0, None
        best_h = best_bw = 0
        best_url = None
        for info, path in re.findall(r"#EXT-X-STREAM-INF:([^\n]+)\n([^\n]+)", text):
            hgt = int(re.search(r"RESOLUTION=\d+x(\d+)", info, re.I).group(1)) if re.search(r"RESOLUTION=\d+x(\d+)", info, re.I) else 0
            bw = int(re.search(r"BANDWIDTH=(\d+)", info, re.I).group(1)) if re.search(r"BANDWIDTH=(\d+)", info, re.I) else 0
            url = path.strip()
            if not url.startswith("http"):
                if not base_url: continue
                url = base_url.rsplit("/", 1)[0] + "/" + url.lstrip("/")
            if hgt * 10000000 + bw > best_h * 10000000 + best_bw:
                best_h, best_bw, best_url = hgt, bw, url
        if best_url:
            return best_h, best_bw, best_url
        bws = [int(x) for x in re.findall(r"#EXT-X-BITRATE:(\d+)", text)]
        if not bws:
            return 0, 0, None
        avg = sum(bws) // len(bws)
        hgt = 1080 if avg >= 2500 else (720 if avg >= 1200 else (480 if avg >= 600 else 360))
        return hgt, avg * 1000, None

    def _probe_one(self, item):
        hint, url = item
        ok, text = self._m3u8_ok(url, timeout=6)
        if not ok:
            return None
        hgt, bw, variant = self._parse_m3u8_quality(text, url)
        if variant:
            ok2, _ = self._m3u8_ok(variant, timeout=5)
            return (hgt or hint, bw, variant if ok2 else url)
        return (hgt or hint, bw, url)

    def _probe_real_best(self, candidates):
        if not candidates:
            return None
        scored = []
        with ThreadPoolExecutor(max_workers=min(4, len(candidates[:4]))) as ex:
            futures = {ex.submit(self._probe_one, item): item for item in candidates[:4]}
            for f in as_completed(futures):
                try:
                    res = f.result()
                    if res:
                        scored.append(res)
                        if res[0] >= 1000:
                            for ff in futures:
                                ff.cancel()
                            break
                except Exception:
                    pass
        if not scored:
            return None
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return scored[0][2]

    def _extract_play_lines(self, html):
        lines = []
        hc = int(self._re(r"hcdeedg252\s*=\s*(\d+)", html) or "20")
        ha = int(self._re(r"hadeedg252\s*=\s*(\d+)", html) or "29")
        key = (self._re(r"argdeqweqweqwe\s*=\s*'([^']+)'", html) or "5ad029c6e72fdf90").encode()
        iv = (self._re(r"hdddedg252\s*=\s*'([^']+)'", html) or "7e707bac2b1892e8").encode()
        for m in re.finditer(r"mvarr\['([^']+)'\]\s*=\s*\[\[([^\]]+)\],?\]", html):
            fields = re.findall(r"'([^']*)'", m.group(2))
            if len(fields) < 4 or "play.php" not in fields[3]:
                continue
            try:
                enc, base, suffix = fields[1], fields[3], fields[4] if len(fields) > 4 else ""
                vid = self._aes_decrypt(self._decrypto(enc, hc, ha), key, iv)
                if base.startswith("//"):
                    base = "https:" + base
                elif base.startswith("/"):
                    base = self.host + base
                play = base + vid + suffix
                res = "1080" if "1080" in base or "/2/" in base else ("720" if "720" in base else ("480" if "480" in base or "360" in base else "auto"))
                lines.append((f"{res}P" if res != "auto" else "自動", play))
            except Exception:
                continue
        seen = set()
        out = []
        for lab, link in sorted(lines, key=lambda x: 3 if "1080" in x[0] else (2 if "720" in x[0] else (1 if "480" in x[0] else 0)), reverse=True):
            if link not in seen:
                seen.add(link)
                out.append((lab, link))
        return out

    def _decrypto(self, g, hc, ha):
        radix = hc if hc <= 25 else hc % 25
        sep = chr(hc + 97)
        out = []
        for p in g.split(sep):
            if p:
                out.append(chr(int(p, radix) ^ ha))
        return "".join(out)

    def _aes_decrypt(self, b64_text, key, iv):
        s = b64_text.strip() + "=" * ((4 - len(b64_text.strip()) % 4) % 4)
        raw = base64.b64decode(s)
        try:
            from Crypto.Cipher import AES
            from Crypto.Util.Padding import unpad
            return unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(raw), 16).decode("utf-8")
        except Exception:
            return _AES.decrypt_cbc(raw, key, iv).decode("utf-8", "replace")

    def _parse_list(self, html):
        videos, seen = [], set()
        pattern = re.compile(r'<div class=["\']post(?: video_9s)?["\']>[\s\S]*?href=["\']([^"\']+)["\'][\s\S]*?<img\s+src=["\']([^"\']+)["\'][\s\S]*?<h3[^>]*>[\s\S]*?<a[^>]*>([^<]+)</a>(?:[\s\S]*?<div class=["\']meta["\']>\s*([^<]*?)\s*</div>)?', re.I)
        for href, pic, name, date in pattern.findall(html):
            href = href if href.startswith("http") else urljoin(self.host, href)
            if not self._is_detail(href):
                continue
            mm = re.search(r'/([^/]+)_content/(\d+)/([^/]+)\.html', href)
            if not mm:
                continue
            vod_id = f'{mm.group(1)}#{mm.group(2)}#{mm.group(3)}'
            if vod_id in seen:
                continue
            seen.add(vod_id)
            videos.append({"vod_id": vod_id,
                           "vod_name": self._clean(name),
                           "vod_pic": pic if pic.startswith("http") else urljoin(self.host, pic),
                           "vod_remarks": date.strip() if date else ""})
        if videos:
            return videos
        # fallback: extract links only
        for link in re.findall(r'href=["\']([^"\']+/(?:chinese_content|censored_content|amateurjav_content|reducing-mosaic_content|uncensored_content|dt_content|animation_content|CensoredAnimation_content|UncensoredAnimation_content|tdAnimation_content|searchform_content)/\d+/[^"\']+\.html)["\']', html, re.I):
            mm = re.search(r'/([^/]+)_content/(\d+)/([^/]+)\.html', link)
            if mm:
                vod_id = f'{mm.group(1)}#{mm.group(2)}#{mm.group(3)}'
                if vod_id not in seen:
                    seen.add(vod_id)
                    videos.append({"vod_id": vod_id,
                                   "vod_name": mm.group(3).replace(".html", "").replace("-", " "),
                                   "vod_pic": "",
                                   "vod_remarks": ""})
        return videos

    def _is_detail(self, href):
        return bool(re.search(r"/(?:chinese_content|censored_content|amateurjav_content|reducing-mosaic_content|uncensored_content|dt_content|animation_content|CensoredAnimation_content|UncensoredAnimation_content|tdAnimation_content|searchform_content)/\d+/", href))

    def _re(self, pattern, text, flags=re.S | re.I):
        m = re.search(pattern, text, flags)
        return m.group(1).strip() if m else ""

    def _clean(self, text):
        if not text:
            return ""
        return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", text)).strip()

    def isVideoFormat(self, url):
        return any(ext in (url or "").lower() for ext in [".m3u8", ".mp4", ".flv", ".mkv"])

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass