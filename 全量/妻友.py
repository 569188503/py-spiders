#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 妻友社区 TVBox 爬虫 (py) v2
# 接口: qy2api.xyz /api/app (guest 登录 + media/home + media/play + 签名 m3u8)
# 封面: TVBox 本地代理解密 (原站图前 100 字节 XOR 加密); 取不到代理时退回用户自建 Worker 直链
# 搜索: /api/app/search/details 真搜索 (mediaType 1+2 合并去重, 学蝴蝶妻友插件)
# 详情: 相关推荐 (recommendGather/标签/同分类/短视频推荐) + 付费标注; 播放现取 media/play
import base64
import http.client
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import hmac
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import sys
sys.path.append("..")
try:
    from base.spider import Spider as _BaseSpider
except ImportError:
    class _BaseSpider:
        pass

# AES: 优先用 pycryptodome (快), 没有则用内置纯 Python 实现 (慢但一定能用)
try:
    from Crypto.Cipher import AES as _CryptoAES
    _HAS_CRYPTO = True
except ImportError:
    _CryptoAES = None
    _HAS_CRYPTO = False

RESPONSE_KEY = "vEukA&w15z4VAD3kAY#fkL#rBnU!WDhN"
REQUEST_KEY = "gH3nA7fR9tV1jY6z"
API_HOSTS = [
    "https://jinzvllg.qy2api.xyz",
    "https://omsuolmw.qy2api.xyz",
    "https://plpjkmhq.qy2api.xyz",
    "https://wuycafey.qy2api.xyz",
    "https://aueibdqp.qy2api.xyz",
    "https://drle7efgg9244.qy2api.xyz",
    "https://app7efgg9244.qy2api.xyz",
    "https://pwa7efgg9244.qy2api.xyz",
]
IMG_WORKER = "https://qiyou-img.zmm1546.workers.dev/"
IMG_HOST = "https://qiyouimage.arpuum.cn/"
IMG_XOR_KEY = b"2019ysapp7527"
PWA_REFERER = "https://d1kmvkv4iwtiup.7youapp6.com/"
# 分类 (id 与海阔规则一致; 名称用中性名)
CATEGORIES = [
    {"type_id": "376401", "type_name": "最新"},
    {"type_id": "342081", "type_name": "推荐"},
    {"type_id": "342083", "type_name": "国产"},
    {"type_id": "696021", "type_name": "原创"},
    {"type_id": "718901", "type_name": "短剧"},
    {"type_id": "342082", "type_name": "伦理"},
    {"type_id": "342088", "type_name": "日韩"},
    {"type_id": "717241", "type_name": "AI漫剧"},
    {"type_id": "342089", "type_name": "传媒"},
    {"type_id": "342085", "type_name": "网红"},
    {"type_id": "19201", "type_name": "动漫"},
    {"type_id": "10141", "type_name": "漫画"},
    {"type_id": "159061", "type_name": "欧美"},
    {"type_id": "696261", "type_name": "猎奇"},
    {"type_id": "696281", "type_name": "稀缺"},
]
CATEGORY_BY_ID = {item["type_id"]: item for item in CATEGORIES}


class ProtocolError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# 纯 Python AES (解密用, CBC). 与 pycryptodome 逐字节对过, AES-128/256 均通过.
# ---------------------------------------------------------------------------
_SBOX = (
    0x63,0x7c,0x77,0x7b,0xf2,0x6b,0x6f,0xc5,0x30,0x01,0x67,0x2b,0xfe,0xd7,0xab,0x76,
    0xca,0x82,0xc9,0x7d,0xfa,0x59,0x47,0xf0,0xad,0xd4,0xa2,0xaf,0x9c,0xa4,0x72,0xc0,
    0xb7,0xfd,0x93,0x26,0x36,0x3f,0xf7,0xcc,0x34,0xa5,0xe5,0xf1,0x71,0xd8,0x31,0x15,
    0x04,0xc7,0x23,0xc3,0x18,0x96,0x05,0x9a,0x07,0x12,0x80,0xe2,0xeb,0x27,0xb2,0x75,
    0x09,0x83,0x2c,0x1a,0x1b,0x6e,0x5a,0xa0,0x52,0x3b,0xd6,0xb3,0x29,0xe3,0x2f,0x84,
    0x53,0xd1,0x00,0xed,0x20,0xfc,0xb1,0x5b,0x6a,0xcb,0xbe,0x39,0x4a,0x4c,0x58,0xcf,
    0xd0,0xef,0xaa,0xfb,0x43,0x4d,0x33,0x85,0x45,0xf9,0x02,0x7f,0x50,0x3c,0x9f,0xa8,
    0x51,0xa3,0x40,0x8f,0x92,0x9d,0x38,0xf5,0xbc,0xb6,0xda,0x21,0x10,0xff,0xf3,0xd2,
    0xcd,0x0c,0x13,0xec,0x5f,0x97,0x44,0x17,0xc4,0xa7,0x7e,0x3d,0x64,0x5d,0x19,0x73,
    0x60,0x81,0x4f,0xdc,0x22,0x2a,0x90,0x88,0x46,0xee,0xb8,0x14,0xde,0x5e,0x0b,0xdb,
    0xe0,0x32,0x3a,0x0a,0x49,0x06,0x24,0x5c,0xc2,0xd3,0xac,0x62,0x91,0x95,0xe4,0x79,
    0xe7,0xc8,0x37,0x6d,0x8d,0xd5,0x4e,0xa9,0x6c,0x56,0xf4,0xea,0x65,0x7a,0xae,0x08,
    0xba,0x78,0x25,0x2e,0x1c,0xa6,0xb4,0xc6,0xe8,0xdd,0x74,0x1f,0x4b,0xbd,0x8b,0x8a,
    0x70,0x3e,0xb5,0x66,0x48,0x03,0xf6,0x0e,0x61,0x35,0x57,0xb9,0x86,0xc1,0x1d,0x9e,
    0xe1,0xf8,0x98,0x11,0x69,0xd9,0x8e,0x94,0x9b,0x1e,0x87,0xe9,0xce,0x55,0x28,0xdf,
    0x8c,0xa1,0x89,0x0d,0xbf,0xe6,0x42,0x68,0x41,0x99,0x2d,0x0f,0xb0,0x54,0xbb,0x16,
)
_INV_SBOX = (
    0x52,0x09,0x6a,0xd5,0x30,0x36,0xa5,0x38,0xbf,0x40,0xa3,0x9e,0x81,0xf3,0xd7,0xfb,
    0x7c,0xe3,0x39,0x82,0x9b,0x2f,0xff,0x87,0x34,0x8e,0x43,0x44,0xc4,0xde,0xe9,0xcb,
    0x54,0x7b,0x94,0x32,0xa6,0xc2,0x23,0x3d,0xee,0x4c,0x95,0x0b,0x42,0xfa,0xc3,0x4e,
    0x08,0x2e,0xa1,0x66,0x28,0xd9,0x24,0xb2,0x76,0x5b,0xa2,0x49,0x6d,0x8b,0xd1,0x25,
    0x72,0xf8,0xf6,0x64,0x86,0x68,0x98,0x16,0xd4,0xa4,0x5c,0xcc,0x5d,0x65,0xb6,0x92,
    0x6c,0x70,0x48,0x50,0xfd,0xed,0xb9,0xda,0x5e,0x15,0x46,0x57,0xa7,0x8d,0x9d,0x84,
    0x90,0xd8,0xab,0x00,0x8c,0xbc,0xd3,0x0a,0xf7,0xe4,0x58,0x05,0xb8,0xb3,0x45,0x06,
    0xd0,0x2c,0x1e,0x8f,0xca,0x3f,0x0f,0x02,0xc1,0xaf,0xbd,0x03,0x01,0x13,0x8a,0x6b,
    0x3a,0x91,0x11,0x41,0x4f,0x67,0xdc,0xea,0x97,0xf2,0xcf,0xce,0xf0,0xb4,0xe6,0x73,
    0x96,0xac,0x74,0x22,0xe7,0xad,0x35,0x85,0xe2,0xf9,0x37,0xe8,0x1c,0x75,0xdf,0x6e,
    0x47,0xf1,0x1a,0x71,0x1d,0x29,0xc5,0x89,0x6f,0xb7,0x62,0x0e,0xaa,0x18,0xbe,0x1b,
    0xfc,0x56,0x3e,0x4b,0xc6,0xd2,0x79,0x20,0x9a,0xdb,0xc0,0xfe,0x78,0xcd,0x5a,0xf4,
    0x1f,0xdd,0xa8,0x33,0x88,0x07,0xc7,0x31,0xb1,0x12,0x10,0x59,0x27,0x80,0xec,0x5f,
    0x60,0x51,0x7f,0xa9,0x19,0xb5,0x4a,0x0d,0x2d,0xe5,0x7a,0x9f,0x93,0xc9,0x9c,0xef,
    0xa0,0xe0,0x3b,0x4d,0xae,0x2a,0xf5,0xb0,0xc8,0xeb,0xbb,0x3c,0x83,0x53,0x99,0x61,
    0x17,0x2b,0x04,0x7e,0xba,0x77,0xd6,0x26,0xe1,0x69,0x14,0x63,0x55,0x21,0x0c,0x7d,
)
_RCON = (0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36,0x6c,0xd8,0xab,0x4d)


def _xtime(a):
    a <<= 1
    if a & 0x100:
        a ^= 0x11b
    return a & 0xff


def _gf_mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xtime(a)
        b >>= 1
    return r


def _expand_key(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[i*4:(i+1)*4]) for i in range(nk)]
    for i in range(nk, 4*(nr+1)):
        t = list(w[i-1])
        if i % nk == 0:
            t = [_SBOX[t[1]] ^ _RCON[i//nk - 1], _SBOX[t[2]], _SBOX[t[3]], _SBOX[t[0]]]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[x] for x in t]
        w.append([w[i-nk][j] ^ t[j] for j in range(4)])
    return w, nr


def _pure_aes_block_decrypt(key, block):
    w, nr = _expand_key(key)
    st = [[block[c*4 + r] for c in range(4)] for r in range(4)]

    def _add_rk(rnd):
        for c in range(4):
            for r in range(4):
                st[r][c] ^= w[rnd*4 + c][r]

    def _inv_shift():
        for r in range(1, 4):
            st[r] = st[r][-r:] + st[r][:-r]

    def _inv_sub():
        for r in range(4):
            for c in range(4):
                st[r][c] = _INV_SBOX[st[r][c]]

    def _inv_mix():
        for c in range(4):
            col = [st[r][c] for r in range(4)]
            st[0][c] = _gf_mul(col[0],14) ^ _gf_mul(col[1],11) ^ _gf_mul(col[2],13) ^ _gf_mul(col[3],9)
            st[1][c] = _gf_mul(col[0],9)  ^ _gf_mul(col[1],14) ^ _gf_mul(col[2],11) ^ _gf_mul(col[3],13)
            st[2][c] = _gf_mul(col[0],13) ^ _gf_mul(col[1],9)  ^ _gf_mul(col[2],14) ^ _gf_mul(col[3],11)
            st[3][c] = _gf_mul(col[0],11) ^ _gf_mul(col[1],13) ^ _gf_mul(col[2],9)  ^ _gf_mul(col[3],14)

    _add_rk(nr)
    for rnd in range(nr-1, 0, -1):
        _inv_shift()
        _inv_sub()
        _add_rk(rnd)
        _inv_mix()
    _inv_shift()
    _inv_sub()
    _add_rk(0)
    return bytes(st[r][c] for c in range(4) for r in range(4))


def _aes_cbc_decrypt(key, iv, ct):
    if len(ct) % 16:
        raise ValueError("ciphertext not a multiple of 16")
    if _HAS_CRYPTO:
        return _CryptoAES.new(key, _CryptoAES.MODE_CBC, iv).decrypt(ct)
    out = bytearray()
    prev = iv
    for i in range(0, len(ct), 16):
        blk = _pure_aes_block_decrypt(key, ct[i:i+16])
        out += bytes(a ^ b for a, b in zip(blk, prev))
        prev = ct[i:i+16]
    return bytes(out)


# ---------------------------------------------------------------------------
# 妻友响应解密 (ft KDF + AES-CBC)
# ---------------------------------------------------------------------------
def _ft(salt):
    t = RESPONSE_KEY.encode("utf-8") + salt
    r = len(t) // 2
    n = hashlib.sha256(t).digest()[8:24]
    fh = t[:r]
    tr = t[r:]
    sl = n + fh
    i = hashlib.sha256(sl).digest()
    al = tr + n
    c = hashlib.sha256(al).digest()
    key = i[0:8] + c[8:24] + i[24:32]
    iv = c[0:4] + i[12:20] + c[28:32]
    return key, iv


def _decrypt_data(data_b64url):
    raw = base64.urlsafe_b64decode(data_b64url + "=" * (-len(data_b64url) % 4))
    salt, ct = raw[:12], raw[12:]
    key, iv = _ft(salt)
    pt = _aes_cbc_decrypt(key, iv, ct)
    pad = pt[-1]
    if pad < 1 or pad > 16:
        raise ProtocolError("响应解密失败")
    pt = pt[:-pad]
    return json.loads(pt.decode("utf-8"))


def _b64url_decode(value):
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


# ---------------------------------------------------------------------------
# 签名与会话
# ---------------------------------------------------------------------------
def _session_string(sid):
    return (
        "DevType=Apple iPhone mobile;SysType=h5_pc;Ver=2.1.2;"
        "BuildID=Chrome 120.0.0.0;device_brand=;device_model=;"
        "system_name=Windows;system_version=10;sid=" + sid
    )


def _sign(d, path, session, ts, nonce):
    msg = "{}&{}&{}&{}&{}".format(d, path, session, ts, nonce)
    sig = hmac.new(REQUEST_KEY.encode(), msg.encode(), hashlib.sha1).hexdigest()
    return "timestamp={};sign={};nonce={}".format(ts, sig, nonce)


def _dur(sec):
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return ""
    return "{}:{:02d}".format(sec // 60, sec % 60)


def _views(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    if n >= 10000:
        return "{:.1f}万播放".format(n / 10000.0)
    if n > 0:
        return "{}播放".format(n)
    return ""


def _decrypt_cover(data):
    # 封面前 100 字节被 XOR 加密 (key 2019ysapp7527), 解开后才是正常图片
    out = bytearray(data)
    n = min(100, len(out))
    for i in range(n):
        out[i] ^= IMG_XOR_KEY[i % len(IMG_XOR_KEY)]
    return bytes(out)


def _sniff_image_mime(data):
    if len(data) >= 3 and data[0] == 0xFF and data[1] == 0xD8 and data[2] == 0xFF:
        return "image/jpeg"
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 6 and data[:3] == b"GIF":
        return "image/gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "application/octet-stream"


def _pay_text(value):
    try:
        t = int(value)
    except (TypeError, ValueError):
        return ""
    if t == 1:
        return "VIP"
    if t == 2:
        return "付费"
    return "免费"


def _diagnostic(message):
    return {"list": [{"vod_id": "diagnostic", "vod_name": "妻友 配置/协议诊断", "vod_pic": "", "vod_remarks": message}]}


class Spider(_BaseSpider):
    def __init__(self):
        self._initialized = False
        self._token = ""
        self._device_id = ""
        self._sid = ""
        self._timeout = 10
        self._ssl_context = None
        self._base_url = API_HOSTS[0]
        # 服务端对连续请求敏感: 两次 API 请求至少间隔 2 秒, 分类结果缓存 5 分钟
        self._last_api_time = 0.0
        self._api_min_interval = 2.0
        self._category_cache = {}
        self._detail_cache = {}
        self._dl = 0

    def _begin(self, budget=12, soft=False):
        # 入口强制重置(上一调用的剩余预算不能截断本次); 内部 soft 不重置
        if soft and getattr(self, "_dl", 0) > time.time():
            return
        self._dl = time.time() + budget
    def _remain(self):
        dl = getattr(self, "_dl", 0)
        return max(0.0, dl - time.time()) if dl else 12.0
    def _to(self, cap=6):
        return min(cap, max(1.0, self._remain()))

    def getName(self):
        return "妻友"

    def init(self, extend=""):
        self._device_id = str(uuid.uuid4())
        self._sid = str(uuid.uuid4()).replace("-", "")
        self._ssl_context = ssl.create_default_context()
        self._initialized = True

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        return None

    def homeContent(self, filter=False):
        return {"class": [{"type_id": item["type_id"], "type_name": item["type_name"]} for item in CATEGORIES], "filters": {}}

    def homeVideoContent(self):
        self._begin(12)
        return self.categoryContent("342081", 1, False, {})

    def categoryContent(self, tid, pg, filter=False, extend=None):
        self._begin(12)
        category = CATEGORY_BY_ID.get(str(tid))
        if not category:
            return _diagnostic("不支持的分类")
        page = max(1, int(pg or 1))
        cache_key = (str(tid), page)
        cached = self._category_cache.get(cache_key)
        if cached and time.time() - cached[0] < 300:
            r = cached[1]
            return {"list": list(r["list"]), "page": r["page"], "pagecount": r["pagecount"], "limit": r["limit"], "total": r["total"]}
        try:
            data = self._api("/api/app/media/home", "POST", {"id": int(tid), "sort": 0, "pageNum": page, "pageSize": 20})
            items = data.get("mediaList") or []
            if not items and page <= 1:
                return _diagnostic("分类接口无内容：域名/网络异常或该分类暂无，稍后重试")
            result = {"list": [self._summary(it) for it in items], "page": page, "pagecount": page + (1 if items else 0), "limit": len(items), "total": len(items)}
            self._category_cache[cache_key] = (time.time(), result)
            return result
        except Exception as error:
            return _diagnostic(self._public_error(error))

    def detailContent(self, ids):
        self._begin(18)
        vid = str(ids[0] if isinstance(ids, (list, tuple)) else ids)
        if not re.fullmatch(r"\d+", vid):
            return _diagnostic("无效影片 ID")
        try:
            data = self._api("/api/app/media/play", "POST", {"id": int(vid), "isCollet": False})
            info = data.get("mediaInfo") or {}
            if not info:
                return _diagnostic("详情无返回")
            if not str(info.get("videoUrl") or ""):
                return _diagnostic("该视频暂无播放地址")
            vod = self._summary(dict(info, id=vid))
            # 选集只存影片 id, 点播时 playerContent 现取 media/play 签名 (防直链过期)
            play_from = "妻友"
            play_url = "正片$" + vid
            related = self._related(info, data, vid)
            if related:
                eps = []
                for it in related:
                    name = re.sub(r"[$#\r\n]", " ", str(it.get("title") or it.get("name") or it.get("id"))).strip()[:40] or str(it.get("id"))
                    eps.append(name + "$" + str(it.get("id")))
                play_from += "$$$相关推荐"
                play_url += "$$$" + "#".join(eps)
            vod.update({
                "vod_year": "",
                "vod_area": "",
                "vod_actor": "",
                "vod_director": "",
                "vod_content": str(info.get("desc") or info.get("title") or ""),
                "vod_play_from": play_from,
                "vod_play_url": play_url,
            })
            return {"list": [vod]}
        except Exception as error:
            return _diagnostic(self._public_error(error))

    def _related(self, media, data, current_id):
        # 学蝴蝶妻友: recommendGather -> 标签 -> 同分类 -> 短视频推荐, 首个非空即用, 上限18
        attempts = []
        gather = (data or {}).get("recommendGather")
        gitems = gather if isinstance(gather, list) else ((gather.get("mediaList") or gather.get("list") or []) if isinstance(gather, dict) else [])
        if gitems:
            attempts.append((None, gitems))
        tags = []
        for key in ("tagInfoList", "topics"):
            if isinstance(media.get(key), list):
                tags += media[key]
        for tag in tags:
            tag_id = str(tag.get("id") or tag.get("tagId") or "") if isinstance(tag, dict) else ""
            if tag_id.isdigit():
                attempts.append((("/api/app/media/tag/details",
                    {"contentType": int(media.get("contentType") or 1), "sort": 1, "id": int(tag_id), "pageNum": 1, "pageSize": 18}), None))
                break
        cat = media.get("categoryId")
        if str(cat or "").isdigit() and int(cat):
            attempts.append((("/api/app/media/home", {"id": int(cat), "sort": 1, "pageNum": 1, "pageSize": 18}), None))
        attempts.append((("/api/app/media/short/recommend", {"pageNum": 1, "pageSize": 18, "type": None}), None))
        seen, result = set(), []
        for req, items in attempts:
            if items is None:
                if self._remain() < 4:
                    break
                try:
                    items = self._api(req[0], "POST", req[1]).get("mediaList") or []
                except Exception:
                    items = []
            for it in items or []:
                iid = str(it.get("id") or it.get("vId") or it.get("videoId") or "")
                if not iid or iid == str(current_id) or iid in seen:
                    continue
                seen.add(iid)
                result.append(dict(it, id=iid))
                if len(result) >= 18:
                    return result
            if result:
                return result
        return result

    def searchContent(self, key, quick=False, pg=1):
        self._begin(15)
        keyword = str(key or "").strip()
        page = max(1, int(pg or 1))
        if not keyword:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        # 真搜索 (学蝴蝶妻友): mediaType 1 视频 + 2 图文, 合并去重; 单类失败不影响另一类
        all_items, has_more, last_error = [], False, None
        for media_type in (1, 2):
            try:
                data = self._api("/api/app/search/details", "POST",
                    {"content": keyword, "mediaType": media_type, "sort": 0, "pageNum": page, "pageSize": 20})
                items = data.get("mediaList") or []
                if len(items) >= 20:
                    has_more = True
                all_items += items
            except Exception as error:
                last_error = error
        seen, matched = set(), []
        for it in all_items:
            iid = str(it.get("id") or it.get("vId") or it.get("videoId") or "")
            if not iid or iid in seen:
                continue
            seen.add(iid)
            matched.append(dict(it, id=iid))
        if not matched:
            if last_error is not None and page <= 1:
                return _diagnostic(self._public_error(last_error))
            if page > 1:
                return {"list": [], "page": page, "pagecount": page, "limit": 0, "total": 0}
            return _diagnostic("未找到「%s」相关内容" % keyword)
        return {"list": [self._summary(it) for it in matched], "page": page,
                "pagecount": page + (1 if has_more else 0), "limit": len(matched), "total": len(matched)}

    def playerContent(self, flag, id, vipFlags=None):
        self._begin(15)
        raw = urllib.parse.unquote(str(id or "")).strip()
        headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
            "Referer": PWA_REFERER,
            "Origin": PWA_REFERER.rstrip("/"),
        }
        try:
            if re.fullmatch(r"\d+", raw):
                # 播放现取 (学蝴蝶妻友): 重新拉 media/play 拿最新 videoUrl 再签名
                data = self._api("/api/app/media/play", "POST", {"id": int(raw), "isCollet": False})
                video_url = str((data.get("mediaInfo") or {}).get("videoUrl") or "")
                if not video_url:
                    return {"parse": 1, "url": "", "header": {}, "msg": "该视频暂无播放地址"}
            elif re.fullmatch(r"[A-Za-z0-9_\-/]+\.m3u8", raw):
                video_url = raw  # 旧收藏兼容: 选集里存的是 m3u8 路径
            else:
                return {"parse": 1, "url": "", "header": {}, "msg": "无效播放地址"}
            return {"parse": 0, "url": self._build_m3u8(video_url), "header": headers}
        except Exception as error:
            return {"parse": 1, "url": "", "header": {}, "msg": self._public_error(error)}

    def localProxy(self, params):
        self._begin(10)
        params = params or {}
        if params.get("type") != "qiyou_cover":
            return [403, "text/plain; charset=utf-8", b"not used"]
        path = urllib.parse.unquote(str(params.get("url") or "")).strip().lstrip("/")
        if not path or ".." in path or not re.fullmatch(r"[A-Za-z0-9_\-./]+", path):
            return [403, "text/plain; charset=utf-8", b"bad cover path"]
        # 先直连原站取加密图, 失败则走用户自建 Worker
        data = None
        for target in (IMG_HOST + path, IMG_WORKER + path):
            try:
                req = urllib.request.Request(target, headers={
                    "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
                    "Referer": PWA_REFERER,
                    "Accept": "image/*",
                })
                ctx = self._ssl_context or ssl.create_default_context()
                with urllib.request.urlopen(req, timeout=self._to(6), context=ctx) as resp:
                    try:
                        body = resp.read(8 * 1024 * 1024 + 1)
                    except http.client.IncompleteRead as e:
                        body = e.partial or b""  # chunked 截断: 用已收到的部分
                    if resp.status == 200 and len(body) <= 8 * 1024 * 1024 and body:
                        data = body
                        break
            except Exception:
                continue
        if not data:
            return [502, "text/plain; charset=utf-8", b"cover fetch failed"]
        # 直连拿到的是 XOR 加密图 (文件头被打乱), Worker 返回的已是干净图:
        # 先看文件头, 不是图片就解密一次再判断
        mime = _sniff_image_mime(data)
        if mime == "application/octet-stream":
            data = _decrypt_cover(data)
            mime = _sniff_image_mime(data)
        if not mime.startswith("image/"):
            return [502, "text/plain; charset=utf-8", b"cover decode failed"]
        return [200, mime, data]

    # ------------------------------------------------------------------
    # 内部: 登录 / API / 签名 m3u8
    # ------------------------------------------------------------------
    def _ensure_initialized(self):
        if not self._initialized:
            self.init("")

    def _ensure_login(self):
        self._ensure_initialized()
        if not self._token:
            self._login()

    def _login(self):
        # 串行逐域名 (并行游客注册易触发服务端限流/断连, 实测 RemoteDisconnected);
        # 每域名短超时 + 12s 共享总时限封顶, 不再 3轮×8域名×10s 叠乘
        last_error = None
        hosts = [self._base_url] + [h for h in API_HOSTS if h != self._base_url]
        for host in hosts:
            if self._remain() < 1.5:
                break
            try:
                tok = self._login_once(host)
            except Exception as error:
                last_error = error
                continue
            if tok:
                self._token = tok
                self._base_url = host
                return
        raise ProtocolError("登录失败/超时（总时限内未连上任一域名）") from last_error

    def _login_once(self, base_url):
        session = _session_string(self._sid)
        ts = int(time.time())
        nonce = str(uuid.uuid4())
        path = "/api/app/login/guest"
        body = json.dumps({"devID": self._device_id, "affCode": "{}"}).encode("utf-8")
        request = urllib.request.Request(
            base_url + path,
            data=body,
            headers={
                "Content-Type": "application/json;charset=UTF-8",
                "Accept": "application/json",
                "X-User-Agent": session,
                "x-api-key": _sign("", path, session, ts, nonce),
                "qiyou.authSessionEpoch": "1",
                "qiyou.authRequestCredentialScope": "transitionOrigin",
            },
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self._to(4), context=self._ssl_context) as response:
            try:
                raw = response.read(1024 * 1024 + 1)
            except http.client.IncompleteRead as e:
                raw = e.partial or b""
            if response.status != 200 or len(raw) > 1024 * 1024:
                raise ProtocolError("登录请求失败")
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise ProtocolError("登录响应无效") from error
        if not isinstance(payload, dict) or payload.get("code") != 200:
            raise ProtocolError("登录未通过")
        data_field = payload.get("data")
        if not isinstance(data_field, str) or not data_field:
            raise ProtocolError("登录无数据")
        try:
            data = _decrypt_data(data_field)
        except Exception as error:
            raise ProtocolError("登录响应解密失败") from error
        # JWT 在解密后的数据里 (token 字段), 不在响应顶层
        token = data.get("token") or payload.get("token") or ""
        if not isinstance(token, str) or not token:
            raise ProtocolError("登录未返回 token")
        return token

    def _api(self, path, method, body_obj):
        self._ensure_login()
        last_error = None
        for attempt in range(3):
            try:
                return self._api_with_token(path, method, body_obj, allow_relogin=True)
            except ProtocolError as error:
                if "code 1000" in str(error) and attempt < 2:
                    last_error = error
                    if self._remain() < 3:
                        raise
                    time.sleep(min(2 * (attempt + 1), max(0, self._remain() - 2)))
                    continue
                raise
        raise last_error

    def _api_with_token(self, path, method, body_obj, allow_relogin):
        hosts = [self._base_url] + [h for h in API_HOSTS if h != self._base_url]
        last_error = None
        for host in hosts:
            if self._remain() < 1.5:
                break
            try:
                return self._api_once(host, path, method, body_obj)
            except urllib.error.HTTPError as error:
                if error.code == 401 and allow_relogin:
                    self._token = ""
                    self._login()
                    return self._api_with_token(path, method, body_obj, allow_relogin=False)
                raise ProtocolError("HTTP {}".format(error.code)) from error
            except (urllib.error.URLError, ssl.SSLError, TimeoutError, ConnectionError) as error:
                last_error = error
                continue
            except ProtocolError as error:
                if "code 1000" in str(error) or "总时限" in str(error):
                    raise
                # 该域名返回无效/解密失败/HTTP 错误: 换下一个域名继续, 别一挂全挂
                last_error = error
                continue
        raise ProtocolError("API 无可用域名：" + (str(last_error) if last_error else "网络连接失败")) from last_error

    def _api_once(self, base_url, path, method, body_obj):
        now = time.time()
        wait = self._api_min_interval - (now - self._last_api_time)
        if wait > 0:
            if wait >= self._remain() - 1:
                raise ProtocolError("请求超时（总时限）")
            time.sleep(wait)
        self._last_api_time = time.time()
        session = _session_string(self._sid)
        ts = int(time.time())
        nonce = str(uuid.uuid4())
        body = json.dumps(body_obj).encode("utf-8")
        headers = {
            "Content-Type": "application/json;charset=UTF-8",
            "Accept": "application/json",
            "Authorization": self._token,
            "X-User-Agent": session,
            "x-api-key": _sign(self._token, path, session, ts, nonce),
            "qiyou.authSessionEpoch": "1",
            "qiyou.authRequestCredentialScope": "transitionOrigin",
        }
        request = urllib.request.Request(base_url + path, data=body, headers=headers, method=method)
        with urllib.request.urlopen(request, timeout=self._to(8), context=self._ssl_context) as response:
            try:
                raw = response.read(4 * 1024 * 1024 + 1)
            except http.client.IncompleteRead as e:
                raw = e.partial or b""  # chunked 截断整页被丢是列表0条根因, 用 partial 继续解密
            if len(raw) > 4 * 1024 * 1024:
                raise ProtocolError("API 响应过大")
            if response.status != 200:
                raise ProtocolError("HTTP {}".format(response.status))
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise ProtocolError("API 响应无效") from error
        if not isinstance(payload, dict):
            raise ProtocolError("API 响应无效")
        code = payload.get("code")
        if code == 1000:
            raise ProtocolError("code 1000 (会话失效)")
        if code != 200:
            raise ProtocolError("API code {}".format(code))
        data_field = payload.get("data")
        if not isinstance(data_field, str) or not data_field:
            raise ProtocolError("API 无数据")
        try:
            data = _decrypt_data(data_field)
        except Exception as error:
            raise ProtocolError("响应解密失败") from error
        self._base_url = base_url
        return data

    def _build_m3u8(self, video_url):
        self._ensure_login()
        api_path = "/api/app/media/h5/m3u8/" + video_url
        ts = int(time.time())
        nonce = str(uuid.uuid4())
        # 注意: 这里 session 字段为空, HMAC 消息里是两个 & 连写
        msg = "{}&{}&&{}&{}".format(self._token, api_path, ts, nonce)
        sig = hmac.new(REQUEST_KEY.encode(), msg.encode(), hashlib.sha1).hexdigest()
        return "{}?token={}&timestamp={}&sign={}&nonce={}".format(
            self._base_url + api_path,
            urllib.parse.quote(self._token, safe=""),
            ts, sig, nonce,
        )

    def _summary(self, item):
        vid = str(item.get("id") or "")
        title = str(item.get("title") or "未知标题")
        cover = str(item.get("coverImg") or item.get("cover") or "")
        if cover.startswith("http"):
            if "qiyouimage.arpuum.cn" in cover:
                cover = re.sub(r"^https?://qiyouimage\.arpuum\.cn/", "", cover)
            else:
                cover = ""
        cover = cover.lstrip("/")
        pic = ""
        if cover:
            # 封面走 TVBox 本地代理解密 (原站图是 XOR 加密的, 直链显示会是坏图);
            # 取不到代理地址时退回用户自建 Worker 直链
            try:
                proxy_base = self.getProxyUrl()
            except Exception:
                proxy_base = ""
            if proxy_base:
                pic = proxy_base + "&do=py&type=qiyou_cover&url=" + urllib.parse.quote(cover, safe="") + "&f=cover.jpg"
            else:
                pic = IMG_WORKER + cover
        remarks = [part for part in (_dur(item.get("playTime")), _views(item.get("watchTimes")), _pay_text(item.get("payType"))) if part]
        return {"vod_id": vid, "vod_name": title, "vod_pic": pic, "vod_remarks": " · ".join(remarks)}

    @staticmethod
    def _public_error(error):
        if isinstance(error, ProtocolError):
            return str(error)
        if isinstance(error, urllib.error.HTTPError):
            return "API HTTP 错误 {}".format(error.code)
        if isinstance(error, urllib.error.URLError):
            return "API 网络连接失败"
        return "请求失败: " + type(error).__name__
