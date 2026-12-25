# 51 chi gua wang - TVBox spider (T4)
#   site: https://mfdxy.ropxrmul.cc/  (mirror: https://i5has.pyoogujcn.cc/)
#   landing pages: https://twu78.cc/ https://twu77.cc/ https://51cgo4.com/
#         current host is auto-discovered from these jump pages
#   layout: Typecho + Mirages; list card cover in [xz]-bg-loader-url;
#         detail dplayer data-config carries m3u8 (h264 /videos5/, h265 /m3m/)
#   cover: pic.mmgbaa.cn images are AES-128-CBC encrypted; local image
#         service decrypts and serves the real bytes
#   gallery: detail body z-image-loader-url set, served as pics:// lines
#   play: AES-128 HLS direct link, auth_key ~2h; detail keeps stable id only,
#         playerContent probes the stream before returning a direct link
import re
import json
import base64
import threading
import time
import sys

try:
    from urllib.parse import quote as _quote, unquote as _unquote
    from urllib.request import build_opener, ProxyHandler, Request, urlopen
    from urllib.error import URLError, HTTPError
    _PY3 = True
except ImportError:
    from urllib import quote as _quote, unquote as _unquote
    from urllib2 import build_opener, ProxyHandler, Request, urlopen, URLError, HTTPError
    _PY3 = False

try:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
except ImportError:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from SocketServer import ThreadingMixIn

    class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
        daemon_threads = True

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        def __init__(self):
            pass

        def getName(self):
            return u""

        def init(self, extend=""):
            pass

        def homeContent(self, filter=False):
            return {"class": [], "list": []}

        def homeVideoContent(self):
            return {"list": []}

        def categoryContent(self, tid, pg="1", filter=False, extend=None, *args, **kwargs):
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}

        def detailContent(self, ids):
            return {"list": []}

        def searchContent(self, key, quick=False, pg="1", *args, **kwargs):
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}

        def playerContent(self, flag, id, vipFlags=None, *args, **kwargs):
            return {"parse": 1, "url": ""}

        def localProxy(self, params, *args, **kwargs):
            return []

        def isVideo(self):
            return True

        def manualVideoCheck(self):
            return 0

try:
    _STR = basestring
except NameError:
    _STR = str

try:
    _UNI = unicode
except NameError:
    _UNI = str


def _txt(s, default=u""):
    if s is None:
        return default
    if isinstance(s, _UNI):
        return s
    if isinstance(s, bytes):
        try:
            return s.decode("utf-8")
        except Exception:
            return s.decode("utf-8", "ignore")
    try:
        return _UNI(s)
    except Exception:
        return default


def _q(s):
    try:
        b = _txt(s).encode("utf-8")
    except Exception:
        b = s
    try:
        return _quote(b)
    except Exception:
        return _quote(_txt(s).encode("utf-8", "ignore"))


def _unescape(s):
    s = _txt(s)
    if not s:
        return s
    try:
        from HTMLParser import HTMLParser
        _hp = HTMLParser()
        try:
            return _txt(_hp.unescape(s))
        except Exception:
            pass
    except Exception:
        try:
            import html as _html
            return _txt(_html.unescape(s))
        except Exception:
            pass
    def _num(m):
        try:
            v = m.group(1)
            if v[:1] in ("x", "X"):
                return unichr(int(v[1:], 16))
            return unichr(int(v, 10))
        except Exception:
            return m.group(0)
    s = re.sub(u"&#(x[0-9a-fA-F]+|[0-9]+);", _num, s)
    for _a, _b in ((u"&amp;", u"&"), (u"&lt;", u"<"), (u"&gt;", u">"),
                   (u"&quot;", u'"'), (u"&#39;", u"'"), (u"&nbsp;", u" ")):
        s = s.replace(_a, _b)
    return s


def _is_alive(t):
    try:
        return t.is_alive()
    except Exception:
        try:
            return t.isAlive()
        except Exception:
            return False


# ---------------- \u5e38\u91cf ----------------
BASE_URL = "https://mfdxy.ropxrmul.cc"
FALLBACK_HOSTS = ["https://mfdxy.ropxrmul.cc", "https://i5has.pyoogujcn.cc"]
LANDING_HOSTS = ["https://twu78.cc/", "https://twu77.cc/", "https://51cgo4.com/"]
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
HOME_BUDGET = 12
BUDGET = 15
PAGE_SIZE = 25
MAX_LINE_BYTES = 1900

_BIG = {"type": "rect", "ratio": 1.33}

# \u5206\u7c7b\uff08\u7ad9\u5185\u5bfc\u822a 26 \u9879\uff1b\u7f51\u9ec4\u5408\u96c6/\u5403\u74dc\u699c\u5355/\u539f\u521b\u535a\u4e3b\u6309\u539f\u7a3f\u6ce8\u8bb0\u201c\u5df2\u6309\u9700\u6c42\u79fb\u9664\u201d\u672a\u5217\uff1b
# \u4eca\u65e5\u5403\u74dc wpcz \u4e0e AI\u6210\u4eba\u77ed\u5267 cbdj \u4e0d\u5728\u5bfc\u822a\u5185\u4f46\u5b9e\u6d4b\u6709\u5185\u5bb9\uff0c\u5c5e\u9690\u85cf\u5206\u7c7b\uff0c\u5df2\u5217\uff09
CATEGORIES = [
    ("wpcz", u"\u4eca\u65e5\u5403\u74dc"),
    ("rdsj", u"\u70ed\u95e8\u5927\u74dc"),
    ("whhl", u"\u7f51\u7ea2\u9ed1\u6599"),
    ("whmx", u"\u660e\u661f\u7206\u6599"),
    ("bkdg", u"\u5fc5\u770b\u5927\u74dc"),
    ("thjx", u"\u63a2\u82b1\u7cbe\u9009"),
    ("gcjq", u"\u56fd\u4ea7\u89c6\u9891"),
    ("cbdj", u"AI\u6210\u4eba\u77ed\u5267"),
    ("51djc", u"51\u539f\u521b\u77ed\u5267"),
    ("dcbq", u"\u64e6\u8fb9\u64a9\u9a9a"),
    ("snsn", u"\u9a9a\u7537\u9a9a\u5973"),
    ("lldd", u"\u4f26\u7406\u9053\u5fb7"),
    ("ldcg", u"\u9886\u5bfc\u5e72\u90e8"),
    ("mrds", u"\u6bcf\u65e5\u5927\u8d5b"),
    ("sjb", u"\u7ade\u6280\u5403\u74dc"),
    ("jpll", u"\u8f6f\u840c\u751c\u59b9"),
    ("ysyl", u"\u6210\u4eba\u89c6\u9891"),
    ("hwcg", u"\u6d77\u5916\u5403\u74dc"),
    ("cgxw", u"\u5403\u74dc\u65b0\u95fb"),
    ("qubk", u"\u5403\u74dc\u770b\u620f"),
    ("rrcg", u"\u4eba\u4eba\u5403\u74dc"),
    ("qghj", u"\u74dc\u53cb\u70b9\u64ad"),
    ("zzs", u"\u6027\u7231\u6280\u5de7"),
    ("51hd", u"\u5f80\u671f\u6d3b\u52a8"),
]

# ---------- \u5c01\u9762\u56fe AES-128-CBC \u89e3\u5bc6\u53c2\u6570\uff08\u7ad9\u5185 image.20260416.js \u786c\u7f16\u7801\uff09 ----------
IMG_AES_KEY = b"f5d965df75336270"
IMG_AES_IV = b"97b60394abc2fbe1"
IMG_CACHE = {}
IMG_CACHE_MAX = 80


def _is_img_magic(data):
    if not data or len(data) < 4:
        return False
    if data[:2] == b"\xff\xd8":
        return True
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return True
    if data[:3] == b"GIF":
        return True
    if data[:4] == b"RIFF" and len(data) >= 12 and data[8:12] == b"WEBP":
        return True
    return False


def _guess_img_type(url, data):
    if data[:2] == b"\xff\xd8":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and len(data) >= 12 and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:3] == b"GIF":
        return "image/gif"
    ext = _txt(url).lower().rsplit("?", 1)[0].rsplit(".", 1)[-1]
    return {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
            "webp": "image/webp", "gif": "image/gif"}.get(ext, "image/jpeg")


def _img_like_url(url):
    u = _txt(url).lower()
    return ("/xiao/" in u or "/upload" in u or u.endswith(".jpeg")
            or u.endswith(".jpg") or u.endswith(".png")
            or u.endswith(".gif") or u.endswith(".webp"))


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
    if isinstance(key, _STR):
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
    if isinstance(block, _STR):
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
    if _PY3:
        return bytes(out)
    return str(out)


def _aes_cbc_decrypt(data, key, iv):
    if not data or len(data) % 16 != 0 or len(data) < 16:
        return None
    try:
        w = _key_expansion(key)
        dw = list(w)
        for i in range(1, 10):
            for j in range(4):
                dw[i * 4 + j] = _inv_mix_word(w[i * 4 + j])
        if isinstance(iv, _STR):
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
            if isinstance(blk, _STR):
                prev = [ord(c) for c in blk]
            else:
                prev = list(bytearray(blk))
        plain = bytes(out) if _PY3 else str(out)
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


# ---------------- \u53d6\u6d41\uff08urllib \u76f4\u8fde + \u5899\u949f\u9884\u7b97\uff09 ----------------
def _make_opener(direct=False):
    try:
        if direct:
            return build_opener(ProxyHandler({}))
        return build_opener()
    except Exception:
        try:
            return build_opener()
        except Exception:
            return None


_OPENER = _make_opener()
_OPENER_DIRECT = _make_opener(True)
_PROXY = [u""]


def _extend_proxy(extend):
    try:
        if isinstance(extend, dict):
            for k in ("proxy", "http", "https"):
                v = extend.get(k)
                if v:
                    return _txt(v)
        s = _txt(extend).strip()
        if s[:1] == "{":
            d = json.loads(s)
            if isinstance(d, dict):
                for k in ("proxy", "http", "https"):
                    v = d.get(k)
                    if v:
                        return _txt(v)
        elif s.startswith("http"):
            return s
    except Exception:
        pass
    return u""


def _apply_proxy(p):
    p = _txt(p).strip()
    if not p:
        return
    global _OPENER
    try:
        if "://" not in p:
            p = "http://" + p
        _OPENER = build_opener(ProxyHandler({"http": p, "https": p}))
        _PROXY[0] = p
    except Exception:
        pass


def _looks_site(html):
    t = _txt(html)
    if len(t) < 1500:
        return False
    return (u"post-card-" in t) or (u"loadBannerDirect" in t)


def _wire(s):
    s = _txt(s)
    if _PY3:
        return s
    try:
        b = s.encode("utf-8")
    except Exception:
        return s
    try:
        for ch in b:
            if ch > "\x7f":
                b = _quote(b, ":/?&=%#")
                break
    except Exception:
        pass
    return b


def _wire_headers(hd):
    out = {}
    try:
        for k, v in hd.items():
            out[_wire(k)] = _wire(v)
    except Exception:
        pass
    return out


def _http_get(url, timeout=8, headers=None):
    hd = {"User-Agent": UA,
          "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
          "Accept-Language": "zh-CN,zh;q=0.9"}
    if headers:
        hd.update(headers)
    wire_url = _wire(url)
    wire_hd = _wire_headers(hd)
    box = {}

    def fetch(opener, out):
        try:
            req = Request(wire_url, headers=wire_hd)
            if opener is not None:
                resp = opener.open(req, timeout=timeout)
            else:
                resp = urlopen(req, timeout=timeout)
        except HTTPError as e:
            out["status"] = e.code
            out["url"] = _txt(url)
            try:
                out["data"] = e.read()
            except Exception:
                out["data"] = b""
            return
        except Exception:
            out["status"] = 0
            out["url"] = _txt(url)
            out["data"] = b""
            return
        try:
            out["status"] = resp.getcode()
        except Exception:
            out["status"] = 200
        try:
            out["url"] = resp.geturl()
        except Exception:
            out["url"] = _txt(url)
        try:
            out["data"] = resp.read()
        except Exception:
            out["data"] = b""

    def run():
        try:
            fetch(_OPENER, box)
            if box.get("status", 0) == 0 and _PROXY[0] and _OPENER_DIRECT is not None:
                fetch(_OPENER_DIRECT, box)
        except Exception:
            box["status"] = 0
            box["url"] = _txt(url)
            box["data"] = b""

    t = threading.Thread(target=run)
    try:
        t.setDaemon(True)
    except Exception:
        pass
    t.start()
    t.join(timeout)
    if _is_alive(t):
        return 0, url, b""
    return box.get("status", 0), box.get("url", url), box.get("data", b"")


def _origin_of(url):
    u = _txt(url)
    try:
        m = re.match(r"(https?://[^/]+)", u)
        if m:
            return m.group(1)
    except Exception:
        pass
    return u.rstrip("/")


# ---------------- \u56fe\u6e90\u670d\u52a1 ----------------
_IMG_SERVER = [None]
_IMG_PORT = [0]
_IMG_LOCK = threading.Lock()


def _img_fetch(url):
    if not url:
        return None
    if url in IMG_CACHE:
        return IMG_CACHE[url]
    status, final, data = _http_get(url, timeout=10,
                                    headers={"User-Agent": UA, "Referer": BASE_URL + "/"})
    if status != 200 or not data:
        return None
    body = data
    if not _is_img_magic(body):
        dec = _aes_cbc_decrypt(body, IMG_AES_KEY, IMG_AES_IV)
        if dec and len(dec) > 100 and _is_img_magic(dec):
            body = dec
    ctype = _guess_img_type(url, body)
    if len(IMG_CACHE) >= IMG_CACHE_MAX:
        IMG_CACHE.clear()
    IMG_CACHE[url] = (body, ctype)
    return (body, ctype)


class _ImgHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            path = _txt(self.path)
            if not path.startswith("/d/"):
                self.send_response(404)
                self.end_headers()
                return
            b64 = path[3:].split("?")[0].split("/")[0]
            try:
                raw = _b64dec(b64)
            except Exception:
                self.send_response(404)
                self.end_headers()
                return
            url = _txt(raw)
            if not url.startswith("http"):
                self.send_response(404)
                self.end_headers()
                return
            got = _img_fetch(url)
            if got is None:
                self.send_response(404)
                self.end_headers()
                return
            body, ctype = got
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            try:
                total = len(body)
                off = 0
                while off < total:
                    self.wfile.write(body[off:off + 8192])
                    off += 8192
            except Exception:
                pass
        except Exception:
            try:
                self.send_response(500)
                self.end_headers()
            except Exception:
                pass

    def log_message(self, *args):
        pass


def _start_img_service():
    if _IMG_SERVER[0] is not None:
        return _IMG_PORT[0]
    with _IMG_LOCK:
        if _IMG_SERVER[0] is not None:
            return _IMG_PORT[0]
        for port in range(18100, 18120):
            try:
                srv = ThreadingHTTPServer(("127.0.0.1", port), _ImgHandler)
                try:
                    srv.daemon_threads = True
                except Exception:
                    pass
                t = threading.Thread(target=srv.serve_forever)
                try:
                    t.setDaemon(True)
                except Exception:
                    pass
                t.start()
                _IMG_SERVER[0] = srv
                _IMG_PORT[0] = port
                return port
            except Exception:
                continue
    return 0


def _img_url(url):
    if not url or not _img_like_url(url):
        return _txt(url)
    port = _start_img_service()
    if not port:
        return _txt(url)
    try:
        b64 = _b64enc(_txt(url).encode("utf-8"))
    except Exception:
        return _txt(url)
    return "http://127.0.0.1:%d/d/%s" % (port, b64)


def _b64enc(b):
    try:
        s = _txt(base64.b64encode(b))
    except Exception:
        return u""
    s = s.replace(u"+", u"-").replace(u"/", u"_")
    return s.rstrip(u"=")


def _b64dec(s):
    s = _txt(s).replace(u"-", u"+").replace(u"_", u"/")
    s = s + u"=" * (-len(s) % 4)
    try:
        return base64.b64decode(_wire(s))
    except Exception:
        pass
    try:
        import binascii
        return binascii.a2b_base64(_wire(s))
    except Exception:
        return b""


def _seg_lines(flag, items):
    lines = []
    cur = u""
    for it in items:
        add = it if not cur else u"#" + it
        try:
            n = len((cur + add).encode("utf-8"))
        except Exception:
            n = len(cur) + len(add)
        if cur and n > MAX_LINE_BYTES:
            lines.append((flag, cur))
            cur = it
        else:
            cur = cur + add
    if cur:
        lines.append((flag, cur))
    return lines


class Spider(BaseSpider):
    Name = u"51\u5403\u74dc\u7f51"
    _HOST_CACHE = ""

    def __init__(self, *args, **kwargs):
        self.host = BASE_URL
        self._last_detail_url = ""
        self._preload_threads = []
        self._home_html = u""
        self._home_ts = 0
        try:
            _start_img_service()
        except Exception:
            pass

    def init(self, extend="", *args, **kwargs):
        try:
            _apply_proxy(_extend_proxy(extend))
        except Exception:
            pass
        try:
            _start_img_service()
        except Exception:
            pass

    def destroy(self):
        for t in self._preload_threads:
            try:
                if _is_alive(t):
                    t.join(timeout=2)
            except Exception:
                pass
        self._preload_threads = []

    def getName(self):
        return self.Name

    def isVideo(self):
        return True

    def manualVideoCheck(self):
        return 0

    # ---------- \u57df\u540d\u89e3\u6790\uff08\u61d2\u52a0\u8f7d\uff0c\u5899\u949f\u9884\u7b97\u5185\u5b8c\u6210\uff09 ----------

    def _resolve_host(self, budget=8):
        cached = _txt(type(self)._HOST_CACHE)
        if cached:
            self.host = cached
            return
        try:
            bud = float(budget)
        except Exception:
            bud = 8.0
        bud = max(4.0, min(bud, 10.0))
        deadline = time.time() + bud
        found = [u""]
        seen = []

        def claim(h):
            hh = _txt(h).rstrip("/")
            if hh and not found[0]:
                found[0] = hh

        def probe(h):
            if found[0] or time.time() > deadline:
                return
            hh = _txt(h).rstrip("/")
            if not hh:
                return
            for x in seen:
                if x == hh:
                    return
            seen.append(hh)
            left = deadline - time.time()
            if left <= 0.8:
                return
            try:
                status, final, data = _http_get(hh + "/", timeout=min(5.0, max(2.0, left)))
            except Exception:
                return
            try:
                if status == 200 and data and _looks_site(_txt(data)):
                    eff = _origin_of(final)
                    claim(eff if eff else hh)
            except Exception:
                pass

        def worker_direct():
            try:
                probe(self.host)
                for h in FALLBACK_HOSTS:
                    if found[0] or time.time() > deadline:
                        return
                    probe(h)
            except Exception:
                pass

        def worker_landing():
            try:
                for lp in LANDING_HOSTS:
                    if found[0] or time.time() > deadline:
                        return
                    status = 0
                    page = u""
                    try:
                        status, final, pdata = _http_get(lp, timeout=4)
                        page = _txt(pdata) if pdata else u""
                    except Exception:
                        status = 0
                    if status != 200 or not page:
                        continue
                    cands = []
                    try:
                        for m in re.finditer(r'href="(https?://[^"]+)"', page):
                            c = _txt(m.group(1)).rstrip("/")
                            if c:
                                cands.append(c)
                    except Exception:
                        cands = []
                    for c in cands[:6]:
                        probe(c)
                        if found[0]:
                            return
            except Exception:
                pass

        ts = []
        for fn in (worker_direct, worker_landing):
            try:
                t = threading.Thread(target=fn)
                try:
                    t.setDaemon(True)
                except Exception:
                    pass
                ts.append(t)
                t.start()
            except Exception:
                pass
        while time.time() < deadline:
            if found[0]:
                break
            alive = False
            for t in ts:
                try:
                    if _is_alive(t):
                        alive = True
                        break
                except Exception:
                    pass
            if not alive:
                break
            time.sleep(0.1)
        if found[0]:
            self.host = found[0]
            type(self)._HOST_CACHE = found[0]

    def _get(self, url, budget=BUDGET):
        deadline = time.time() + budget
        try:
            self._resolve_host(max(2, min(6, budget - 2)))
        except Exception:
            pass
        hosts = [self.host] + [h for h in FALLBACK_HOSTS if _txt(h).rstrip("/") != _txt(self.host).rstrip("/")]
        for h in hosts:
            if time.time() > deadline:
                break
            real_url = url
            if _txt(h).rstrip("/") != _txt(self.host).rstrip("/"):
                real_url = url.replace(_txt(self.host).rstrip("/"), _txt(h).rstrip("/"))
            left = deadline - time.time()
            if left <= 0:
                break
            try:
                status, final, data = _http_get(real_url, timeout=min(8, max(2, int(left))))
                if status == 200 and data and len(data) > 1000:
                    try:
                        eff = _origin_of(final)
                        if eff and eff != _txt(self.host).rstrip("/"):
                            type(self)._HOST_CACHE = eff
                            self.host = eff
                    except Exception:
                        pass
                    return _txt(data)
            except Exception:
                pass
        return u""

    # ---------- \u63d0\u53d6 ----------

    def _preload_images(self, urls, cap=12):
        todo = []
        for u in urls:
            if u and isinstance(u, _STR) and u.startswith("http") and _img_like_url(u) and u not in IMG_CACHE:
                if u not in todo:
                    todo.append(u)
        if not todo:
            return

        def run():
            try:
                for u in todo[:cap]:
                    try:
                        _img_fetch(u)
                    except Exception:
                        pass
            except Exception:
                pass

        try:
            t = threading.Thread(target=run)
            try:
                t.setDaemon(True)
            except Exception:
                pass
            self._preload_threads.append(t)
            t.start()
        except Exception:
            pass

    def _extract_videos_from_html(self, html):
        videos = []
        if not html:
            return videos
        cards = re.split(r'id="post-card-', html)
        for card in cards[1:]:
            try:
                vid_m = re.match(r"(\d+)", card)
                if not vid_m:
                    continue
                vid = vid_m.group(1)
                art = card[:4000]
                pic = u""
                pic_m = re.search(r'[xz]-bg-loader-url="([^"]+)"', art)
                if pic_m:
                    pic = _txt(pic_m.group(1))
                t_m = re.search(r'itemprop="headline"[^>]*>(.*?)</h2>', art, re.DOTALL)
                if not t_m:
                    t_m = re.search(r'class="post-card-title"[^>]*>(.*?)</h2>', art, re.DOTALL)
                title = u""
                if t_m:
                    title = re.sub(r'<div class="wrap">.*?</div>', u"", t_m.group(1), flags=re.DOTALL)
                    title = re.sub(r'<[^>]+>', u"", title)
                    title = _unescape(title).strip()
                if not title:
                    title = vid
                if title == vid and not pic:
                    continue
                author = u""
                a_m = re.search(r'<span[^>]*itemprop="author"[^>]*>(.*?)</span>', art, re.DOTALL)
                if a_m:
                    author = re.sub(r'<[^>]+>', u"", a_m.group(1)).strip(u" \u2022").strip()
                if not author:
                    a_m2 = re.search(r'itemprop="author"[^>]*>.{0,200}?itemprop="name"[^>]*content="([^"]+)"', art, re.DOTALL)
                    if a_m2:
                        author = _txt(a_m2.group(1))
                if not author:
                    a_m3 = re.search(r'<meta itemprop="name" content="([^"]+)"/>', art)
                    if a_m3:
                        author = _txt(a_m3.group(1))
                d_m = re.search(r'itemprop="datePublished" content="([^"]+)"', art)
                date = d_m.group(1)[:10] if d_m else u""
                remarks = u" / ".join([x for x in [author, date] if x])
                videos.append({
                    "vod_id": vid,
                    "vod_name": title,
                    "vod_pic": _img_url(pic),
                    "vod_remarks": remarks,
                    "style": dict(_BIG),
                })
                if len(videos) >= 30:
                    break
            except Exception:
                continue
        raw_pics = []
        for v in videos:
            raw_pics.append(v.get("vod_pic", u""))
        self._preload_images(raw_pics)
        return videos

    def _extract_play_urls(self, html):
        urls = []
        if not html:
            return urls
        pos = 0
        while True:
            try:
                idx = html.find("data-config='", pos)
                if idx < 0:
                    break
                start = idx + len("data-config='")
                depth = 0
                end = None
                for i in range(start, min(start + 20000, len(html))):
                    c = html[i]
                    if c == "{":
                        depth += 1
                    elif c == "}":
                        depth -= 1
                        if depth == 0:
                            end = i + 1
                            break
                if end is None:
                    break
                pos = end
                try:
                    d = json.loads(html[start:end])
                except Exception:
                    continue
                v = d.get("video") or {}
                if isinstance(v, dict):
                    u = _txt(v.get("url", u""))
                    if u.startswith("https") and u not in urls:
                        urls.append(u)
                v2 = d.get("video_h265") or {}
                if isinstance(v2, dict):
                    u2 = _txt(v2.get("url", u""))
                    if u2.startswith("https") and u2 not in urls:
                        urls.append(u2)
            except Exception:
                break
        return urls

    def _extract_gallery(self, html):
        imgs = []
        if not html:
            return imgs
        s = html.find('itemprop="articleBody"')
        if s < 0:
            return imgs
        e = html.find('class="dplayer"', s)
        body = html[s:e] if e > 0 else html[s:s + 60000]
        for m in re.finditer(r'[xz]-image-loader-url="([^"]+)"', body):
            u = _txt(m.group(1))
            if u.startswith("http") and u not in imgs:
                imgs.append(u)
        return imgs

    def _extract_article_body(self, html):
        s = html.find('itemprop="articleBody"')
        if s < 0:
            return u""
        e = html.find('class="dplayer"', s)
        body = html[s:e] if e > 0 else html[s:s + 60000]
        blocks = []
        pat = re.compile(r'<p[^>]*>(.*?)</p>|<h2[^>]*>(.*?)</h2>', re.DOTALL)
        for m in pat.finditer(body):
            try:
                if m.group(1) is not None:
                    text = re.sub(r'<img[^>]*>', u"", m.group(1))
                    text = re.sub(r'<a[^>]*>(.*?)</a>', r'\1', text)
                    text = re.sub(r'<[^>]+>', u"", text)
                    text = _unescape(text).strip()
                    if len(text) > 5 and u"51\u5403\u74dc\u6700\u65b0\u5730\u5740" not in text and u"\u90ae\u7bb1" not in text:
                        blocks.append((u"para", text))
                else:
                    text = re.sub(r'<[^>]+>', u"", m.group(2) or u"")
                    text = _unescape(text).strip()
                    if text:
                        blocks.append((u"h2", text))
            except Exception:
                continue
        return u"\n\n".join([u"## " + b[1] if b[0] == u"h2" else b[1] for b in blocks])

    def _extract_meta_description(self, html):
        m_json = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
        if m_json:
            try:
                data = json.loads(m_json.group(1))
                for item in data.get("@graph", []):
                    if item.get("@type") == "Article":
                        desc = item.get("description", "")
                        if desc:
                            return _txt(desc)
            except Exception:
                pass
        d_m = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', html)
        if d_m:
            return _txt(d_m.group(1))
        return u""

    # ---------- \u5951\u7ea6\u65b9\u6cd5 ----------

    def _home_page(self):
        now = time.time()
        if self._home_html and (now - self._home_ts) < 30:
            return self._home_html
        html = self._get(self.host + "/", budget=HOME_BUDGET)
        if html:
            self._home_html = html
            self._home_ts = now
        return html

    def _diag_card(self):
        bits = []
        try:
            for h in [self.host] + FALLBACK_HOSTS[:1]:
                name = _txt(h).split("//")[-1].split("/")[0][:14]
                try:
                    status, final, data = _http_get(h + "/", timeout=5)
                    bits.append(u"%s=%s/%d" % (name, status, len(data or b"")))
                except Exception:
                    bits.append(u"%s=ERR" % name)
        except Exception:
            pass
        return {"vod_id": u"-1",
                "vod_name": u"DG " + u" ".join(bits),
                "vod_pic": u"",
                "vod_remarks": u"net check"}

    def homeContent(self, filter=False, *args, **kwargs):
        classes = [{"type_id": tid, "type_name": name} for tid, name in CATEGORIES]
        result = {"class": classes, "list": []}
        try:
            result["list"] = self._extract_videos_from_html(self._home_page())
        except Exception:
            pass
        if not result["list"]:
            result["list"] = [self._diag_card()]
        return result

    def homeVideoContent(self, *args, **kwargs):
        try:
            return {"list": self._extract_videos_from_html(self._home_page())}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg="1", filter=False, extend=None):
        videos = []
        pagecount = 0
        try:
            page = int(pg) if _txt(pg).isdigit() else 1
            tid = _txt(tid)
            if page <= 1:
                url = "%s/category/%s/" % (self.host, tid)
            else:
                url = "%s/category/%s/%d/" % (self.host, tid, page)
            html = self._get(url)
            videos = self._extract_videos_from_html(html)
            pi = re.search(r'class="page-info">\s*(\d+)\s*/\s*(\d+)\s*<', html)
            if pi:
                pagecount = int(pi.group(2))
        except Exception:
            pass
        pc = pagecount if pagecount > 0 else 1
        return {
            "list": videos,
            "page": int(pg) if _txt(pg).isdigit() else 1,
            "pagecount": pc,
            "limit": len(videos),
            "total": pc * PAGE_SIZE,
        }

    def detailContent(self, ids, *args, **kwargs):
        if isinstance(ids, _STR):
            ids = [ids]
        vid = u""
        try:
            vid = _txt(ids[0])
        except Exception:
            try:
                vid = _txt(ids.get(0))
            except Exception:
                vid = u""
        vod = {
            "vod_id": vid,
            "vod_name": u"",
            "vod_pic": u"",
            "vod_remarks": u"",
            "type_name": u"",
            "vod_content": u"",
            "vod_play_from": u"",
            "vod_play_url": u"",
        }
        try:
            detail_url = "%s/archives/%s/" % (self.host, vid)
            self._last_detail_url = detail_url
            html = self._get(detail_url)
            if not html:
                return {"list": [vod]}
            t_m = re.search(r'<meta[^>]+itemprop="headline"[^>]+content="([^"]+)"', html)
            if t_m:
                vod["vod_name"] = _unescape(t_m.group(1)).strip()
            else:
                t_m = re.search(r'<h1[^>]*itemprop="headline"[^>]*>(.*?)</h1>', html, re.DOTALL)
                if not t_m:
                    t_m = re.search(r'<h1[^>]*>(.*?)</h1>', html, re.DOTALL)
                if t_m:
                    vod["vod_name"] = _unescape(re.sub(r'<[^>]+>', u"", t_m.group(1))).strip()
            pic = u""
            pic_m = re.search(r'<meta[^>]+itemprop="image"[^>]+content="([^"]+)"', html)
            if pic_m:
                pic = _txt(pic_m.group(1))
            if not pic:
                g0 = self._extract_gallery(html)
                if g0:
                    pic = g0[0]
            vod["vod_pic"] = _img_url(pic)
            cats = []
            for m in re.finditer(r'href="/category/([^"/]+)/"[^>]*>([^<]{1,12})<', html):
                try:
                    cats.append((_txt(m.group(1)), _unescape(m.group(2)).strip()))
                except Exception:
                    pass
            if cats:
                vod["type_name"] = cats[0][1]
            author = u""
            date_published = u""
            date_modified = u""
            keywords = u""
            m_json = re.search(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', html, re.DOTALL)
            if m_json:
                try:
                    data = json.loads(m_json.group(1))
                    for item in data.get("@graph", []):
                        if item.get("@type") == "Article":
                            try:
                                author = _txt(item.get("author", {}).get("name", u""))
                            except Exception:
                                author = u""
                            date_published = _txt(item.get("datePublished", u""))
                            date_modified = _txt(item.get("dateModified", u""))
                            keywords = _txt(item.get("keywords", u""))
                            break
                except Exception:
                    pass
            if not author:
                a_m = re.search(r'<meta[^>]+itemprop="author"[^>]+content="([^"]+)"', html)
                if not a_m:
                    a_m = re.search(r'<meta[^>]+name="author"[^>]+content="([^"]+)"', html)
                if a_m:
                    author = _txt(a_m.group(1))
            if not date_published:
                dp_m = re.search(r'itemprop="datePublished"[^>]+content="([^"]+)"', html)
                if not dp_m:
                    dp_m = re.search(r'<meta[^>]+property="article:published_time"[^>]+content="([^"]+)"', html)
                if dp_m:
                    date_published = _txt(dp_m.group(1))
            if not date_modified:
                dm_m = re.search(r'itemprop="dateModified"[^>]+content="([^"]+)"', html)
                if dm_m:
                    date_modified = _txt(dm_m.group(1))
            if not keywords:
                kw_m = re.search(r'<meta[^>]+name="keywords"[^>]+content="([^"]*)"', html)
                if kw_m:
                    keywords = _txt(kw_m.group(1))
            meta_parts = []
            if author:
                meta_parts.append(u"\u4f5c\u8005\uff1a" + author)
            if date_published:
                meta_parts.append(u"\u53d1\u5e03\uff1a" + date_published[:10])
            if date_modified and date_modified[:10] != date_published[:10]:
                meta_parts.append(u"\u66f4\u65b0\uff1a" + date_modified[:10])
            if cats:
                cat_names = u"\u3001".join([c[1] for c in cats[:5]])
                meta_parts.append(u"\u5206\u7c7b\uff1a" + cat_names)
            if keywords:
                meta_parts.append(u"\u6807\u7b7e\uff1a" + keywords)
            vod["vod_remarks"] = u" | ".join(meta_parts)
            parts = []
            if meta_parts:
                tag_bits = []
                for c in cats[:5]:
                    tag_bits.append(u'[a=cr:{"name":"%s"}/]%s[/a]' % (c[1], c[1]))
                if keywords:
                    for kw in [k.strip() for k in keywords.split(u",")]:
                        if kw:
                            tag_bits.append(u'[a=cr:{"name":"%s"}/]%s[/a]' % (kw, kw))
                if tag_bits:
                    parts.append(u" ".join(tag_bits))
                parts.append(u" | ".join(meta_parts))
            full_body = self._extract_article_body(html)
            meta_desc = self._extract_meta_description(html)
            if full_body:
                parts.append(u"\n" + full_body)
            elif meta_desc:
                parts.append(u"\n" + meta_desc)
            vod["vod_content"] = u"\n".join(parts)
            urls = self._extract_play_urls(html)
            h264 = [u for u in urls if "/videos5/" in u]
            h265 = [u for u in urls if "/m3m/" in u]
            other = [u for u in urls if u not in h264 and u not in h265]
            lines_from = []
            lines_url = []
            if h264:
                items = [u"\u7b2c%d\u96c6$%s" % (i + 1, u) for i, u in enumerate(h264)]
                for flag, line in _seg_lines(u"\u539f\u753b", items):
                    lines_from.append(flag)
                    lines_url.append(line)
            if h265:
                items = [u"\u7b2c%d\u96c6$%s" % (i + 1, u) for i, u in enumerate(h265)]
                for flag, line in _seg_lines(u"H265", items):
                    lines_from.append(flag)
                    lines_url.append(line)
            if other:
                items = [u"\u7b2c%d\u96c6$%s" % (i + 1, u) for i, u in enumerate(other)]
                for flag, line in _seg_lines(u"\u539f\u753b", items):
                    lines_from.append(flag)
                    lines_url.append(line)
            gallery = self._extract_gallery(html)
            if gallery:
                gurls = [_img_url(u) for u in gallery]
                gitems = []
                cur = u"pics://"
                for gu in gurls:
                    add = gu if cur == u"pics://" else u"&&" + gu
                    try:
                        n = len((cur + add).encode("utf-8"))
                    except Exception:
                        n = len(cur) + len(add)
                    if cur != u"pics://" and n > MAX_LINE_BYTES:
                        gitems.append(cur)
                        cur = u"pics://" + gu
                    else:
                        cur = cur + add
                if cur != u"pics://":
                    gitems.append(cur)
                for gl in gitems:
                    lines_from.append(u"\u753b\u5eca\u6a21\u5f0f")
                    lines_url.append(gl)
            if lines_from:
                vod["vod_play_from"] = u"$$$".join(lines_from)
                vod["vod_play_url"] = u"$$$".join(lines_url)
            else:
                vod["vod_play_from"] = u"\u539f\u753b"
                vod["vod_play_url"] = u"\u5b8c\u6574\u89c2\u770b$" + detail_url
        except Exception:
            pass
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        videos = []
        pagecount = 0
        page = int(pg) if _txt(pg).isdigit() else 1
        try:
            kw = _q(key)
            if page <= 1:
                url = "%s/search/%s/" % (self.host, kw)
            else:
                url = "%s/search/%s/%d/" % (self.host, kw, page)
            html = self._get(url)
            videos = self._extract_videos_from_html(html)
            pi = re.search(r'class="page-info">\s*(\d+)\s*/\s*(\d+)\s*<', html)
            if pi:
                pagecount = int(pi.group(2))
        except Exception:
            pass
        pc = pagecount if pagecount > 0 else 1
        return {"list": videos, "page": page, "pagecount": pc, "limit": len(videos), "total": pc * PAGE_SIZE}

    def _probe_media(self, url, timeout=6):
        try:
            status, final, data = _http_get(url, timeout=timeout,
                                            headers={"User-Agent": UA,
                                                     "Referer": BASE_URL + "/",
                                                     "Accept": "*/*",
                                                     "Range": "bytes=0-1023"})
            if status in (200, 206):
                if data[:7] == b"#EXTM3U":
                    return True
                return None
            if status in (403, 404):
                return False
            return None
        except Exception:
            return None

    def playerContent(self, flag, id, vipFlags=None):
        try:
            u = _txt(id).strip()
            if not u:
                return {"parse": 1, "url": self._last_detail_url or (self.host + "/")}
            if u.startswith("pics://"):
                return {"parse": 0, "url": u}
            if u.startswith("http"):
                ok = self._probe_media(u)
                if ok is True:
                    return {"parse": 0, "url": u, "header": {"User-Agent": UA}}
                if ok is False:
                    return {"parse": 1, "url": self._last_detail_url or (self.host + "/")}
                return {"parse": 0, "url": u, "header": {"User-Agent": UA}}
            return {"parse": 1, "url": self._last_detail_url or (self.host + "/")}
        except Exception:
            try:
                return {"parse": 1, "url": self._last_detail_url or (self.host + "/")}
            except Exception:
                return {"parse": 1, "url": BASE_URL + "/"}

    def localProxy(self, params):
        try:
            if isinstance(params, dict):
                do = _txt(params.get("do", u""))
                url = _txt(params.get("url", u""))
            else:
                do = u""
                url = u""
                qs = _txt(params)
                for part in qs.replace("?", "&").split("&"):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        if k == "do":
                            do = _unquote(v)
                        elif k == "url":
                            url = _unquote(v)
            if do == "img" and url:
                got = _img_fetch(url)
                if got is not None:
                    body, ctype = got
                    return [200, ctype, body]
                return [404, "text/plain", b"not found"]
            if do in ("ts", "hls", "m3u8") and url:
                status, final, data = _http_get(url, timeout=12, headers={"User-Agent": UA})
                if status in (200, 206) and data:
                    ctype = "application/x-mpegURL" if do in ("hls", "m3u8") else "video/MP2T"
                    return [200, ctype, data]
                return [404, "text/plain", b"not found"]
        except Exception:
            pass
        return []
