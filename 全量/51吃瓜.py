#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
51吃瓜 TVBox py源
集成51视频的图片处理机制 + 动态域名解析 + 播放优化
"""

import sys
import re
import json
import base64
import hashlib
import os
import ssl
import gzip
import threading
import time
import random
from base64 import b64decode, b64encode
from urllib.parse import quote, unquote, urljoin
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
    from base.spider import Spider
except ImportError:
    class Spider:
        def fetch(self, url, headers=None, **kw):
            req = urllib.request.Request(url, headers=headers or {}, method='GET')
            with urllib.request.urlopen(req, timeout=15, context=_SSL) as r:
                raw = r.read()
            class _R:
                pass
            o = _R(); o.text = raw.decode('utf-8', 'ignore'); o.content = raw
            return o

try:
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False


# =====================================================================
# 纯 Python AES-128-CBC 解密兜底（TVBox 自带 Python 常无 pycryptodome，
# 无它时图片 AES 解密会静默失败导致全站无图；有 Crypto 时优先用 Crypto）
# =====================================================================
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

# 图片缓存
img_cache = {}


class Spider(Spider):
    def __init__(self):
        # 巡查20261223: 壳未调init就调home/homeVideo时不崩(init零网络,壳再调init(extend)覆盖)
        try:
            self.init("")
        except Exception:
            pass
    def getName(self):
        return "51吃瓜"

    def init(self, extend=""):
        # 代理配置
        try:
            self.proxies = json.loads(extend) if isinstance(extend, str) else {}
        except:
            self.proxies = {}
        
        self.ua = "Mozilla/5.0 (Linux; Android 16; 2510DRK44C Build/BP2A.250605.031.A3) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/143.0.7499.192 Mobile Safari/537.36"
        self.headers = {
            'User-Agent': self.ua,
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9',
            'Connection': 'keep-alive',
            'Cache-Control': 'no-cache',
        }
        
        # 播放专用头（增强速度）
        self.play_headers = {
            'User-Agent': self.ua,
            'Referer': 'https://51cg1.com/',
            'Origin': 'https://51cg1.com',
            'Accept': '*/*',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Range': 'bytes=0-',
        }
        
        # AES密钥 (瓜系通用)
        self.aes_key = b'f5d965df75336270'
        self.aes_iv = b'97b60394abc2fbe1'
        
        # init 不联网(原发布页串行+逐域名探测+分类抓取实测 41.7s):
        # host 先用缓存/ext/保底,首次取页时并行竞速验证;分类用内置表
        self._diag = ""
        self._host_verified = False
        self.host = "https://51cg1.com/"
        try:
            h = (self.proxies or {}).get("host") if isinstance(self.proxies, dict) else None
            if h:
                self.host = h if h.endswith("/") else h + "/"
                self._host_verified = True
        except Exception:
            pass
        if not self._host_verified:
            try:
                cf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cg51_host_cache.json")
                if os.path.exists(cf):
                    with open(cf, "r", encoding="utf-8") as f:
                        ch = (json.load(f) or {}).get("host") or ""
                    if ch.startswith("http"):
                        self.host = ch if ch.endswith("/") else ch + "/"
            except Exception:
                pass
        self.headers.update({'Origin': self.host, 'Referer': self.host + '/'})
        self.play_headers.update({'Referer': self.host, 'Origin': self.host.rstrip('/')})
        self.classes = self._default_classes()
        
        print(f"[51吃瓜] 使用站点: {self.host}")

    # ==================== 域名解析 ====================
    
    def _resolve_domain(self):
        """自动挡：并行探测全部候选入口，第一个返回真实文章列表的胜出并落盘缓存。
        发布页（btjlthyo 已死；51cgo13/cgwz3 只剩 308 字节入口壳）只作域名来源，
        不直接当入口；实测活域名（51cg1/ah/basis + 51吃瓜2 规则验证过的两枚）优先。"""
        # 实测活域名（2026-11-25，首页 45 篇文章）
        live = [
            "https://51cg1.com/",
            "https://ah.yjsynimgr.com/",
            "https://basis.yjsynimgr.com/",
            "https://ojrchqcgfa.xwvpapgck.cc/",
            "https://ypdwiq.vxfwvzigk.cc/",
        ]
        publish_urls = [
            "https://51cgo13.com/",
            "https://cgwz3.com/",
            "https://www.btjlthyo.cc/",
        ]
        fallbacks = list(live)
        cands, seen = [], set()

        def _add(u):
            if u and u not in seen:
                seen.add(u)
                cands.append(u)
        # 1. 上次缓存的胜出域名
        try:
            cf = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "cg51_host_cache.json") if "__file__" in globals() else ""
            if cf and os.path.exists(cf):
                with open(cf, "r", encoding="utf-8") as f:
                    _add((json.load(f) or {}).get("host") or "")
        except Exception:
            pass
        # 2. ext 指定的 host
        try:
            h = (self.proxies or {}).get("host") if isinstance(self.proxies, dict) else None
            if h:
                _add(h if h.endswith("/") else h + "/")
        except Exception:
            pass
        # 3. 发布页里找域名（含 zz_line 动态域名）
        for pub in publish_urls:
            try:
                html = self._fetch(pub)
                if not html or len(html) < 500:
                    continue
                zz = self._extract_zz_line(html)
                if zz:
                    _add("https://" + zz + "/")
                domains = re.findall(r'<a[^>]+href="https?://([^"/]+)"[^>]*>.*?线路', html)
                if not domains:
                    domains = re.findall(r'<a[^>]+href="https?://([^"/]+)"', html)
                    domains = [d for d in domains if not any(x in d for x in ['github', 'twitter', 'telegram', 'gmail', 'cloudflare', 'googletag'])]
                if not domains:
                    m2 = re.search(r'id="list-wrap">(.*?)</div>', html, re.S)
                    if m2:
                        domains = re.findall(r'href="https?://([^"/]+)"', m2.group(1))
                for d in dict.fromkeys(domains):
                    _add("https://" + d + "/")
            except Exception:
                continue
        # 4. 实测活域名兜底
        for fb in fallbacks:
            _add(fb)

        def _try(u):
            try:
                return u if self._test_domain(u) else None
            except Exception:
                return None
        win = None
        try:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            ex = ThreadPoolExecutor(max_workers=8)
            try:
                futs = [ex.submit(_try, u) for u in cands]
                for fut in as_completed(futs):
                    r = fut.result()
                    if r:
                        win = r
                        break
            finally:
                # 找到胜出者就立刻收工，不等其余慢/死的域名（with 会等全部完成）
                try:
                    ex.shutdown(wait=False, cancel_futures=True)
                except TypeError:
                    ex.shutdown(wait=False)
        except Exception:
            for u in cands:
                if _try(u):
                    win = u
                    break
        if win:
            try:
                cf = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                  "cg51_host_cache.json") if "__file__" in globals() else ""
                if cf:
                    with open(cf, "w", encoding="utf-8") as f:
                        json.dump({"host": win, "ts": time.time()}, f)
            except Exception:
                pass
            print(f"[51吃瓜] 使用站点: {win}")
            return win
        print(f"[51吃瓜] 使用最终保底域名: {fallbacks[0]}")
        return fallbacks[0]

    def _extract_zz_line(self, html):
        """从页面中提取 zz_line 动态域名"""
        m = re.search(r'LocalConst\.zz_line\s*=\s*"([^"]+)"', html)
        if m:
            return m.group(1)
        # 备用：从混淆脚本中提取
        m = re.search(r'zz_line\s*=\s*"([^"]+)"', html)
        if m:
            return m.group(1)
        return None

    def _test_domain(self, url):
        """测试域名是否可用"""
        try:
            r = self._fetch(url)
            if r and len(r) > 1000:
                if "article" in r or "post" in r or "archive" in r or "category" in r:
                    return True
            return False
        except Exception:
            return False


    _LIVE_HOSTS = ["https://51cg1.com/", "https://ah.yjsynimgr.com/", "https://basis.yjsynimgr.com/",
                   "https://ojrchqcgfa.xwvpapgck.cc/", "https://ypdwiq.vxfwvzigk.cc/"]
    _PUBLISH = ["https://51cgo13.com/", "https://cgwz3.com/", "https://www.btjlthyo.cc/"]

    def _diag_card(self, what="列表失败"):
        return [{"vod_id": "diag", "vod_name": "51吃瓜 诊断", "vod_pic": "",
                 "vod_remarks": (what + " " + getattr(self, "_diag", ""))[:90]}]

    def _set_host(self, cand):
        self.host = cand
        self._host_verified = True
        self.headers.update({'Origin': cand, 'Referer': cand + '/'})
        self.play_headers.update({'Referer': cand, 'Origin': cand.rstrip('/')})
        try:
            cf = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cg51_host_cache.json")
            with open(cf, "w", encoding="utf-8") as f:
                json.dump({"host": cand, "ts": time.time()}, f)
        except Exception:
            pass

    def _fetch_page(self, path, deadline=None):
        """共享总时限 12s:已验证 host 直取;未验证/失败则候选域名并行竞速,
        真实文章页(itemprop=author 或 article 卡)才算活;全挂再并行读发布页找新域名竞速。"""
        deadline = deadline or (time.time() + 12)
        if str(path).startswith("http"):
            path = re.sub(r"^https?://[^/]+", "", str(path))
        path = str(path or "").lstrip("/")

        def ok(html):
            return bool(html) and ('itemprop="author"' in html or "<article" in html)

        def race(hosts):
            from concurrent.futures import ThreadPoolExecutor, as_completed
            hosts = list(dict.fromkeys([h for h in hosts if h]))
            if not hosts or time.time() > deadline - 0.5:
                return "", ""
            ex = ThreadPoolExecutor(max_workers=min(8, len(hosts)))
            try:
                futs = {ex.submit(self._fetch, h + path, deadline): h for h in hosts}
                for f in as_completed(futs, timeout=max(0.5, deadline - time.time())):
                    html = f.result()
                    if ok(html):
                        return html, futs[f]
            except Exception:
                pass
            finally:
                ex.shutdown(wait=False, cancel_futures=True)
            return "", ""

        if self._host_verified:
            html = self._fetch(self.host + path, deadline)
            if ok(html):
                return html, self.host
            self._host_verified = False
        html, win = race([self.host] + self._LIVE_HOSTS)
        if win:
            self._set_host(win)
            return html, win
        # 发布页只作域名来源:并行读,抠出的域名再竞速(时限内)
        if time.time() < deadline - 2:
            from concurrent.futures import ThreadPoolExecutor, as_completed
            found = []
            ex = ThreadPoolExecutor(max_workers=3)
            try:
                futs = [ex.submit(self._fetch, p, min(deadline, time.time() + 4)) for p in self._PUBLISH]
                for f in as_completed(futs, timeout=max(0.5, deadline - time.time())):
                    page = f.result() or ""
                    zz = self._extract_zz_line(page)
                    if zz:
                        found.append("https://" + zz + "/")
                    for d in re.findall(r'<a[^>]+href="https?://([^"/]+)"', page):
                        if not any(x in d for x in ['github', 'twitter', 'telegram', 'gmail', 'cloudflare', 'googletag']):
                            found.append("https://" + d + "/")
            except Exception:
                pass
            finally:
                ex.shutdown(wait=False, cancel_futures=True)
            html, win = race(found[:8])
            if win:
                self._set_host(win)
                return html, win
        self._diag = "全部域名不可用/超时 host=" + self.host
        return "", self.host

    # ==================== 请求与解析 ====================

    def _http(self, url, headers=None, timeout=10, retries=2, deadline=None):
        """urllib GET，返回 (bytes, final_url)；自动解 gzip；空响应/异常自动重试（站点会限流，单次失败很常见）。"""
        h = dict(self.headers)
        if headers:
            h.update(headers)
        h.setdefault('Accept-Encoding', 'gzip, deflate')
        last = (b'', url)
        deadline = deadline or (time.time() + timeout)
        for attempt in range(max(1, retries)):
            timeout = min(timeout, max(0.5, deadline - time.time()))
            if deadline - time.time() <= 0.3:
                break
            try:
                req = urllib.request.Request(url, headers=h, method='GET')
                with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
                    try:
                        raw = r.read()
                    except Exception as _re:
                        # IncompleteRead：服务器中途断流，取已读到的部分继续重试
                        raw = getattr(_re, 'partial', b'') or b''
                        if raw and len(raw) > 500:
                            last = (raw, r.geturl())
                        raise
                    if r.headers.get('Content-Encoding', '').lower() == 'gzip':
                        try:
                            raw = gzip.decompress(raw)
                        except Exception:
                            pass
                    else:
                        # 截断校验:Content-Length 对不上说明断流,重试而不是把半截图当成功
                        _cl = r.headers.get('Content-Length')
                        if _cl and str(_cl).isdigit() and len(raw) < int(_cl):
                            last = (raw, r.geturl())
                            raise IOError("truncated %d/%s" % (len(raw), _cl))
                    if raw and len(raw) > 500:
                        return raw, r.geturl()
                    last = (raw, r.geturl())
            except urllib.error.HTTPError as e:
                try:
                    raw = e.read()
                    if e.headers.get('Content-Encoding', '').lower() == 'gzip':
                        try:
                            raw = gzip.decompress(raw)
                        except Exception:
                            pass
                    if raw and len(raw) > 500:
                        return raw, url
                    last = (raw, url)
                except Exception:
                    pass
            except Exception:
                pass
            if attempt < max(1, retries) - 1 and deadline - time.time() > 1.5:
                time.sleep(min(0.5, max(0.0, deadline - time.time() - 1)))
        return last

    def _fetch(self, url, deadline=None):
        """双通道共用同一总时限(默认10s),不再 fetch15s + urllib重试3x15s 叠乘。"""
        deadline = deadline or (time.time() + 10)
        try:
            if hasattr(self, 'fetch'):
                try:
                    r = self.fetch(url, headers=self.headers,
                                   timeout=max(0.5, min(6.0, deadline - time.time())))
                    t = r.text if hasattr(r, 'text') else str(r)
                    if t and len(t) > 500:
                        return t
                except Exception:
                    pass
            if time.time() > deadline - 0.5:
                return ""
            raw, _ = self._http(url, deadline=deadline)
            return raw.decode('utf-8', 'ignore')
        except Exception:
            return ""

    def _fix_url(self, url):
        if not url:
            return ""
        url = url.replace('\\/', '/').replace('&amp;', '&')
        if url.startswith('//'):
            return 'https:' + url
        if url.startswith('/'):
            return self.host.rstrip('/') + url
        if url.startswith('http'):
            return url
        return url

    def _clean_html(self, text):
        if not text:
            return ""
        text = re.sub(r'<[^>]+>', ' ', text)
        return re.sub(r'\s+', ' ', text).strip()

    def _extract_one(self, html, pattern):
        m = re.search(pattern, html, re.I | re.S)
        return m.group(1) if m else ""

    # ==================== 图片处理 (从51视频移植) ====================

    def e64(self, text):
        return b64encode(str(text).encode()).decode()

    def d64(self, text):
        return b64decode(str(text).encode()).decode()

    def aesimg(self, data):
        """AES解密图片数据：有 Crypto 用 Crypto，没有用纯 Python 兜底。"""
        if len(data) < 16:
            return data
        keys = [
            (b'f5d965df75336270', b'97b60394abc2fbe1'),
            (b'75336270f5d965df', b'abc2fbe197b60394')
        ]
        for k, v in keys:
            if HAS_CRYPTO:
                try:
                    dec = unpad(AES.new(k, AES.MODE_CBC, v).decrypt(data), 16)
                    if dec.startswith(b'\xff\xd8') or dec.startswith(b'\x89PNG'):
                        return dec
                except Exception:
                    pass
                try:
                    dec = unpad(AES.new(k, AES.MODE_ECB).decrypt(data), 16)
                    if dec.startswith(b'\xff\xd8'):
                        return dec
                except Exception:
                    pass
            dec = _py_aes_cbc_decrypt(k, v, data)
            if dec and (dec.startswith(b'\xff\xd8') or dec.startswith(b'\x89PNG')):
                return dec
        return data

    def _proc_url(self, url):
        """处理图片URL，走代理和缓存"""
        if not url:
            return ''
        url = url.strip('\'" ')
        
        # data:image 处理
        if url.startswith('data:'):
            try:
                _, b64_str = url.split(',', 1)
                raw = b64decode(b64_str)
                if not (raw.startswith(b'\xff\xd8') or raw.startswith(b'\x89PNG') or raw.startswith(b'GIF8')):
                    if HAS_CRYPTO:
                        raw = self.aesimg(raw)
                key = hashlib.md5(raw).hexdigest()
                img_cache[key] = raw
                return f"{self.getProxyUrl()}&type=cache&key={key}&f=cover.jpg"
            except:
                return ""
        
        # 普通URL
        if not url.startswith('http'):
            url = self._fix_url(url)
        
        return f"{self.getProxyUrl()}&url={self.e64(url)}&type=img&f=cover.jpg"

    def _get_img(self, text, elem=None, html_content=None):
        """从HTML元素中提取图片URL"""
        # 0. 当前站点的封面属性 x-bg-loader-url（2026-11-25 实测：首页 23/45 篇有）
        src_txt = text or html_content or ''
        m0 = re.search(r'x-bg-loader-url="([^"]+)"', src_txt)
        if m0:
            return self._proc_url(m0.group(1))
        # 1. loadBannerDirect（旧站已无，仅留作兼容）
        if m := re.search(r"loadBannerDirect\('([^']+)'", text or ''):
            return self._proc_url(m.group(1))
        
        # 2. 从元素HTML提取
        if html_content is None and elem is not None:
            try:
                html_content = elem.outer_html() if hasattr(elem, 'outer_html') else str(elem)
            except:
                html_content = str(elem)
        if not html_content:
            return ''
        
        html_content = html_content.replace('&quot;', '"').replace('&apos;', "'").replace('&amp;', '&')
        
        # 3. data:image
        if 'data:image' in html_content:
            m = re.search(r'(data:image/[a-zA-Z0-9+/=;,]+)', html_content)
            if m:
                return self._proc_url(m.group(1))
        
        # 4. 图片URL
        m = re.search(r'(https?://[^"\'\s)]+\.(?:jpg|png|jpeg|webp|gif))', html_content, re.I)
        if m:
            return self._proc_url(m.group(1))
        
        # 5. background-image: url(...)
        if 'url(' in html_content:
            m = re.search(r'url\s*\(\s*[\'"]?([^"\'\)]+)[\'"]?\s*\)', html_content, re.I)
            if m:
                return self._proc_url(m.group(1))
        
        return ''

    # ==================== 分类获取 ====================

    def _fetch_categories(self):
        """获取分类列表"""
        classes = []
        try:
            html, _ = self._fetch_page('')
            if not html:
                return self._default_classes()
            
            # 从导航提取（桌面+移动双份导航会重复，按 type_id 去重）
            seen = set()
            pattern = r'<a[^>]+href="[^"]*/category/([^"/]+)/"[^>]*>([^<]+)</a>'
            for m in re.finditer(pattern, html):
                cid, name = m.group(1), m.group(2)
                if name and cid and len(name) < 20 and cid not in seen:
                    seen.add(cid)
                    classes.append({"type_id": cid, "type_name": name})
            if not classes:
                # 从菜单提取
                pattern = r'<li[^>]*id="menu-item-[^"]*"[^>]*>.*?<a[^>]+href="[^"]*/category/([^"/]+)/"[^>]*>([^<]+)</a>'
                for m in re.finditer(pattern, html, re.S):
                    cid, name = m.group(1), m.group(2)
                    if name and cid and cid not in seen:
                        seen.add(cid)
                        classes.append({"type_id": cid, "type_name": name})
            if not classes:
                return self._default_classes()
            return classes
        except Exception as e:
            print(f"[51吃瓜] 获取分类失败: {e}")
            return self._default_classes()

    def _default_classes(self):
        return [
            {"type_id": "mrds", "type_name": "每日大赛"},
            {"type_id": "aijc", "type_name": "AI剧场"},
            {"type_id": "ztds", "type_name": "主题大赛"},
            {"type_id": "rstt", "type_name": "热搜吃瓜"},
            {"type_id": "xazd", "type_name": "校园学生"},
            {"type_id": "blyp", "type_name": "必撸大赛"},
            {"type_id": "mhds", "type_name": "网红黑料"},
            {"type_id": "lqdp", "type_name": "猎奇重口"},
            {"type_id": "jdsj", "type_name": "AV看片"},
            {"type_id": "smdh", "type_name": "动漫之家"},
        ]

    # ==================== 列表解析 ====================

    def _parse_list(self, html, tid=''):
        """解析文章列表"""
        result = []
        blocks = re.findall(r'<article\b[\s\S]*?</article>', html, re.I)
        if not blocks:
            blocks = re.findall(r'<div[^>]+class=["\'][^"\']*(?:post|entry|item|brick)[^"\']*["\'][\s\S]*?</div>', html, re.I)
        
        is_folder = '/mrdg' in (tid or '')
        
        for block in blocks:
            try:
                if 'sponsored' in block or 'ad-item' in block:
                    continue
                
                # 链接
                link = self._extract_one(block, r'<a[^>]+href=["\']([^"\']+)["\']')
                link = self._fix_url(link)
                if not link:
                    continue
                
                # 标题
                title = self._extract_one(block, r'<h[1-6][^>]*>([\s\S]*?)</h[1-6]>')
                if not title:
                    title = self._extract_one(block, r'<a[^>]+title=["\']([^"\']+)["\']')
                if not title:
                    title = self._extract_one(block, r'<div[^>]*class=["\'][^"\']*(?:title|entry-title|post-title)[^"\']*["\'][^>]*>([\s\S]*?)</div>')
                title = self._clean_html(title)
                if not title or len(title) < 2:
                    continue
                
                # 图片 (使用51视频的图片提取)
                img = self._get_img(block, None, block)
                
                # 时间/备注
                remark = self._extract_one(block, r'<time[^>]*>([^<]+)</time>')
                if not remark:
                    remark = self._extract_one(block, r'<span[^>]*class=["\'][^"\']*date[^"\']*["\'][^>]*>([^<]+)</span>')
                remark = self._clean_html(remark)[:20]
                
                result.append({
                    "vod_id": f"{link}{'@folder' if is_folder else ''}",
                    "vod_name": title,
                    "vod_pic": img,
                    "vod_remarks": remark,
                    "vod_tag": "folder" if is_folder else ""
                })
            except Exception:
                continue
        
        return result

    # ==================== 播放解析 ====================

    def _extract_play_urls(self, html):
        """提取播放地址（先把 JSON 里的 \\/ 还原成 /，否则 https:\\/\\/ 匹配不到）"""
        play_urls = []
        if html:
            html = html.replace('\\/', '/')
        # 0. video JSON：当前站点视频地址就存在这里（2026-11-25 实测）
        m0 = re.search(r'"video"\s*:\s*\{\s*"url"\s*:\s*"([^"]+?\.(?:m3u8|mp4)[^"]*)"', html or '', re.I)
        if m0:
            play_urls.append(m0.group(1))
        # 1. player_data
        for var in ["player_data", "player_aaaa", "player"]:
            m = re.search(rf'var\s+{var}\s*=\s*(\{{[^;]+?\}})', html, re.S)
            if m:
                try:
                    data = json.loads(m.group(1))
                    url_raw = data.get("url", "")
                    if url_raw:
                        play_urls.append(url_raw.replace("\\/", "/"))
                except:
                    pass
        
        # 2. data-url
        if not play_urls:
            m = re.search(r'data-url=["\']([^"\']+)["\']', html)
            if m:
                play_urls.append(m.group(1))
        
        # 3. video/source
        if not play_urls:
            for tag in ['video', 'source']:
                m = re.search(rf'<{tag}[^>]+src=["\']([^"\']+)["\']', html, re.I)
                if m:
                    play_urls.append(m.group(1))
                    break
        
        # 4. m3u8直链
        if not play_urls:
            m = re.search(r'(https?://[^\s"\'<>]+\.(?:m3u8|mp4)[^\s"\'<>]*)', html, re.I)
            if m:
                play_urls.append(m.group(1))
        
        # 去重
        seen = set()
        unique = []
        for u in play_urls:
            if u and u not in seen:
                seen.add(u)
                unique.append(u)
        
        return unique

    # ==================== TVBox接口 ====================

    def homeContent(self, filter):
        html, _ = self._fetch_page('')
        if html:
            # 从已抓的首页顺带解析全分类(不额外联网),替代 init 抓分类
            seen, classes = set(), []
            for m in re.finditer(r'<a[^>]+href="[^"]*/category/([^"/]+)/"[^>]*>([^<]+)</a>', html):
                cid, name = m.group(1), m.group(2).strip()
                if name and cid and len(name) < 20 and cid not in seen:
                    seen.add(cid)
                    classes.append({"type_id": cid, "type_name": name})
            if len(classes) > len(self.classes):
                self.classes = classes
        videos = self._parse_list(html) if html else []
        return {"class": self.classes, "list": videos[:30] or self._diag_card("首页失败"), "filters": {}}

    def homeVideoContent(self):
        html, _ = self._fetch_page('')
        if not html:
            return {"list": []}
        return {"list": self._parse_list(html)[:30]}

    # ==================== 分类翻页 ====================
    def categoryContent(self, cid, pg, filter, extend):
        pg = int(pg) if str(pg).isdigit() else 1
        
        # folder处理
        if '@folder' in cid:
            return self._get_folder(cid.replace('@folder', ''))
        
        # 分页URL：第2页为 /category/{cid}/{pg}/
        if pg == 1:
            url = f"{self.host}category/{cid}/"
        else:
            url = f"{self.host}category/{cid}/{pg}/"
        
        html, _ = self._fetch_page(url.replace(self.host, ''))
        if not html:
            return {"list": self._diag_card() if pg == 1 else [], "page": pg, "pagecount": pg, "limit": 0, "total": 0}
        videos = self._parse_list(html, cid)
        if not videos and pg == 1:
            videos = self._diag_card("解析空")
        pagecount = self._extract_max_page(html)
        limit = len(videos) if videos else 24
        total = pagecount * limit
        
        return {
            "list": videos,
            "page": pg,
            "pagecount": pagecount or 1,
            "limit": limit,
            "total": total
        }

    def _get_folder(self, folder_id):
        """处理folder类型"""
        url = self._fix_url(folder_id)
        html = self._fetch(url)
        if not html:
            return {"list": [], "page": 1, "pagecount": 1, "limit": 0, "total": 0}
        
        videos = []
        # 解析folder内容
        for i, h2 in enumerate(re.findall(r'<h2[^>]*>([^<]+)</h2>', html, re.I)):
            # 匹配对应的p标签
            p_pattern = r'<p[^>]*>(.*?)</p>'
            ps = re.findall(p_pattern, html, re.S)
            if i * 2 + 1 < len(ps):
                p_txt = ps[i * 2]
                p_img = ps[i * 2 + 1] if i * 2 + 1 < len(ps) else ''
                
                link = self._extract_one(p_txt, r'<a[^>]+href=["\']([^"\']+)["\']')
                name = self._clean_html(self._extract_one(p_txt, r'<a[^>]*>([\s\S]*?)</a>'))
                pic = self._get_img('', None, p_img)
                
                if link and name:
                    videos.append({
                        "vod_id": self._fix_url(link),
                        "vod_name": name,
                        "vod_pic": pic,
                        "vod_remarks": h2.strip()
                    })
        
        return {"list": videos, "page": 1, "pagecount": 1, "limit": len(videos), "total": len(videos)}

    # ==================== 页码提取 ====================
    def _extract_max_page(self, html):
        # 优先匹配 /category/xxx/数字/ 格式
        pages = re.findall(r'/category/[^/]+/(\d+)/', html)
        if pages:
            return max(int(p) for p in pages)
        # 兼容旧逻辑
        pagination = re.search(r'<ul[^>]*class="pagination"[^>]*>(.*?)</ul>', html, re.DOTALL)
        if not pagination:
            pagination = re.search(r'<ul[^>]*class="page-navigator"[^>]*>(.*?)</ul>', html, re.DOTALL)
        if pagination:
            pages = re.findall(r'href="[^"]*?(?:page/|/)(\d+)(?:/|"|>)', pagination.group(1))
            if pages:
                return max(int(p) for p in pages)
        return 1

    def detailContent(self, ids):
        url = ids[0] if isinstance(ids, list) else ids
        if not url.startswith('http'):
            url = self._fix_url(url)
        
        # 处理folder
        if '@folder' in url:
            return self._get_folder(url.replace('@folder', ''))
        
        _rel = url.replace(self.host, '') if url.startswith(self.host) else url
        html, _ = self._fetch_page(_rel)
        if not html:
            return {"list": [{"vod_id": url, "vod_name": "51吃瓜 诊断", "vod_pic": "",
                              "vod_content": getattr(self, "_diag", ""), "vod_play_from": "诊断",
                              "vod_play_url": "提示$diag"}]}
        
        # 标题
        title = self._clean_html(self._extract_one(html, r'<h1[^>]*>([\s\S]*?)</h1>'))
        if not title:
            title = self._clean_html(self._extract_one(html, r'<title>([^<]+)</title>'))
            if title:
                title = title.split('|')[0].split('-')[0].strip()
        if not title:
            title = "51吃瓜"
        
        # 封面
        pic = self._get_img(html, None, html)
        
        # 简介
        desc = self._clean_html(self._extract_one(html, r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']'))
        if not desc:
            desc = self._clean_html(self._extract_one(html, r'<div[^>]*class=["\'][^"\']*(?:content|entry-content|post-content)[^"\']*["\'][^>]*>([\s\S]*?)</div>'))
        
        # 播放地址
        play_urls = self._extract_play_urls(html)
        
        # ✅ 统一线路名称为 "51吃瓜"
        if play_urls:
            play_from = "51吃瓜"
            play_url_str = "#".join([f"第{i+1}集${u}" for i, u in enumerate(play_urls)])
        else:
            # 无视频的图文帖（每日大赛等）：不给假播放按钮，改把图片放进简介，TVBox 直接看图
            play_from = "51吃瓜"
            play_url_str = ""
            imgs = re.findall(r'[xz]-image-loader-url="([^"]+)"', html)
            if not imgs:
                imgs = re.findall(r'z-image-loader-url="([^"]+)"', html)
            if imgs:
                desc = (desc + "\n" + "\n".join(imgs[:30])).strip()
        
        return {
            "list": [{
                "vod_id": url,
                "vod_name": title,
                "vod_pic": pic,
                "vod_content": desc,
                "vod_play_from": play_from,
                "vod_play_url": play_url_str
            }]
        }

    # ==================== 搜索翻页 ====================
    def searchContent(self, key, quick, pg="1"):
        pg = int(pg) if str(pg).isdigit() else 1
        key_encoded = quote(key)
        
        # 搜索分页：第2页为 /search/{key}/{pg}/
        if pg == 1:
            url = f"{self.host}search/{key_encoded}/"
        else:
            url = f"{self.host}search/{key_encoded}/{pg}/"
        
        html, _ = self._fetch_page(url.replace(self.host, ''))
        if not html:
            return {"list": self._diag_card("搜索失败") if pg == 1 else [], "page": pg, "pagecount": pg, "limit": 0, "total": 0}
        videos = self._parse_list(html)
        if not videos and pg == 1:
            videos = self._diag_card("搜索无结果")
        pagecount = self._extract_max_page(html)
        limit = len(videos) if videos else 24
        total = pagecount * limit
        return {"list": videos, "page": pg, "pagecount": pagecount or 1, "limit": limit, "total": total}

    # ==================== ✅ 播放优化 ====================
    def playerContent(self, flag, id, vipFlags):
        # 直接播放：m3u8 走 localProxy（_m3_proxy 会把 .ts 分片也改走代理，并带 Referer + 重试取，
        # 避免 TVBox 播放器直连分片 CDN 被限流/丢包导致有的能播有的不行）；mp4 直出
        if id.startswith("http") and (".m3u8" in id or ".mp4" in id or ".flv" in id):
            if ".m3u8" in id:
                try:
                    proxy_url = f"{self.getProxyUrl()}&url={self.e64(id)}&type=m3u8&f=play.m3u8"
                except Exception:
                    proxy_url = id
                return {
                    "parse": 0,
                    "url": proxy_url,
                    "header": dict(self.play_headers)
                }
            return {
                "parse": 0,
                "url": id,
                "header": dict(self.play_headers)
            }
        
        # 解析播放页
        html = self._fetch(id)
        if html:
            for pattern in [
                r'var\s+now\s*=\s*["\']([^"\']+)["\']',
                r'var\s+playurl\s*=\s*["\']([^"\']+)["\']',
                r'(https?://[^\s"\']+\.(?:m3u8|mp4)[^\s"\']*)',
                r'<video[^>]+src=["\']([^"\']+)["\']',
                r'<source[^>]+src=["\']([^"\']+)["\']',
            ]:
                m = re.search(pattern, html, re.I | re.S)
                if m:
                    u = self._fix_url(m.group(1).replace('\\/', '/'))
                    if ".m3u8" in u:
                        try:
                            u = f"{self.getProxyUrl()}&url={self.e64(u)}&type=m3u8&f=play.m3u8"
                        except Exception:
                            pass
                    return {
                        "parse": 0,
                        "url": u,
                        "header": dict(self.play_headers)
                    }
        
        # 嗅探兜底
        return {
            "parse": 1,
            "url": id,
            "header": dict(self.headers)
        }

    def isVideoFormat(self, url):
        return any(x in url for x in [".m3u8", ".mp4", ".flv", ".ts"])

    def manualVideoCheck(self):
        return False

    def localProxy(self, param):
        """本地代理 - 处理图片和m3u8"""
        try:
            type_ = param.get('type')
            url = param.get('url')
            
            # 缓存图片
            if type_ == 'cache':
                key = param.get('key')
                if content := img_cache.get(key):
                    # 检测MIME
                    if content.startswith(b'\xff\xd8'):
                        mime = 'image/jpeg'
                    elif content.startswith(b'\x89PNG'):
                        mime = 'image/png'
                    elif content.startswith(b'GIF8'):
                        mime = 'image/gif'
                    else:
                        mime = 'image/jpeg'
                    return [200, mime, content]
                return [404, 'text/plain', b'Expired']
            
            # 图片代理 (AES解密;urllib 截断时换宿主 fetch 通道再试)
            elif type_ == 'img':
                real_url = self.d64(url) if not url.startswith('http') else url
                def _try_dec(data):
                    if data and len(data) >= 16:
                        try:
                            dec = self.aesimg(data)
                            if dec.startswith((b'\xff\xd8', b'\x89PNG', b'GIF8')):
                                return dec
                        except Exception:
                            pass
                    return data if data and data.startswith((b'\xff\xd8', b'\x89PNG', b'GIF8')) else None
                out = None
                try:
                    _r = self.fetch(real_url, headers=self.headers, timeout=8)
                    out = _try_dec(getattr(_r, 'content', b'') or b'')
                except Exception:
                    out = None
                if out is None:
                    content, _ = self._http(real_url, timeout=8, retries=2)
                    out = _try_dec(content)
                if out is None:
                    return [502, 'text/plain', b'img fetch/decrypt failed']
                mime = 'image/png' if out.startswith(b'\x89PNG') else ('image/gif' if out.startswith(b'GIF8') else 'image/jpeg')
                return [200, mime, out]

            # m3u8代理
            elif type_ == 'm3u8':
                return self._m3_proxy(url)
            
            # ts代理
            else:
                return self._ts_proxy(url)
                
        except Exception as e:
            print(f"[51吃瓜] localProxy error: {e}")
            return [404, 'text/plain', b'']

    # ==================== ✅ 播放代理优化 ====================
    def _m3_proxy(self, url):
        """m3u8代理 - 增强请求头提升速度（urllib）"""
        try:
            real_url = self.d64(url)
            data_b, final = self._http(real_url, headers=self.play_headers, timeout=8, retries=2)
            data = data_b.decode('utf-8', 'ignore')
            base = (final or real_url).rsplit('/', 1)[0]
            lines = []
            for line in data.split('\n'):
                if '#EXT' not in line and line.strip():
                    if not line.startswith('http'):
                        line = f"{base}/{line}"
                    lines.append(f"{self.getProxyUrl()}&url={self.e64(line)}&type=ts&f=seg.ts")
                else:
                    lines.append(line)
            return [200, "application/vnd.apple.mpegurl", '\n'.join(lines).encode('utf-8')]
        except Exception as e:
            return [404, 'text/plain', str(e).encode()]

    def _ts_proxy(self, url):
        """ts分片代理 - 增强请求头提升速度（urllib）"""
        try:
            real_url = self.d64(url)
            data_b, _ = self._http(real_url, headers=self.play_headers, timeout=8, retries=1)
            return [200, 'video/mp2t', data_b]
        except Exception as e:
            return [404, 'text/plain', str(e).encode()]

    def destroy(self):
        global img_cache
        img_cache.clear()


# ==================== 测试 ====================
if __name__ == "__main__":
    sp = Spider()
    sp.init()
    
    print("=" * 60)
    print("51吃瓜 TVBox py源 测试")
    print("=" * 60)
    
    print(f"\n[域名] {sp.host}")
    print(f"[分类] {len(sp.classes)} 个")
    
    home = sp.homeContent(False)
    print(f"\n[首页] 推荐: {len(home.get('list', []))} 条")
    if home.get('list'):
        v = home['list'][0]
        print(f"  首条: {v['vod_name'][:30]}")
        print(f"  图片: {v['vod_pic'][:60]}...")
    
    # 测试翻页
    print("\n[翻页测试]")
    r = sp.categoryContent('wpcz', 2, False, {})
    print(f"  第2页: {len(r.get('list', []))} 条, 总页数: {r.get('pagecount', 1)}")
    
    print("\n" + "=" * 60)