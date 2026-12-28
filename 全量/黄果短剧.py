# coding=utf-8
# 黄果短剧 TVBox Python 源
# 站点: http://zy66gw.fdxqupvz.cc (2026-12-28 探站生成, ext 可换镜像)
# 参考: 黄果公开 JSON 接口 + ai短剧助手脚本中的域名/去广逻辑
#
# 配置示例 (type=3 py源):
# {
#   "key": "py_huangguo",
#   "name": "黄果短剧",
#   "type": 3,
#   "api": "py_huangguo",
#   "searchable": 1,
#   "quickSearch": 1,
#   "filterable": 0,
#   "ext": "https://zy66gw.fdxqupvz.cc"
# }
#
# 说明:
# - 探站结论(2026-12-28 实打): 首页黄果短剧官网; 导航分类20个剔校园剩19
#   (/tag/{slug}/, 主列表 div.hg-card-grid 32条/页, 分页 /tag/{slug}/page/{pg}/,
#   都市共38页, 前4条站方置顶); 另实测重生/修仙/超能力/豪门/姐弟/异界/sm
#   7个标签页有内容一并列入, 共3榜+26标签=29分类(全站161标签不平铺)
# - 搜索 /search/video/{kw}/{pg}/ (都市39页); 详情 /api/videos/{id}
# - 播放 POST /api/videos/{id}/episodes/{ep}/playback 出 streams.main m3u8,
#   须带 x-cdn-auth 头(data.cdn.authValue), 不带清单0字节; 旧 /play?ep=
#   接口 video_url 为空已弃用; 封面 pic.bnghgs.cn AES加密走localProxy解密
# - v2(2026-12-28): 修 v1 手机没内容——调基类__init__、urllib自带取数、
#   封面永不抛错、空列表出诊断卡、英文文件名
# - 封面 pic.*.cn 是 AES-128-CBC 加密字节（2026-12-28 实测 pic.bnghgs.cn
#   直给壳子没图），走 localProxy 解密再返回真 JPEG，图床域名通配 pic.*
# - 站点经常换域，把最新域名写到 ext 即可

import gzip as _gzip
import html
import http.client
import json
import re
import ssl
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

# 导航19(剔校园)+实测有内容标签7, 2026-12-28 探站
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

# ---------- \u7eaf Python AES-128 \u89e3\u5bc6\uff08T \u8868\u7b49\u4ef7\u9006\u5bc6\u7801\uff09 ----------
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



class Spider(Spider):
    def __init__(self):
        # v2: 必须先调壳基类 __init__（v1 没调，壳 fetch/代理状态可能未初始化，
        # 列表取数全失败又被 _get 吞成空列表，手机上就是没内容）
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self._last_err = ""
        self.host = "https://zy66gw.fdxqupvz.cc"
        self.headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
            "Accept": "application/json, text/plain, */*",
            "Referer": self.host + "/",
            "Origin": self.host,
        }

    def init(self, extend=""):
        self.host = "https://zy66gw.fdxqupvz.cc"
        if extend and isinstance(extend, str):
            ext = extend.strip().rstrip("/")
            if ext.startswith("http"):
                self.host = ext
        self.headers = {
            "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
            "Accept": "application/json, text/plain, */*",
            "Referer": self.host + "/",
            "Origin": self.host,
        }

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
        return {"class": classes, "list": []}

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
            if not videos and page == 1:
                videos = [self._diag(tid)]
            return {"list": videos, "page": page,
                    "pagecount": page + 1 if videos else page,
                    "limit": 20, "total": 999999}
        slug = tid[4:] if tid.startswith("tag_") else tid
        if slug in ("xiaoyuan",) or any(b in slug for b in _BAN):
            return {"list": [self._diag("分类已剔除")], "page": page,
                    "pagecount": page, "limit": 32, "total": 0}
        path = "/tag/%s/" % quote(slug) if page == 1 else \
            "/tag/%s/page/%d/" % (quote(slug), page)
        text = self._get_html(path)
        videos, pagecount = self._cards(text, slug)
        if not videos and page == 1:
            videos = [self._diag(tid)]
        return {"list": videos, "page": page,
                "pagecount": pagecount or (page + 1 if videos else page),
                "limit": 32, "total": 999999}

    def detailContent(self, ids):
        vid = ids[0] if isinstance(ids, list) else str(ids)
        vid = str(vid).split(":")[0].strip()
        if not vid:
            return {"list": []}

        data = self._get(f"/api/videos/{quote(vid)}")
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
                # 标题过长时只保留集数名，避免播放列表爆炸
                if len(name) > 20 and str(n):
                    name = f"第{n}集"
                play_list.append(f"{name}${vid}:{n}")
        else:
            # 没有分集列表时按总集数生成
            total = int(ep_count or 1)
            for n in range(1, total + 1):
                play_list.append(f"第{n}集${vid}:{n}")

        vod = {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": cover,
            "vod_content": desc,
            "vod_play_from": "黄果专线",
            "vod_play_url": "#".join(play_list),
            "type_name": type_name,
            "vod_year": "",
            "vod_area": "",
            "vod_remarks": remarks,
            "vod_actor": (d.get("author") or {}).get("name", "") if isinstance(d.get("author"), dict) else "",
        }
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
        path = "/search/video/%s/" % quote(key) if page == 1 else \
            "/search/video/%s/%d/" % (quote(key), page)
        text = self._get_html(path)
        videos, pagecount = self._cards(text, None, kw=key)
        if not videos:
            # HTML 搜索拿不到时退 JSON 搜索
            data = self._get("/api/search?q=%s&page=%d" % (quote(key), page))
            for it in self._items(data):
                try:
                    v = self._to_vod(it)
                except Exception:
                    v = None
                if v:
                    videos.append(v)
        if not videos and page == 1:
            videos = [self._diag("search")]
        return {"list": videos, "page": page,
                "pagecount": pagecount or (page + 1 if videos else page),
                "limit": 32, "total": 999999}

    def playerContent(self, flag, id, vipFlags):
        parts = str(id).split(":")
        vid = parts[0].strip()
        ep = parts[1].strip() if len(parts) > 1 else "1"
        if not vid.isdigit():
            return {"parse": 0, "url": "", "header": dict(self.headers),
                    "msg": "无效 id"}
        # 2026-12-28 实打: POST playback 出 streams.main, 须带 x-cdn-auth
        data = self._post_json(
            "/api/videos/%s/episodes/%s/playback" % (quote(vid), quote(ep)))
        d = (data or {}).get("data") or {}
        streams = d.get("streams") or {}
        url = html.unescape(str(streams.get("main") or "")).strip()
        cdn = d.get("cdn") or {}
        if url and ".m3u8" in url:
            header = {"User-Agent": self.headers["User-Agent"],
                      "Referer": self.host + "/video/%s/" % vid,
                      "Origin": self.host}
            if cdn.get("authKey") and cdn.get("authValue"):
                header[str(cdn["authKey"])] = str(cdn["authValue"])
            if cdn.get("app"):
                header["x-cdn-app"] = str(cdn["app"])
            return {"parse": 0, "url": url, "header": header}
        page = "%s/video/%s/?ep=%s" % (self.host, quote(vid), quote(ep))
        return {"parse": 1, "url": page, "header": dict(self.headers),
                "msg": "playback 没出直链(%s), 走嗅探" % (self._last_err or "空")}

    def _get(self, path):
        url = self.host + path if path.startswith("/") else path
        raw = self._fetch_raw(url)
        try:
            return json.loads(raw.decode("utf-8", "ignore"))
        except Exception:
            # 截断 JSON 再拉一次
            raw = self._fetch_raw(url)
            try:
                return json.loads(raw.decode("utf-8", "ignore"))
            except Exception:
                return None

    def _fetch_raw(self, url, method="GET", body=None, extra=None):
        """urllib 主通道: gzip 解压、chunked 截断保留 partial、重试取最长。"""
        best = b""
        errs = []
        for _ in range(3):
            try:
                h = dict(self.headers)
                h["Accept-Encoding"] = "gzip"
                if extra:
                    h.update(extra)
                req = urllib.request.Request(url, headers=h, method=method,
                                             data=body)
                ctx = ssl._create_unverified_context()
                with urllib.request.urlopen(req, timeout=10, context=ctx) as r:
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
        if not best:
            # 壳 fetch 兜底
            try:
                r = self.fetch(url, headers=self.headers)
                text = r.text if hasattr(r, "text") else r.content.decode(
                    "utf-8", "ignore")
                best = text.encode("utf-8", "ignore")
            except Exception as e:
                errs.append("fetch:" + type(e).__name__)
        self._last_err = ";".join(errs)
        return best

    def _get_html(self, path):
        url = self.host + path if path.startswith("/") else path
        text = ""
        for _ in range(3):
            raw = self._fetch_raw(url)
            t = raw.decode("utf-8", "ignore")
            if len(t) > len(text):
                text = t
            # 主网格卡片够多才算没截断(站常 chunked 截断)
            i = text.rfind("hg-card-grid")
            seg = text[i:] if i >= 0 else text
            if seg.count("hg-drama-card__cover-link") >= 24:
                break
        return text

    def _post_json(self, path):
        url = self.host + path if path.startswith("/") else path
        raw = self._fetch_raw(url, method="POST", body=b"{}",
                              extra={"Content-Type": "application/json"})
        try:
            return json.loads(raw.decode("utf-8", "ignore"))
        except Exception:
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
            # 集数/评分在卡片后段
            tail = seg[m.end():m.end() + 900]
            em = re.search(r'hg-drama-card__episode">([^<]+)<', tail)
            sm = re.search(r'hg-drama-card__score">([^<]+)<', tail)
            remark = (em.group(1).strip() if em else "")
            if sm:
                remark = (remark + " · " if remark else "") + sm.group(1).strip()
            videos.append({"vod_id": vid, "vod_name": title,
                           "vod_pic": self._cover(cover),
                           "vod_remarks": remark})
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
        # pic.* 图床封面是 AES 加密字节，直给壳子没图，必须走 localProxy 解密
        # v2: 封面处理永不抛错，代理地址异常就回直链，绝不拖垮整个列表
        if re.search(r"https?://pic\.[^/]+/", cover):
            try:
                base = self.getProxyUrl()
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
        ctx = ssl._create_unverified_context()
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers={
                    "User-Agent": self.headers["User-Agent"],
                    "Referer": self.host + "/"})
                with urllib.request.urlopen(req, timeout=8, context=ctx) as r:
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
            "vod_remarks": remark,
        }

    def _sniff_m3u8(self, vid, ep):
        """从播放页 HTML 尝试提取 m3u8（成功率不高，仅作兜底）"""
        try:
            url = f"{self.host}/video/{quote(vid)}/"
            r = self.fetch(url, headers={
                **self.headers,
                "Accept": "text/html,application/xhtml+xml",
            })
            html = r.text if hasattr(r, "text") else str(r.content)
            # 常见直链
            ms = re.findall(r"https?://[^\s\"'<>]+\.m3u8[^\s\"'<>]*", html)
            if ms:
                return ms[0]
            # 拼 free 线（部分旧站结构）
            # 注意: 仅作尝试，很多镜像已失效
            guess = f"{self.host}/api/drama/hls/{vid}/{int(ep)-1}/play.m3u8?line=free"
            return ""
        except Exception:
            return ""
