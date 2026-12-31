              
                     
                                                           
                                      
 
                    
   
                         
                   
              
                         
                    
                     
                    
                                       
   
 
     
                                                
                                                                         
                                              
                                           
                                                            
                                                                        
                                                             
                                                           
                                                       
                        
                                                              
                                                 
                         

import base64
import gzip as _gzip
import time
import html
import http.client
import json
import re
import ssl
import threading
import urllib.request
from urllib.parse import quote, quote_plus, unquote

try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        pass

_IMG_KEY = b"f5d965df75336270"
_IMG_IV = b"97b60394abc2fbe1"
_IMG_CACHE = {}
_PUBLISH = ("https://huangguoai.pages.dev/publish.js",
            "https://huang-guo.pages.dev/publish.js")
_HOSTS = ("https://zy66gw.fdxqupvz.cc", "https://huangguoai.com",
          "https://d2f1636icqru0f.cloudfront.net",
          "https://d2prlw64zv3q3a.cloudfront.net",
          "https://huangguoai.ai", "https://huangguo4.com")
_HOST_OK = {"host": "", "at": 0}
_SESSION = [None]
_PLAY_CACHE = {}
_DETAIL_CACHE = {}
_PLAY_INFLIGHT = {}
_PLAY_VALIDATING = set()
_CACHE_LOCK = threading.Lock()

                                   
_TAGS = [
    ("dushi", "都市"), ("xiandai", "现代"), ("luanlun", "乱伦"),
    ("shunv", "熟女"), ("dananzhu", "大男主"), ("lvmao", "绿帽"),
    ("muzi", "母子"), ("hougong", "后宫"), ("xitong", "系统"),
    ("qihuan", "奇幻"), ("gufeng", "古风"), ("naodong", "脑洞"),
    ("ntr", "ntr"), ("tianchong", "甜宠"), ("zhichang", "职场"),
    ("danvzhu", "大女主"), ("nianxia", "年下"), ("tongxue", "同学"),
    ("chuanyue", "穿越"), ("chongsheng", "重生"), ("xiuxian", "修仙"),
    ("chaonengli", "超能力"), ("haomen", "豪门"), ("jiedi", "姐弟"),
    ("yijie", "异界"), ("sm", "sm"),
]

_BAN = ("校园", "学生", "校服", "萝莉", "未成年", "少女", "jk", "loli", "师生", "幼女")

                                                                                                            
_SBOX_HEX = ("637c777bf26b6fc53001672bfed7ab76"
             "ca82c97dfa5947f0add4a2af9ca472c0"
             "b7fd9326363ff7cc34a5e5f171d83115"
             "04c723c31896059a071280e2eb27b275"
             "09832c1a1b6e5aa0523bd6b329e32f84"
             "53d100ed20fcb15b6acbbe394a4c58cf"
             "d0efaafb434d338545f9027f503c9fa8"
             "51a3408f929d38f5bcb6da2110fff3d2"
             "cd0c13ec5f974417c4a77e3d645d1973"
             "60814fdc222a908846eeb814de5e0bdb"
             "e0323a0a4906245cc2d3ac629195e479"
             "e7c8376d8dd54ea96c56f4ea657aae08"
             "ba78252e1ca6b4c6e8dd741f4bbd8b8a"
             "703eb5664803f60e613557b986c11d9e"
             "e1f8981169d98e949b1e87e9ce5528df"
             "8ca1890dbfe6426841992d0fb054bb16")

def _unhex(s):
    out = []
    for i in range(0, len(s), 2):
        out.append(int(s[i:i + 2], 16))
    return out

_SBOX = _unhex(_SBOX_HEX)
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1b, 0x36)

def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11b
    return a & 0xff

def _gmul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        b >>= 1
        a = _xtime(a)
    return r

_MUL9 = [_gmul(i, 9) for i in range(256)]
_MUL11 = [_gmul(i, 11) for i in range(256)]
_MUL13 = [_gmul(i, 13) for i in range(256)]
_MUL14 = [_gmul(i, 14) for i in range(256)]

def _td_tables():
    Td0 = []
    Td1 = []
    Td2 = []
    Td3 = []
    for x in range(256):
        s = _INV_SBOX[x]
        Td0.append((_MUL14[s] << 24) | (_MUL9[s] << 16) | (_MUL13[s] << 8) | _MUL11[s])
        Td1.append((_MUL11[s] << 24) | (_MUL14[s] << 16) | (_MUL9[s] << 8) | _MUL13[s])
        Td2.append((_MUL13[s] << 24) | (_MUL11[s] << 16) | (_MUL14[s] << 8) | _MUL9[s])
        Td3.append((_MUL9[s] << 24) | (_MUL13[s] << 16) | (_MUL11[s] << 8) | _MUL14[s])
    return Td0, Td1, Td2, Td3

_TD0, _TD1, _TD2, _TD3 = _td_tables()

def _key_expansion(key):
    if isinstance(key, str):
        kb = [ord(c) for c in key]
    else:
        kb = list(bytearray(key))
    w = []
    for i in range(4):
        w.append((kb[4 * i] << 24) | (kb[4 * i + 1] << 16) | (kb[4 * i + 2] << 8) | kb[4 * i + 3])
    for i in range(4, 44):
        t = w[i - 1]
        if i % 4 == 0:
            t = ((t << 8) | (t >> 24)) & 0xffffffff
            t = (_SBOX[(t >> 24) & 0xff] << 24 | _SBOX[(t >> 16) & 0xff] << 16
                 | _SBOX[(t >> 8) & 0xff] << 8 | _SBOX[t & 0xff])
            t ^= (_RCON[i // 4 - 1] << 24)
        w.append(w[i - 4] ^ t)
    return w

def _inv_mix_word(v):
    b0 = (v >> 24) & 0xff
    b1 = (v >> 16) & 0xff
    b2 = (v >> 8) & 0xff
    b3 = v & 0xff
    return ((_MUL14[b0] ^ _MUL11[b1] ^ _MUL13[b2] ^ _MUL9[b3]) << 24
            | (_MUL9[b0] ^ _MUL14[b1] ^ _MUL11[b2] ^ _MUL13[b3]) << 16
            | (_MUL13[b0] ^ _MUL9[b1] ^ _MUL14[b2] ^ _MUL11[b3]) << 8
            | (_MUL11[b0] ^ _MUL13[b1] ^ _MUL9[b2] ^ _MUL14[b3]))

def _decrypt_block_t(block, w, dw):
    if isinstance(block, str):
        b = [ord(c) for c in block]
    else:
        b = list(bytearray(block))
    s0 = (b[0] << 24) | (b[1] << 16) | (b[2] << 8) | b[3]
    s1 = (b[4] << 24) | (b[5] << 16) | (b[6] << 8) | b[7]
    s2 = (b[8] << 24) | (b[9] << 16) | (b[10] << 8) | b[11]
    s3 = (b[12] << 24) | (b[13] << 16) | (b[14] << 8) | b[15]
    s0 ^= w[40]
    s1 ^= w[41]
    s2 ^= w[42]
    s3 ^= w[43]
    for rnd in range(9, 0, -1):
        k = rnd * 4
        t0 = _TD0[(s0 >> 24) & 0xff] ^ _TD1[(s3 >> 16) & 0xff] ^ _TD2[(s2 >> 8) & 0xff] ^ _TD3[s1 & 0xff] ^ dw[k]
        t1 = _TD0[(s1 >> 24) & 0xff] ^ _TD1[(s0 >> 16) & 0xff] ^ _TD2[(s3 >> 8) & 0xff] ^ _TD3[s2 & 0xff] ^ dw[k + 1]
        t2 = _TD0[(s2 >> 24) & 0xff] ^ _TD1[(s1 >> 16) & 0xff] ^ _TD2[(s0 >> 8) & 0xff] ^ _TD3[s3 & 0xff] ^ dw[k + 2]
        t3 = _TD0[(s3 >> 24) & 0xff] ^ _TD1[(s2 >> 16) & 0xff] ^ _TD2[(s1 >> 8) & 0xff] ^ _TD3[s0 & 0xff] ^ dw[k + 3]
        s0, s1, s2, s3 = t0, t1, t2, t3
    o0 = ((_INV_SBOX[(s0 >> 24) & 0xff] << 24) | (_INV_SBOX[(s3 >> 16) & 0xff] << 16)
          | (_INV_SBOX[(s2 >> 8) & 0xff] << 8) | _INV_SBOX[s1 & 0xff]) ^ w[0]
    o1 = ((_INV_SBOX[(s1 >> 24) & 0xff] << 24) | (_INV_SBOX[(s0 >> 16) & 0xff] << 16)
          | (_INV_SBOX[(s3 >> 8) & 0xff] << 8) | _INV_SBOX[s2 & 0xff]) ^ w[1]
    o2 = ((_INV_SBOX[(s2 >> 24) & 0xff] << 24) | (_INV_SBOX[(s1 >> 16) & 0xff] << 16)
          | (_INV_SBOX[(s0 >> 8) & 0xff] << 8) | _INV_SBOX[s3 & 0xff]) ^ w[2]
    o3 = ((_INV_SBOX[(s3 >> 24) & 0xff] << 24) | (_INV_SBOX[(s2 >> 16) & 0xff] << 16)
          | (_INV_SBOX[(s1 >> 8) & 0xff] << 8) | _INV_SBOX[s0 & 0xff]) ^ w[3]
    out = bytearray(16)
    for i, v in enumerate((o0, o1, o2, o3)):
        out[4 * i] = (v >> 24) & 0xff
        out[4 * i + 1] = (v >> 16) & 0xff
        out[4 * i + 2] = (v >> 8) & 0xff
        out[4 * i + 3] = v & 0xff
    return bytes(out)

def _aes_cbc_decrypt(data, key, iv):
    if not data or len(data) % 16 != 0 or len(data) < 16:
        return None
    try:
        w = _key_expansion(key)
        dw = list(w)
        for i in range(1, 10):
            for j in range(4):
                dw[i * 4 + j] = _inv_mix_word(w[i * 4 + j])
        if isinstance(iv, str):
            prev = [ord(c) for c in iv]
        else:
            prev = list(bytearray(iv))
        out = bytearray()
        for off in range(0, len(data), 16):
            blk = data[off:off + 16]
            dec = _decrypt_block_t(blk, w, dw)
            db = list(bytearray(dec))
            for k in range(16):
                out.append(db[k] ^ prev[k])
            if isinstance(blk, str):
                prev = [ord(c) for c in blk]
            else:
                prev = list(bytearray(blk))
        plain = bytes(out)
        last = plain[-1]
        pad = last if isinstance(last, int) else ord(last)
        if 1 <= pad <= 16:
            plain = plain[:-pad]
        end_jpg = plain.rfind(b"\xff\xd9")
        if end_jpg > 0:
            return plain[:end_jpg + 2]
        end_png = plain.rfind(b"IEND\xaeB`\x82")
        if end_png > 0:
            return plain[:end_png + 8]
        return plain
    except Exception:
        return None


def _mark(remark):
    return str(remark or "").strip()


class Spider(Spider):
    def __init__(self):
                                                        
                                        
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self._last_err = ""
        self.host = _HOST_OK["host"] or _HOSTS[0]
        self._cands = list(_HOSTS)
        self.headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
            "Accept": "application/json, text/plain, */*",
            "Referer": self.host + "/",
            "Origin": self.host,
        }

    def init(self, extend=""):
        self.host = _HOST_OK["host"] or _HOSTS[0]
        self._cands = list(_HOSTS)
        if extend and isinstance(extend, str):
            ext = extend.strip().rstrip("/")
            if ext.startswith("http"):
                self.host = ext
                self._cands = [ext] + [h for h in _HOSTS if h != ext]
        self.headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
            "Accept": "application/json, text/plain, */*",
            "Referer": self.host + "/",
            "Origin": self.host,
        }
        try:
            threading.Thread(target=self._prewarm, daemon=True).start()
        except Exception:
            pass

    def _prewarm(self):
        try:
            if _HOST_OK["host"] == self.host and time.time() - _HOST_OK["at"] < 1800:
                self._fetch_raw(self.host + "/api/ranks/hot?page=1",
                                tries=1, timeout=(2, 4))
            elif self._probe(self.host):
                self._set_host(self.host)
        except Exception:
            pass

    def getName(self):
        return "黄果短剧"

    def isVideoFormat(self, url):
        u = (url or "").lower()
        return ".m3u8" in u or ".mp4" in u

    def manualVideoCheck(self):
        return False

    def homeContent(self, filter):
        classes = [
            {"type_id": "rank_hot", "type_name": "热播榜"},
            {"type_id": "rank_recommend", "type_name": "推荐榜"},
            {"type_id": "rank_potential", "type_name": "潜力榜"},
        ]
        for slug, name in _TAGS:
            classes.append({"type_id": "tag_" + slug, "type_name": name})
        try:
            home_list = self.categoryContent("rank_hot", "1", False, {}).get("list") or []
        except Exception:
            home_list = []
        return {"class": classes, "list": home_list}

    def homeVideoContent(self):
        return self.categoryContent("rank_hot", "1", False, {})

    def categoryContent(self, tid, pg, filter, extend):
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        tid = str(tid or "rank_hot").strip()
        if tid.startswith("rank_"):
            rank = tid[5:] or "hot"
            data = self._get("/api/ranks/%s?page=%d" % (quote(rank), page))
            videos = []
            for it in self._items(data):
                try:
                    v = self._to_vod(it)
                except Exception:
                    v = None
                if v:
                    videos.append(v)
            if page > 1:
                return {"list": [], "page": page, "pagecount": 1,
                        "limit": 20, "total": len(videos)}
            if not videos:
                videos = [self._diag(tid)]
            return {"list": videos, "page": page,
                    "pagecount": 1,
                    "limit": 20, "total": len(videos)}
        slug = tid[4:] if tid.startswith("tag_") else tid
        if slug in ("xiaoyuan",) or any(b in slug for b in _BAN):
            return {"list": [self._diag("分类已剔除")], "page": page,
                    "pagecount": page, "limit": 32, "total": 0}
        name = dict(_TAGS).get(slug, slug)
        data = self._get("/api/videos/tag/%s?page=%d&size=32"
                         % (quote(name), page))
        videos = []
        for it in self._items(data):
            try:
                v = self._to_vod(it)
            except Exception:
                v = None
            if v:
                videos.append(v)
        pag = ((data or {}).get("data") or {}).get("pagination") or {}
        if videos or pag:
            return {"list": videos, "page": page,
                    "pagecount": int(pag.get("pages") or page),
                    "limit": 32, "total": int(pag.get("total") or len(videos))}
        path = "/tag/%s/" % quote(slug) if page == 1 else\
            "/tag/%s/page/%d/" % (quote(slug), page)
        text = self._get_html(path)
        videos, pagecount = self._cards(text, slug)
        if not videos and page == 1:
            videos = [self._diag(tid)]
        return {"list": videos, "page": page,
                "pagecount": pagecount or (page + 1 if videos else page),
                "limit": 32, "total": ((pagecount or page) * 32) if pagecount else (page - 1) * 32 + len(videos) + (32 if len(videos) >= 32 else 0)}

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, list) else str(ids)
        vid = str(vid).split(":")[0].strip()
        if not vid:
            return {"list": []}
        with _CACHE_LOCK:
            hit = _DETAIL_CACHE.get(vid)
        if hit and time.time() - hit[0] < 120:
            data = hit[1]
        else:
            data = self._get(f"/api/videos/{quote(vid)}")
            if data:
                with _CACHE_LOCK:
                    if len(_DETAIL_CACHE) >= 40:
                        _DETAIL_CACHE.clear()
                    _DETAIL_CACHE[vid] = (time.time(), data)
        d = (data or {}).get("data") or {}
        if not d:
            return {"list": []}

        title = (d.get("title") or vid).strip()
        cover = self._cover(d.get("cover") or "")
        desc = (d.get("description") or "").strip()
        tags = d.get("tags") or []
        type_name = " / ".join(str(t) for t in tags) if isinstance(tags, list) else "短剧"
        ep_count = d.get("episode_count") or d.get("total_episodes") or 0
        remarks = f"全{ep_count}集" if d.get("is_finished") and ep_count else (f"更新至{ep_count}集" if ep_count else "")

        eps = d.get("episodes") if isinstance(d.get("episodes"), list) else []
        play_list = []
        if eps:
            for i, ep in enumerate(eps):
                n = ep.get("ep_num") or ep.get("episode") or (i + 1)
                name = f"第{n}集"
                                      
                if len(name) > 20 and str(n):
                    name = f"第{n}集"
                play_list.append(f"{name}${vid}:{n}")
        else:
                           
            total = int(ep_count or 1)
            for n in range(1, total + 1):
                play_list.append(f"第{n}集${vid}:{n}")

        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": cover,
            "vod_content": desc,
            "vod_play_from": "黄果",
            "vod_play_url": "#".join(play_list),
            "type_name": type_name,
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": _mark(remarks),
            "vod_actor": (d.get("author") or {}).get("name", "") if isinstance(d.get("author"), dict) else "",
        }
        try:
            for item in play_list[:3]:
                threading.Thread(target=self._prefetch_play,
                                 args=(vid, item.rsplit(":", 1)[-1]),
                                 daemon=True).start()
        except Exception:
            pass
        return {"list": [vod]}

    def searchContent(self, key, quick, pg="1"):
        key = str(key or "").strip()
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        if not key or any(b in key.lower() for b in _BAN):
            return {"list": [self._diag("搜索词已过滤")], "page": page,
                    "pagecount": page, "limit": 32, "total": 0}
        videos = []
        pagecount = 0
        data = self._get("/api/search?q=%s&page=%d" % (quote(key), page))
        for it in self._items(data):
            try:
                v = self._to_vod(it)
            except Exception:
                v = None
            if v:
                videos.append(v)
        if not videos:
            path = "/search/video/%s/" % quote(key) if page == 1 else\
                "/search/video/%s/%d/" % (quote(key), page)
            text = self._get_html(path)
            videos, pagecount = self._cards(text, None, kw=key)
        if not videos and page == 1:
            videos = [self._diag("search")]
        return {"list": videos, "page": page,
                "pagecount": pagecount or (page + 1 if videos else page),
                "limit": 32, "total": ((pagecount or page) * 32) if pagecount else (page - 1) * 32 + len(videos) + (32 if len(videos) >= 32 else 0)}

    def _shell_play_get(self, key):
        try:
            raw = self.getCache("hg_play_" + key)
            if not raw:
                return None
            data = json.loads(raw) if isinstance(raw, str) else raw
            if time.time() - float(data.get("t") or 0) < 180 and data.get("url"):
                return data
        except Exception:
            pass
        return None

    def _shell_play_set(self, key, url, header, alt_url):
        try:
            self.setCache("hg_play_" + key, json.dumps(
                {"t": time.time(), "url": url, "header": header,
                 "alt": alt_url or ""}))
        except Exception:
            pass

    def _playback(self, vid, ep):
        key = vid + ":" + ep
        with _CACHE_LOCK:
            hit = _PLAY_CACHE.get(key)
        if not (hit and time.time() - hit[0] < 180):
            shell = self._shell_play_get(key)
            if shell:
                with _CACHE_LOCK:
                    _PLAY_CACHE[key] = (float(shell["t"]), shell["url"],
                                        dict(shell.get("header") or {}),
                                        True, shell.get("alt") or "")
                return shell["url"], dict(shell.get("header") or {})
        with _CACHE_LOCK:
            hit = _PLAY_CACHE.get(key)
            ev = _PLAY_INFLIGHT.get(key)
            if not (hit and time.time() - hit[0] < 180) and ev is None:
                ev = threading.Event()
                _PLAY_INFLIGHT[key] = ev
                owner = True
            else:
                owner = False
        if hit and time.time() - hit[0] < 180:
            return hit[1], dict(hit[2])
        if not owner:
            ev.wait(6)
            with _CACHE_LOCK:
                hit = _PLAY_CACHE.get(key)
            if hit and time.time() - hit[0] < 180:
                return hit[1], dict(hit[2])
            return self._playback(vid, ep)
        try:
            data = self._post_json(
                "/api/videos/%s/episodes/%s/playback" % (quote(vid), quote(ep)))
            d = (data or {}).get("data") or {}
            streams = d.get("streams") or {}
            main_url = html.unescape(str(streams.get("main") or "")).strip()
            hevc_url = html.unescape(str(streams.get("hevc") or "")).strip()
            url = hevc_url or main_url
            alt_url = main_url if hevc_url and main_url != hevc_url else ""
            cdn = d.get("cdn") or {}
            header = {"User-Agent": self.headers["User-Agent"],
                      "Referer": self.host + "/video/%s/" % vid,
                      "Origin": self.host}
            if cdn.get("authKey") and cdn.get("authValue"):
                header[str(cdn["authKey"])] = str(cdn["authValue"])
            if cdn.get("app"):
                header["x-cdn-app"] = str(cdn["app"])
            if url:
                with _CACHE_LOCK:
                    if len(_PLAY_CACHE) >= 60:
                        _PLAY_CACHE.clear()
                    _PLAY_CACHE[key] = (time.time(), url, dict(header), None,
                                        alt_url)
                self._shell_play_set(key, url, header, alt_url)
            return url, header
        finally:
            with _CACHE_LOCK:
                _PLAY_INFLIGHT.pop(key, None)
            ev.set()

    def _prefetch_play(self, vid, ep):
        try:
            url, header = self._playback(str(vid), str(ep))
            if url and ".m3u8" in url:
                key = str(vid) + ":" + str(ep)
                with _CACHE_LOCK:
                    _PLAY_VALIDATING.add(key)
                try:
                    ok = self._range_ok(url, header)
                finally:
                    with _CACHE_LOCK:
                        _PLAY_VALIDATING.discard(key)
                with _CACHE_LOCK:
                    hit = _PLAY_CACHE.get(key)
                if hit and not ok and len(hit) > 4 and hit[4] \
                        and ".m3u8" in hit[4] \
                        and self._range_ok(hit[4], header):
                    with _CACHE_LOCK:
                        _PLAY_CACHE[key] = (hit[0], hit[4], hit[2], True, "")
                    self._shell_play_set(key, hit[4], hit[2], "")
                elif hit:
                    with _CACHE_LOCK:
                        _PLAY_CACHE[key] = (hit[0], hit[1], hit[2], ok,
                                            hit[4] if len(hit) > 4 else "")
        except Exception:
            pass

    def playerContent(self, flag, id, vipFlags):
        parts = str(id).split(":")
        vid = parts[0].strip()
        ep = parts[1].strip() if len(parts) > 1 else "1"
        if not vid.isdigit():
            return {"parse": 0, "url": "", "header": dict(self.headers),
                    "msg": "无效 id"}
        url, header = self._playback(vid, ep)
        if url and ".m3u8" in url:
            try:
                threading.Thread(target=self._prefetch_play,
                                 args=(vid, ep), daemon=True).start()
                threading.Thread(target=self._prefetch_play,
                                 args=(vid, str(int(ep) + 1)),
                                 daemon=True).start()
            except Exception:
                pass
            return {"parse": 0, "url": url, "header": header}
        src = self._play_src(vid, ep)
        if src and ".m3u8" in src:
            return {"parse": 0, "url": src, "header": header}
        if src:
            return {"parse": 0, "url": src, "header": header}
        page = "%s/video/%s/?ep=%s" % (self.host, quote(vid), quote(ep))
        return {"parse": 1, "url": page, "header": dict(self.headers),
                "msg": "playback 没出直链(%s), 走嗅探" % (self._last_err or "空")}

    def _set_host(self, host):
        self.host = host.rstrip("/")
        self.headers["Referer"] = self.host + "/"
        self.headers["Origin"] = self.host
        _HOST_OK["host"] = self.host
        _HOST_OK["at"] = time.time()

    def _probe(self, host):
        raw = self._fetch_raw(host.rstrip("/") + "/api/ranks/hot?page=1",
                              tries=1, timeout=(2, 4))
        return len(raw) > 500 and b'"items"' in raw

    def _discover(self):
        found = []
        for pub in _PUBLISH:
            text = self._fetch_raw(pub, tries=1, timeout=(2, 5)).decode("utf-8", "ignore")
            if not text:
                continue
            subs = re.findall(r"'([a-z]{2,6})'\s*,\s*//", text)
            m = re.search(r"var urls\s*=\s*\[(.*?)\]", text, re.S)
            suffixes = re.findall(r"'([^']+)'", m.group(1)) if m else []
            for suf in suffixes:
                suf = suf.strip().strip("/")
                for sub in (subs[:3] or ["thu"]):
                    found.append("https://%s.%s" % (sub, suf))
            found += re.findall(r"https://[a-z0-9]+\.cloudfront\.net", text)
            if found:
                break
        return found

    def _ensure_host(self):
        if _HOST_OK["host"] == self.host and time.time() - _HOST_OK["at"] < 1800:
            return True
        if self._probe(self.host):
            self._set_host(self.host)
            return True
        return self._switch_host()

    def _switch_host(self):
        cands = []
        for h in list(getattr(self, "_cands", _HOSTS)) + self._discover():
            if h not in cands and h != self.host:
                cands.append(h)
        for h in cands:
            if self._probe(h):
                self._set_host(h)
                return True
        self._last_err = "all hosts down"
        return False

    def _range_ok(self, url, header):
        try:
            h = dict(header)
            h["Range"] = "bytes=0-511"
            sess = self._session()
            if sess is not None:
                r = sess.get(url, headers=h, timeout=(2, 2.5),
                             verify=False, stream=True)
                try:
                    raw = next(r.iter_content(512), b"") or b""
                finally:
                    r.close()
                return b"#EXTM3U" in raw
            req = urllib.request.Request(url, headers=h)
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(req, timeout=3, context=ctx) as r:
                raw = r.read(512)
            return b"#EXTM3U" in raw
        except Exception:
            return False

    def _play_src(self, vid, ep):
        for path in ("/video/%s/ep-%s/" % (quote(vid), quote(ep)),
                     "/video/%s/" % quote(vid)):
            try:
                text = self._fetch_raw(self.host + path).decode("utf-8", "ignore")
            except Exception:
                continue
            m = re.search(r'data-play-src="([^"]+\.m3u8[^"]*)"', text)
            if m:
                return html.unescape(m.group(1))
            m = re.search(r'post-video-player[^>]*data-src="([^"]+)"', text)
            if m:
                return html.unescape(m.group(1))
        return ""

    def _session(self):
        if _SESSION[0] is None:
            try:
                import requests as _rq
                import urllib3 as _u3
                _u3.disable_warnings()
                sess = _rq.Session()
                try:
                    from requests.adapters import HTTPAdapter
                    adapter = HTTPAdapter(pool_connections=4, pool_maxsize=8,
                                          max_retries=0)
                    sess.mount("https://", adapter)
                    sess.mount("http://", adapter)
                except Exception:
                    pass
                _SESSION[0] = sess
            except Exception:
                _SESSION[0] = False
        return _SESSION[0] or None

    def _get(self, path):
        url = self.host + path if path.startswith("/") else path
        for attempt in range(2):
            raw = self._fetch_raw(url)
            try:
                data = json.loads(raw.decode("utf-8", "ignore"))
                _HOST_OK["host"] = self.host
                _HOST_OK["at"] = time.time()
                return data
            except Exception:
                if attempt == 0 and path.startswith("/") and self._switch_host():
                    url = self.host + path
                    continue
                if attempt == 0:
                    raw = self._fetch_raw(url)
                    try:
                        return json.loads(raw.decode("utf-8", "ignore"))
                    except Exception:
                        return None
        return None

    def _fetch_raw(self, url, method="GET", body=None, extra=None,
                   tries=2, timeout=(3, 8)):
        h = dict(self.headers)
        h["Accept-Encoding"] = "gzip, deflate"
        if extra:
            h.update(extra)
        errs = []
        sess = self._session()
        if sess is not None:
            for _ in range(max(1, tries)):
                try:
                    r = sess.request(method, url, headers=h, data=body,
                                     timeout=timeout, verify=False)
                    if r.content:
                        self._last_err = ";".join(errs)
                        return r.content
                    errs.append("empty")
                except Exception as e:
                    errs.append("requests:" + type(e).__name__)
        else:
            errs.append("requests-import")
        try:
            if method == "GET":
                r = self.fetch(url, headers=h)
            else:
                r = self.post(url, headers=h, data=body)
            content = getattr(r, "content", None)
            if content:
                self._last_err = ";".join(errs)
                return content
            text = getattr(r, "text", "") or ""
            if text:
                self._last_err = ";".join(errs)
                return text.encode("utf-8", "ignore")
        except Exception as e:
            errs.append("fetch:" + type(e).__name__)
        best = b""
        for _ in range(2):
            try:
                req = urllib.request.Request(url, headers=h, method=method,
                                             data=body)
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=8, context=ctx) as r:
                    data = r.read()
                if len(data) > len(best):
                    best = data
                break
            except http.client.IncompleteRead as e:
                if e.partial and len(e.partial) > len(best):
                    best = e.partial
                errs.append("IncompleteRead")
            except Exception as e:
                errs.append(type(e).__name__)
                partial = getattr(e, "partial", b"") or b""
                if len(partial) > len(best):
                    best = partial
        if best[:2] == b"\x1f\x8b":
            try:
                import zlib
                best = zlib.decompressobj(31).decompress(best)
            except Exception:
                pass
        self._last_err = ";".join(errs)
        return best

    def _get_html(self, path):
        url = self.host + path if path.startswith("/") else path
        text = ""
        for attempt in range(2):
            raw = self._fetch_raw(url, timeout=(3, 10))
            t = raw.decode("utf-8", "ignore")
            if len(t) > len(text):
                text = t
            i = text.rfind("hg-card-grid")
            seg = text[i:] if i >= 0 else text
            if seg.count("hg-drama-card__cover-link") >= 24:
                break
            if attempt == 0 and not text and path.startswith("/") and self._switch_host():
                url = self.host + path
        return text

    def _post_json(self, path):
        url = self.host + path if path.startswith("/") else path
        for attempt in range(2):
            raw = self._fetch_raw(url, method="POST", body=b"{}",
                                  extra={"Content-Type": "application/json"})
            try:
                data = json.loads(raw.decode("utf-8", "ignore"))
                _HOST_OK["host"] = self.host
                _HOST_OK["at"] = time.time()
                return data
            except Exception:
                if attempt == 0 and path.startswith("/") and self._switch_host():
                    url = self.host + path
                    continue
                return None
        return None

    def _cards(self, text, slug=None, kw=None):
        """主列表区卡片(跳过猜你喜欢), 返回 (videos, pagecount)。"""
        if not text:
            return [], 0
        i = text.rfind("hg-card-grid")
        seg = text[i:] if i >= 0 else text
        videos = []
        seen = set()
        pat = re.compile(
            r'hg-drama-card__cover-link" href="/video/(\d+)/">'
            r'<img[^>]*data-src="([^"]+)"[^>]*alt="([^"]*)"')
        for m in pat.finditer(seg):
            vid, cover, title = m.group(1), m.group(2), html.unescape(m.group(3)).strip()
            if vid in seen or not title:
                continue
            if any(b in title.lower() for b in _BAN):
                continue
            seen.add(vid)
                        
            tail = seg[m.end():m.end() + 900]
            em = re.search(r'hg-drama-card__episode">([^<]+)<', tail)
            sm = re.search(r'hg-drama-card__score">([^<]+)<', tail)
            remark = (em.group(1).strip() if em else "")
            if sm:
                remark = (remark + " · " if remark else "") + sm.group(1).strip()
            videos.append({"vod_id": vid, "vod_name": title,
                           "vod_pic": self._cover(cover),
                           "vod_remarks": _mark(remark)})
        pagecount = 0
        if slug:
            pages = [int(x) for x in re.findall(
                r"/tag/%s/page/(\d+)/" % re.escape(slug), text)]
            pagecount = max(pages) if pages else 0
        elif kw:
            pages = [int(x) for x in re.findall(
                r'/search/video/[^/\x22\x27]+/(\d+)/', text)]
            pagecount = max(pages) if pages else 0
        return videos, pagecount

    def _diag(self, where):
        return {"vod_id": "diag", "vod_name": "黄果没取到数据(%s)" % where,
                "vod_pic": "", "vod_remarks": (getattr(self, "_last_err", "") or "接口返回空")[:120]}

    def _items(self, data):
        if not data:
            return []
        d = data.get("data") if isinstance(data, dict) and "data" in data else data
        if isinstance(d, list):
            return d
        if isinstance(d, dict):
            for k in ("items", "list", "results", "videos"):
                if isinstance(d.get(k), list):
                    return d[k]
        return []

    def _cover(self, cover):
        cover = html.unescape(str(cover or "")).strip()
        if not cover or cover.startswith("data:"):
            return ""
        if cover.startswith("//"):
            cover = "https:" + cover
        elif not cover.startswith("http"):
            cover = self.host + ("" if cover.startswith("/") else "/") + cover
                                                       
                                          
        if re.search(r"https?://pic\.[^/]+/", cover):
            try:
                base = self.getProxyUrl() if hasattr(self, "getProxyUrl") else ""
                if base and isinstance(base, str):
                    sep = "&" if "?" in base else "?"
                    return base + sep + "action=pic&url=" + quote_plus(cover) + "&f=cover.jpg"
            except Exception:
                pass
        return cover

    def localProxy(self, param):
        param = param or {}
        url = unquote(str(param.get("url") or param.get("pic") or ""))
        if not re.search(r"https?://pic\.[^/]+/", url):
            return [404, "text/plain; charset=utf-8", b"bad pic url"]
        if url in _IMG_CACHE:
            return [200, "image/jpeg", _IMG_CACHE[url]]
        content = b""
        last = None
        pic_headers = {"User-Agent": self.headers["User-Agent"],
                       "Referer": self.host + "/"}
        sess = self._session()
        if sess is not None:
            for _ in range(2):
                try:
                    _r = sess.get(url, headers=pic_headers,
                                  timeout=(2, 6), verify=False)
                    if _r.content:
                        content = _r.content
                        break
                except Exception as e:
                    last = e
        if not content:
            ctx = ssl._create_unverified_context()
            for _ in range(2):
                try:
                    req = urllib.request.Request(url, headers=pic_headers)
                    with urllib.request.urlopen(req, timeout=6, context=ctx) as r:
                        content = r.read()
                    break
                except Exception as e:
                    last = e
                    partial = getattr(e, "partial", b"") or b""
                    if len(partial) > len(content):
                        content = partial
        if not content:
            return [502, "text/plain; charset=utf-8",
                    ("pic fetch error: %s" % last).encode()]
        if content[:2] == b"\xff\xd8" or content[:4] == b"\x89PNG":
            out = content
        else:
            out = None
            try:
                from Crypto.Cipher import AES as _AES
                raw = _AES.new(_IMG_KEY, _AES.MODE_CBC, _IMG_IV).decrypt(
                    content[:len(content) // 16 * 16])
                pad = raw[-1]
                if 1 <= pad <= 16 and raw[-pad:] == bytes([pad]) * pad:
                    raw = raw[:-pad]
                out = raw
            except Exception:
                out = _aes_cbc_decrypt(content[:len(content) // 16 * 16],
                                       _IMG_KEY, _IMG_IV)
        if out and (out[:2] == b"\xff\xd8" or out[:4] == b"\x89PNG"):
            if len(_IMG_CACHE) >= 80:
                _IMG_CACHE.clear()
            _IMG_CACHE[url] = out
            return [200, "image/jpeg", out]
        return [502, "text/plain; charset=utf-8", b"pic decrypt failed"]

    def proxy(self, param):
        return self.localProxy(param)

    def _to_vod(self, it):
        if not it:
            return None
        vid = str(
            it.get("id")
            or it.get("video_id")
            or it.get("vod_id")
            or ""
        ).strip()
        if not vid:
            return None
        title = (it.get("title") or it.get("vod_name") or it.get("name") or vid).strip()
        if any(b in title.lower() for b in _BAN):
            return None
        cover = self._cover(it.get("cover") or it.get("vod_pic") or it.get("pic") or "")
        ep = it.get("episode_count") or it.get("total_episodes") or ""
        score = it.get("score") or ""
        if it.get("is_finished"):
            remark = f"全{ep}集" if ep else "全集"
        elif ep:
            remark = f"更新至{ep}集"
        else:
            remark = ""
        if score:
            remark = (remark + " · " if remark else "") + f"{score}分"
        return {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": cover,
            "vod_remarks": _mark(remark),
        }
