# -*- coding: utf-8 -*-
"""
糖心Vlog · TVBox 蜘蛛（直连版，参照糖心Vlog臻魔改内容层，作者聪明如猪）
====================================================================
形态：直连 App 接口 tx*.com 轮换域名池（魔改 HOSTS），不走 tangxinvlog.pro/.app
网页站。登录 /login/device 游客号，token=D_xxx_uid，登录后 /system/info。
列表/搜索 /search/movie 直连；详情 /movie/detail 直连+txscript 中转并行竞速：
免费视频直连即完整版；VIP/金币直连只有 15 秒试看，中转（pages.dev）给完整版，
移动网中转打不开时如实标「试看15秒」，不冒充完整。封面 .bnc AES-ECB 本地解密。
实测 2026-12-23：登录/列表24条/搜索/免费详情 m3u8 总长与标称一致；
付费直连 15.1s、中转 809.7s（标称13:30）。
故障定位：列表空=域名池全被拦或登录限流（诊断卡写原因）；只有试看=中转不通。
约束：init 零网络；全程 13 秒封顶；分类排除萝莉等未成年相关。
"""
import gzip, hashlib, hmac, json, os, re, ssl, threading, time, uuid
import urllib.parse, urllib.request

try:
    from base.spider import Spider as _BaseSpider
except Exception:
    try:
        from base.spider import BaseSpider as _BaseSpider
    except Exception:
        class _BaseSpider(object):
            def init(self, extend=""): pass

try:
    _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None

_CT_LIB = None
_CT_TRIED = False


try:
    from Crypto.Cipher import AES as _PC_AES
except Exception:
    _PC_AES = None
_CT_LIB = None
def _ct_lib():
    """ctypes 加载 libcrypto（Android/Termux/Linux 名称不同，逐个尝试）"""
    global _CT_LIB, _CT_TRIED
    if _CT_TRIED:
        return _CT_LIB
    _CT_TRIED = True
    try:
        import ctypes
        import ctypes.util
        names = []
        try:
            n = ctypes.util.find_library("crypto")
            if n:
                names.append(n)
        except Exception:
            pass
        names += ["libcrypto.so", "libcrypto.so.3", "libcrypto.so.1.1",
                  "libcrypto.so.1.0.0", "libcrypto.dylib", "libcrypto.1.1.dylib"]
        for n in names:
            try:
                lib = ctypes.CDLL(n)
                lib.EVP_CIPHER_CTX_new.restype = ctypes.c_void_p
                lib.EVP_CIPHER_CTX_free.argtypes = [ctypes.c_void_p]
                lib.EVP_aes_128_cbc.restype = ctypes.c_void_p
                _CT_LIB = lib
                return lib
            except Exception:
                continue
    except Exception:
        pass
    return None


# ---------- 纯 Python AES（密钥展开 + 分组加解密，AES-128） ----------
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
    # GF(2^8) 对数表（生成元 3）
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x = _gmul(x, 3)
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    # S-box = 仿射变换(乘法逆元)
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


def _expand_key(key):
    nk = len(key) // 4; nr = nk + 6
    w = [list(key[i * 4:i * 4 + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [sum((w[r * 4 + c] for c in range(4)), []) for r in range(nr + 1)]


def _enc_block(b, rk):
    s = [b[i] ^ rk[0][i] for i in range(16)]
    for rnd in range(1, len(rk) - 1):
        s = [_SBOX[x] for x in s]
        s = [s[(i + (i % 4) * 4 - (i % 4)) % 16] if False else s[0:16][i] for i in range(16)]
        # ShiftRows
        t = s[:]
        for r in range(1, 4):
            row = [s[r + 4 * c] for c in range(4)]
            row = row[r:] + row[:r]
            for c in range(4):
                t[r + 4 * c] = row[c]
        s = t
        # MixColumns
        t = s[:]
        for c in range(4):
            col = [s[4 * c + r] for r in range(4)]
            t[4 * c + 0] = _gmul(col[0], 2) ^ _gmul(col[1], 3) ^ col[2] ^ col[3]
            t[4 * c + 1] = col[0] ^ _gmul(col[1], 2) ^ _gmul(col[2], 3) ^ col[3]
            t[4 * c + 2] = col[0] ^ col[1] ^ _gmul(col[2], 2) ^ _gmul(col[3], 3)
            t[4 * c + 3] = _gmul(col[0], 3) ^ col[1] ^ col[2] ^ _gmul(col[3], 2)
        s = t
        s = [s[i] ^ rk[rnd][i] for i in range(16)]
    s = [_SBOX[x] for x in s]
    t = s[:]
    for r in range(1, 4):
        row = [s[r + 4 * c] for c in range(4)]
        row = row[r:] + row[:r]
        for c in range(4):
            t[r + 4 * c] = row[c]
    return bytes(t[i] ^ rk[-1][i] for i in range(16))


def _dec_block(b, rk):
    s = [b[i] ^ rk[-1][i] for i in range(16)]
    for rnd in range(len(rk) - 2, 0, -1):
        # InvShiftRows
        t = s[:]
        for r in range(1, 4):
            row = [s[r + 4 * c] for c in range(4)]
            row = row[-r:] + row[:-r]
            for c in range(4):
                t[r + 4 * c] = row[c]
        s = [_INV_SBOX[x] for x in t]
        s = [s[i] ^ rk[rnd][i] for i in range(16)]
        # InvMixColumns
        t = s[:]
        for c in range(4):
            col = [s[4 * c + r] for r in range(4)]
            t[4 * c + 0] = _gmul(col[0], 14) ^ _gmul(col[1], 11) ^ _gmul(col[2], 13) ^ _gmul(col[3], 9)
            t[4 * c + 1] = _gmul(col[0], 9) ^ _gmul(col[1], 14) ^ _gmul(col[2], 11) ^ _gmul(col[3], 13)
            t[4 * c + 2] = _gmul(col[0], 13) ^ _gmul(col[1], 9) ^ _gmul(col[2], 14) ^ _gmul(col[3], 11)
            t[4 * c + 3] = _gmul(col[0], 11) ^ _gmul(col[1], 13) ^ _gmul(col[2], 9) ^ _gmul(col[3], 14)
        s = t
    t = s[:]
    for r in range(1, 4):
        row = [s[r + 4 * c] for c in range(4)]
        row = row[-r:] + row[:-r]
        for c in range(4):
            t[r + 4 * c] = row[c]
    s = [_INV_SBOX[x] for x in t]
    return bytes(s[i] ^ rk[0][i] for i in range(16))


def _py_cbc(key, iv, data, encrypt):
    rk = _expand_key(key)
    out = bytearray()
    prev = bytes(iv)
    fn = _enc_block if encrypt else _dec_block
    for i in range(0, len(data), 16):
        blk = bytes(data[i:i + 16])
        if encrypt:
            blk = bytes(a ^ b for a, b in zip(blk, prev))
            prev = fn(blk, rk)
            out += prev
        else:
            dec = fn(blk, rk)
            out += bytes(a ^ b for a, b in zip(dec, prev))
            prev = blk
    return bytes(out)


def _ct_cbc(key, iv, data, encrypt):
    import ctypes
    lib = _ct_lib()
    if lib is None:
        raise RuntimeError("no libcrypto")
    ctx = lib.EVP_CIPHER_CTX_new()
    if not ctx:
        raise RuntimeError("ctx alloc fail")
    try:
        lib.EVP_CIPHER_CTX_set_padding.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.EVP_DecryptInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.EVP_EncryptInit_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                           ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p]
        lib.EVP_DecryptUpdate.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
        lib.EVP_EncryptUpdate.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_int), ctypes.c_char_p, ctypes.c_int]
        lib.EVP_DecryptFinal_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                            ctypes.POINTER(ctypes.c_int)]
        lib.EVP_EncryptFinal_ex.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                            ctypes.POINTER(ctypes.c_int)]
        lib.EVP_CIPHER_CTX_set_padding(ctx, 0)
        cipher = (lib.EVP_aes_256_cbc if len(key) == 32 else lib.EVP_aes_128_cbc)()
        if encrypt:
            init_fn, upd_fn, fin_fn = (lib.EVP_EncryptInit_ex, lib.EVP_EncryptUpdate,
                                       lib.EVP_EncryptFinal_ex)
        else:
            init_fn, upd_fn, fin_fn = (lib.EVP_DecryptInit_ex, lib.EVP_DecryptUpdate,
                                       lib.EVP_DecryptFinal_ex)
        if not init_fn(ctx, cipher, None, bytes(key), bytes(iv)):
            raise RuntimeError("init fail")
        outlen = ctypes.c_int(0)
        buf = ctypes.create_string_buffer(len(data) + 32)
        if not upd_fn(ctx, buf, ctypes.byref(outlen), bytes(data), len(data)):
            raise RuntimeError("update fail")
        out = buf.raw[:outlen.value]
        fin = ctypes.c_int(0)
        if not fin_fn(ctx, buf, ctypes.byref(fin)):
            raise RuntimeError("final fail")
        return out + buf.raw[:fin.value]
    finally:
        lib.EVP_CIPHER_CTX_free(ctx)


def _pkcs7_pad(data):
    n = 16 - (len(data) % 16)
    return data + bytes([n]) * n


def _pkcs7_unpad(data):
    if not data or len(data) % 16:
        raise ValueError("bad length")
    n = data[-1]
    if n < 1 or n > 16 or data[-n:] != bytes([n]) * n:
        raise ValueError("bad padding")
    return data[:-n]


def aes_cbc_encrypt(key, iv, plain):
    """三级回退加密（PKCS7）"""
    data = _pkcs7_pad(plain)
    if _PC_AES is not None:
        try:
            return _PC_AES.new(bytes(key), _PC_AES.MODE_CBC, bytes(iv)).encrypt(data)
        except Exception:
            pass
    try:
        raise RuntimeError('ctypes disabled')
    except Exception:
        pass
    return _py_cbc(key, iv, data, True)


def aes_cbc_decrypt(key, iv, cipher):
    """三级回退解密（自动去 PKCS7；非对齐数据原样返回）"""
    if not cipher or len(cipher) % 16:
        return cipher
    if _PC_AES is not None:
        try:
            return _pkcs7_unpad(_PC_AES.new(bytes(key), _PC_AES.MODE_CBC,
                                            bytes(iv)).decrypt(cipher))
        except Exception:
            pass
    try:
        raise RuntimeError('ctypes disabled')
        return _pkcs7_unpad(_ct_cbc(key, iv, cipher, False))
    except Exception:
        pass
    return _pkcs7_unpad(_py_cbc(key, iv, cipher, False))




UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
HOSTS = ["https://txxkl7s60j.com","https://tx6cyknm46.com","https://txui3fvxr2.com",
         "https://tx3it6zzx8.com","https://txwnxvha73.com","https://txfdnb0xib.com",
         "https://txqv37xp3c.com","https://txgwp6d7vl.com","https://txsvlcr8yl.com",
         "https://txl83dbwq1.com"]
SIGNKEY = "2DCiXDoNmuQrJjxktdLPy5cXcVhoC5pw"
HMACKEY = b"e0202eee7ef7807f"
IMGKEY = b"525202f9149e061d"
CATS = [
    ("home_1", "精选", {"home_id": 1}), ("home_2", "最新", {"home_id": 2}),
    ("free", "免费", {"pay_type": "free", "order": "new"}),
    ("home_5", "原创", {"home_id": 5}), ("home_4", "网黄", {"home_id": 4}),
    ("cat118", "福利姬", {"cat_id": "118"}), ("fav", "典藏", {"order": "favorite"}),
    ("home_9", "AV", {"home_id": 9}), ("guochan", "国产", {"tag": "国产自拍", "order": "hot"}),
    ("home_7", "自制", {"home_id": 7}), ("home_6", "热门", {"home_id": 6}),
    ("dongman", "动漫", {"tag": "动漫"}), ("home_12", "实时热点", {"home_id": 12}),
    ("home_13", "人妻", {"home_id": 13}), ("short", "短剧", {"position": "short", "cat_id": "165"}),
]
_STATE = {"host": "", "token": "", "did": "", "sid": "", "fp": "", "login_fail_until": 0}
_LOCK = threading.Lock()

def _ecb_decrypt(key, data):
    if _PC_AES is not None:
        try: return _pkcs7_unpad(_PC_AES.new(bytes(key), _PC_AES.MODE_ECB).decrypt(data))
        except Exception: pass
    rk = _expand_key(bytes(key))
    out = b"".join(_dec_block(data[i:i+16], rk) for i in range(0, len(data), 16))
    try: return _pkcs7_unpad(out)
    except Exception: return out

class Spider(_BaseSpider):
    name = "糖心Vlog"

    def init(self, extend=""):
        cfg = {}
        if isinstance(extend, dict): cfg = extend
        elif isinstance(extend, str) and extend.strip().startswith("{"):
            try: cfg = json.loads(extend)
            except Exception: cfg = {}
        h = str(cfg.get("host") or "").strip().rstrip("/")
        if h.startswith("http") and h not in HOSTS: HOSTS.insert(0, h)
        self._proxy = str(cfg.get("proxy") or "")
        return None

    def getName(self): return self.name
    def isVideoFormat(self, url): return bool(re.search(r"\.(m3u8|mp4)([?#]|$)", str(url or ""), re.I))
    def manualVideoCheck(self): return False

    # ---------- 接口层 ----------
    def _post(self, host, path, data, token, did, deadline, via_txscript=False):
        rid = str(uuid.uuid4()); ts = int(time.time())
        url = host + "/txapi" + path
        req = ("https://txscript.pages.dev/tx/" + host.split("//")[1] + "/txapi" + path) if via_txscript else url
        key = hmac.new(HMACKEY, bytes.fromhex(rid.replace("-", "")), hashlib.sha256).digest()
        iv = os.urandom(16)
        plain = json.dumps({"token": token or "", "deviceId": did or "", "data": data},
                           ensure_ascii=False, separators=(",", ":")).encode()
        body = iv + aes_cbc_encrypt(key, iv, gzip.compress(plain))
        sign = hashlib.md5(("%s|%s|%s|%s|%s" % (SIGNKEY, _STATE["sid"], rid, ts, url.split("//")[1])).encode()).hexdigest() + "-%s" % ts
        headers = {"Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA,
                   "Origin": host, "Referer": host + "/", "time": str(ts), "version": "4.77.0",
                   "deviceType": "web", "requestId": rid, "sessionId": _STATE["sid"], "sign": sign,
                   "deviceFingerprint": _STATE["fp"], "fpVersion": "3.0.0", "sdkVersion": "1.4.8",
                   "deviceBrand": "", "deviceModel": "", "systemName": "", "systemVersion": ""}
        remain = deadline - time.time()
        if remain < 1: return None
        reqobj = urllib.request.Request(req, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(reqobj, timeout=max(1, min(8, remain)), context=_SSL) as r:
            raw = r.read()
        if len(raw) < 17: return None
        pt = aes_cbc_decrypt(key, raw[:16], raw[16:])
        return json.loads(gzip.decompress(pt).decode("utf-8", "ignore"))

    def _hosts_order(self):
        hs = list(HOSTS)
        if _STATE["host"] in hs:
            hs.remove(_STATE["host"]); hs.insert(0, _STATE["host"])
        return hs

    def _api(self, path, data, deadline, via_txscript=False):
        """多域名并行竞速（前4个），胜者记为当前主站。"""
        auth = self._auth(deadline)
        if not auth: return None
        token, did = auth
        box = {}
        def worker(host):
            try:
                obj = self._post(host, path, data, token, did, deadline, via_txscript)
                if obj and obj.get("status") == "y":
                    with _LOCK:
                        if "obj" not in box:
                            box["obj"] = obj; box["host"] = host; _STATE["host"] = host
                elif obj and obj.get("errorCode") == 2002:
                    box.setdefault("auth_err", True)
            except Exception as e:
                box.setdefault("err", type(e).__name__)
        threads = []
        for host in self._hosts_order()[:4]:
            t = threading.Thread(target=worker, args=(host,), daemon=True)
            try: t.start()
            except Exception: worker(host); continue
            if t.ident is not None: threads.append(t)
            else: worker(host)
        for t in threads:
            t.join(max(0.1, deadline - time.time()))
            if "obj" in box: break
        if "obj" not in box and box.get("auth_err"):
            with _LOCK: _STATE["token"] = ""
            auth = self._auth(deadline, force=True)
            if auth and time.time() < deadline - 1:
                return self._api(path, data, deadline, via_txscript)
        self._last_err = box.get("err", "")
        return box.get("obj")

    def _auth(self, deadline, force=False):
        with _LOCK:
            if _STATE["token"] and not force:
                return _STATE["token"], _STATE["did"]
            if time.time() < _STATE["login_fail_until"] and not force:
                return None
            _STATE["sid"] = uuid.uuid4().hex
            _STATE["did"] = str(uuid.uuid4())
            _STATE["fp"] = hashlib.sha256(_STATE["did"].encode()).hexdigest()
            did = _STATE["did"]
        login_data = {"line_code": "oversea_1", "channel_code": "", "share_code": "",
                      "clipboard_text": "", "device_info": {"browserName": "BrowserName.chrome",
                      "language": "zh-CN", "userAgent": UA, "platform": "iPhone"}}
        box = {}
        for host in self._hosts_order()[:4]:
            if time.time() > deadline - 1: break
            try:
                obj = self._post(host, "/login/device", login_data, "", did, deadline)
                if obj and obj.get("status") == "y" and (obj.get("data") or {}).get("token"):
                    box["obj"] = obj; _STATE["host"] = host; break
            except Exception as e:
                box.setdefault("err", type(e).__name__)
        obj = box.get("obj")
        if not obj:
            with _LOCK: _STATE["login_fail_until"] = time.time() + 60
            self._last_err = box.get("err", "login")
            return None
        d = obj["data"]; tok = str(d["token"]); uid = str(d.get("user_id") or "")
        token = tok + "_" + uid if uid else tok
        with _LOCK: _STATE["token"] = token
        try:
            self._post(_STATE["host"] or HOSTS[0], "/system/info",
                       {"line_code": "oversea_1", "channel_code": "", "share_code": ""},
                       token, did, min(deadline, time.time() + 4))
        except Exception: pass
        return token, did

    # ---------- 列表 ----------
    def _pic(self, url):
        url = str(url or "")
        if not url.startswith("http"): return ""
        proxy = getattr(self, "_proxy", "") or self._get_proxy()
        if not proxy: return url
        sep = "&" if "?" in proxy else "?"
        return "%s%sdo=py&type=tximg&url=%s&f=cover.jpg" % (proxy, sep, urllib.parse.quote(url, safe=""))

    def _get_proxy(self):
        try:
            return self.getProxyUrl() or ""
        except Exception:
            return ""

    def _items(self, obj):
        if not obj or obj.get("status") != "y": return []
        d = obj.get("data")
        arr = d if isinstance(d, list) else []
        if isinstance(d, dict):
            arr = d.get("data") or d.get("list") or d.get("items") or []
        out, seen = [], set()
        for it in arr or []:
            if not isinstance(it, dict): continue
            vid = str(it.get("id") or it.get("source_id") or "")
            title = re.sub(r"<[^>]+>", "", str(it.get("name") or it.get("title") or "")).strip()
            if not vid or not title or vid in seen: continue
            if "萝莉" in title: continue
            seen.add(vid)
            nick = ""
            u = it.get("user_id")
            if isinstance(u, list) and u and isinstance(u[0], dict): nick = u[0].get("nickname") or ""
            pay = str(it.get("pay_type") or "")
            remarks = " · ".join(x for x in [str(it.get("duration") or ""), nick,
                "VIP" if pay == "vip" else ("%s金币" % it.get("money") if pay == "money" else "免费" if pay == "free" else "")] if x)
            out.append({"vod_id": vid, "vod_name": title, "vod_pic": self._pic(it.get("img")),
                        "vod_remarks": remarks})
        return out

    def _diag(self, why=""):
        return {"vod_id": "diag@tx", "vod_name": "⚠️ 糖心直连暂无内容（点开看原因）", "vod_pic": "",
                "vod_remarks": "诊断",
                "vod_content": "直连接口域名池没返回数据（%s）。常见：移动网络拦 tx 域名、登录限流（等5分钟）。"
                               "关VPN出不来时挂VPN试；一直不行说明域名已轮换，需更新源。" % (why or getattr(self, "_last_err", ""))}

    def homeContent(self, filter=False):
        return {"class": [{"type_id": c[0], "type_name": c[1]} for c in CATS], "filters": {}}

    def homeVideoContent(self):
        return {"list": self._list(CATS[0][2], 1) or [self._diag()]}

    def _list(self, params, pg):
        deadline = time.time() + 13
        p = dict(params); p.update({"page": pg, "page_size": 24, "ad_code": "app_video_list"})
        p.setdefault("order", "new")
        return self._items(self._api("/search/movie", p, deadline))

    def categoryContent(self, tid, pg, filter=False, extend=None):
        page = max(1, int(pg or 1))
        params = next((c[2] for c in CATS if c[0] == tid), CATS[0][2])
        items = self._list(params, page)
        if not items and page == 1:
            return {"list": [self._diag()], "page": 1, "pagecount": 1, "limit": 24, "total": 1}
        return {"list": items, "page": page, "pagecount": page + 1 if items else page,
                "limit": len(items) or 24, "total": 0}

    def searchContent(self, key, quick=False, pg="1"):
        page = max(1, int(pg or 1))
        deadline = time.time() + 13
        obj = self._api("/search/movie", {"keywords": str(key or ""), "order": "new",
                        "page": page, "page_size": 24, "ad_code": "app_video_list"}, deadline)
        items = self._items(obj)
        if not items and page == 1:
            return {"list": [self._diag()], "page": 1, "pagecount": 1, "limit": 24, "total": 1}
        return {"list": items, "page": page, "pagecount": page + 1 if items else page,
                "limit": len(items) or 24, "total": 0}

    # ---------- 详情/播放 ----------
    def detailContent(self, ids):
        vid = str(ids[0] if isinstance(ids, (list, tuple)) and ids else ids or "").strip()
        if vid.startswith("diag@"):
            v = self._diag(); v.update({"vod_play_from": "诊断", "vod_play_url": "提示$" + HOSTS[0] + "/"})
            return {"list": [v]}
        deadline = time.time() + 13
        box = {}
        def run(via):
            obj = self._api("/movie/detail", {"id": vid}, deadline, via_txscript=via)
            if obj and obj.get("data"): box["tx" if via else "direct"] = obj
        threads = []
        for via in (False, True):
            t = threading.Thread(target=run, args=(via,), daemon=True)
            try: t.start()
            except Exception: run(via); continue
            if t.ident is not None: threads.append(t)
            else: run(via)
        for t in threads: t.join(max(0.1, deadline - time.time()))
        obj = box.get("tx") or box.get("direct")
        if not obj:
            v = self._diag(); v.update({"vod_id": vid, "vod_play_from": "诊断",
                                        "vod_play_url": "提示$" + HOSTS[0] + "/"})
            return {"list": [v]}
        it = obj["data"]; host = _STATE["host"] or HOSTS[0]
        pay = str(it.get("pay_type") or "")
        full = bool(box.get("tx")) or pay == "free"
        lines, eps = [], []
        for i, pl in enumerate(it.get("play_links") or []):
            u = str((pl or {}).get("m3u8_url") or "")
            if not u: continue
            if u.startswith("/"): u = host + u
            label = "完整版" if full else "试看15秒"
            eps.append("%s$%s" % (label if i == 0 else "%s%d" % (label, i + 1),
                                  urllib.parse.quote(u, safe="")))
        if not eps:
            eps = ["暂无播放地址$" + host + "/"]
        nick = ""
        u = it.get("user_id")
        if isinstance(u, list) and u and isinstance(u[0], dict): nick = u[0].get("nickname") or ""
        tags = " / ".join(str(t.get("name") or "") for t in (it.get("tags") or []) if isinstance(t, dict))
        v = {"vod_id": vid, "vod_name": re.sub(r"<[^>]+>", "", str(it.get("name") or "")),
             "vod_pic": self._pic(it.get("img")), "vod_remarks": str(it.get("duration") or ""),
             "vod_content": str(it.get("description") or "") or
                 ("VIP/金币视频直连只有15秒试看，完整版走中转，移动网中转不通时挂VPN。" if not full else ""),
             "vod_actor": nick, "vod_class": tags,
             "vod_play_from": "糖心专线", "vod_play_url": "#".join(eps)}
        return {"list": [v]}

    def playerContent(self, flag, id, vipFlags=None):
        url = urllib.parse.unquote(str(id or ""))
        host = _STATE["host"] or HOSTS[0]
        return {"parse": 0, "url": url,
                "header": {"User-Agent": UA, "Referer": host + "/", "Origin": host}}

    # ---------- 封面解密 ----------
    def localProxy(self, params):
        try:
            url = urllib.parse.unquote(str((params or {}).get("url") or ""))
            if not url.startswith("http"): return [404, "text/plain", b""]
            raw = b""
            for _ in range(3):
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": UA})
                    with urllib.request.urlopen(req, timeout=8, context=_SSL) as r:
                        try: raw = r.read()
                        except Exception as e: raw = getattr(e, "partial", b"") or b""
                    if len(raw) > 1024: break
                except Exception:
                    raw = b"" 
            if raw[:3] == b"\xff\xd8\xff" or raw[:4] == b"\x89PNG" or raw[:4] == b"GIF8":
                return [200, "image/jpeg", raw]
            if len(raw) >= 16:
                pt = _ecb_decrypt(IMGKEY, raw[:len(raw) // 16 * 16])
                if pt[:3] == b"\xff\xd8\xff" or pt[:4] == b"\x89PNG":
                    return [200, "image/jpeg", pt]
            return [200, "image/jpeg", raw]
        except Exception:
            return [404, "text/plain", b""]

    def proxy(self, params):
        return self.localProxy(params)
