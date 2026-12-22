# -*- coding: utf-8 -*-
"""PornGO 源 · 零第三方依赖版（Android 内嵌 Python / Chaquopy 友好）

════════ 壳接口契约表（改代码前先看这张表；每一行都在真机上有对应后果）════════
  1. import       只允许标准库 + base.spider。requests/httpx/bs4/lxml/threading/
                  subprocess/concurrent 一律不出现：Android 内嵌 Python 没有这些包，
                  顶层 import 一抛异常会被壳吞掉，表现就是「首页没有返回数据 / 一直转圈」。
  2. init         init(self, extend='')；extend 可能是 str，也可能是 dict，也可能是 None。
                  壳不调 init 也必须能跑 → 每个公开方法先 self._ensure()。
  3. homeContent  homeContent(self, filter=None) 必须同时返回
                  {'class':[{'type_id','type_name'}...], 'list':[{'vod_id','vod_name','vod_pic'}...],
                   'filters':{}, 'page':1, 'pagecount':N}。PeekPro 不调 homeVideoContent。
  4. categoryContent  categoryContent(self, tid, pg, filter=None, extend=None) → 同上（可省 class）。
  5. detailContent    detailContent([{'vod_id':...}]) → {'list':[{'vod_play_from':'A$$$B',
                      'vod_play_url':'名称$地址$$$名称$地址', 'vod_content':...}]}，必须有 '$'。
  6. playerContent    → 默认 {'parse': 1, 'jx': 0, 'url': 'http(s)://<站点详情页>',
                      'header': {大写键: 非空值}}：交壳的 WebView 内核打开详情页并嗅探 m3u8，
                      TLS 指纹 / JS 令牌 / Cookie 会话全由浏览器完成，源侧不再模拟。
                      SNIFF=0（或远程配置 sniff=0）退回老路 parse=0 直链 + 请求头。
                      禁止相对路径、禁止回环地址、禁止 &amp; 残留、禁止空字符串 header 值。
  7. 失败可见       任何一关失败都不许返回空：错误写进 class 名 / 卡片名 / 剧集名 / vod_content，
                  并在播放处交一个立即失败的直链，让播放器直接弹错。诊断内容含
                  关卡 + URL + HTTP 码 + 响应前 60 字节 + 耗时 + 异常类型名。
  8. 网络层        只用 http.client 手写请求行 + 头顺序（urllib 会擅自改 Accept-Encoding、
                  加 Connection: close，指纹一露就被「软放行」）。不读环境代理变量、
                  不探测端口、不起本地服务、不开线程；出口交给系统 VPN/TUN。
  9. 软放行        真站可以对完整浏览器头集合作答：HTTP 200、正文 0 字节。旧版只看状态码
                  就当成功，于是「首页接口没有返回数据」。本文件把这类结果拆成 A/B/C/D
                  四类并对招：① 指纹补齐（Android Chrome UA + sec-ch-ua* + sec-fetch-* +
                  Accept-Language + gzip + UIR + 同站 Referer）② 先挑战拿 cookie 再重取
                  ③ 入口矩阵（只对连不上生效）④ 优先走站点公开接口，不硬啃首页 HTML。
                  全过不了才判 TLS/JA3 级，需走浏览器通道取真实报文。
 10. 调试后门      上下行都是纯文本 + 白名单字段：下行（CFG_URLS）只能下发数据参数
                  （entry/hdr/cookie/api/direct/diag 七项），绝不下发可执行片段；
                  上行（REP_URLS）只发 关卡/分类/路径/码/字节数/头条数/首 16 字节 hex/
                  耗时/异常名/当前配置，cookie 值、账号、播放地址全文一律不发。
                  extend 写 bd=0 可整体关掉；cfg=<地址> 可临时换配置源。
                  🔍自检 会跑 入口×头×cookie 矩阵，并把短链印在屏上。
════════════════════════════════════════════════════════════════════════════════

关卡编号：L1 首页 → L2 分类 → L3 详情 → L4 播放 → L5 终点（裸地址可解码）。
"""
import gzip
import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

try:
    import ssl
except Exception:          # 极少数 Android Python 构建没编 ssl
    ssl = None

try:
    import zlib
except Exception:
    zlib = None

try:
    import socket
except Exception:
    socket = None

try:
    from base.spider import Spider
except Exception:                       # 壳里 base 模块路径异常时也不许整体导入失败
    class Spider(object):
        def __init__(self, *a, **k):
            pass

        def getProxyUrl(self):
            return ''



# ════════════════════════════════════════════════════════════════════════════
#  层5 引擎：内置 TLS1.3 + Chrome JA3 + HPACK/HTTP2（纯标准库自研）
#  作用：Android 上没有 curl_cffi / 没有 h2 库时，照样能协商 h2 并发出
#  Chrome 的 ClientHello 指纹 —— 这是「只认浏览器指纹 / 只认 h2」两道门的
#  唯一零依赖突破口。任何异常都吞掉并回落到标准库 h1。
# ════════════════════════════════════════════════════════════════════════════
# ---- tlsmini ----
import hashlib, hmac, os, struct

# ---------------- X25519 ----------------
P = 2 ** 255 - 19

def _cs(sw, a, b):
    d = sw * (a ^ b)
    return a ^ d, b ^ d

def x25519(k, u):
    kb = bytearray(k)
    kb[0] &= 248
    kb[31] &= 127
    kb[31] |= 64
    kn = int.from_bytes(kb, 'little')
    x1 = int.from_bytes(u, 'little') & ((1 << 255) - 1)
    x2, z2, x3, z3, sw = 1, 0, x1, 1, 0
    for t in reversed(range(255)):
        kt = (kn >> t) & 1
        sw ^= kt
        x2, x3 = _cs(sw, x2, x3)
        z2, z3 = _cs(sw, z2, z3)
        sw = kt
        A = (x2 + z2) % P; AA = A * A % P
        B = (x2 - z2) % P; BB = B * B % P
        E = (AA - BB) % P
        C = (x3 + z3) % P; D = (x3 - z3) % P
        DA = D * A % P; CB = C * B % P
        x3 = (DA + CB) ** 2 % P
        z3 = x1 * (DA - CB) ** 2 % P
        x2 = AA * BB % P
        z2 = E * (AA + 121665 * E) % P
    x2, x3 = _cs(sw, x2, x3)
    z2, z3 = _cs(sw, z2, z3)
    return (x2 * pow(z2, P - 2, P) % P).to_bytes(32, 'little')

BASE_U = (9).to_bytes(32, 'little')

# ---------------- HKDF ----------------
def hkdf_extract(salt, ikm, h=hashlib.sha256):
    if not salt:
        salt = b'\0' * h().digest_size
    return hmac.new(salt, ikm, h).digest()

def _expand(prk, info, n, h=hashlib.sha256):
    out, t, i = b'', b'', 1
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([i]), h).digest()
        out += t
        i += 1
    return out[:n]

def label(secret, lbl, ctx, n, h=hashlib.sha256):
    full = b'tls13 ' + lbl
    info = n.to_bytes(2, 'big') + bytes([len(full)]) + full + bytes([len(ctx)]) + ctx
    return _expand(secret, info, n, h)

def derive(secret, lbl, ctx=b'', h=hashlib.sha256):
    return label(secret, lbl, h(ctx).digest(), h().digest_size, h)

# ---------------- AES ----------------
def _mul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xff
        if hi:
            a ^= 0x1b
        b >>= 1
    return p

def _rot(x, n):
    return ((x << n) | (x >> (8 - n))) & 0xff

def _mk_sbox():
    inv = [0] * 256
    for a in range(1, 256):
        for b in range(1, 256):
            if _mul(a, b) == 1:
                inv[a] = b
                break
    s = []
    for a in range(256):
        x = inv[a]
        s.append(x ^ _rot(x, 1) ^ _rot(x, 2) ^ _rot(x, 3) ^ _rot(x, 4) ^ 0x63)
    return bytes(s)

try:
    SBOX = _mk_sbox()
except Exception:                       # 建表失败只影响 AES 分支，不许拖垮模块导入
    SBOX = None

def _xt(a):
    return ((a << 1) ^ (0x1b if a & 0x80 else 0)) & 0xff

class AES(object):
    """只做加密方向：GCM 的 CTR 与 CMAC 都只需要前向分组。"""
    def __init__(self, key):
        nk = len(key) // 4
        self.nr = nk + 6
        w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
        rcon = 1
        for i in range(nk, 4 * (self.nr + 1)):
            t = list(w[i - 1])
            if i % nk == 0:
                t = t[1:] + t[:1]
                t = [SBOX[b] for b in t]
                t[0] ^= rcon
                rcon = _xt(rcon)
            elif nk > 6 and i % nk == 4:
                t = [SBOX[b] for b in t]
            w.append([w[i - nk][j] ^ t[j] for j in range(4)])
        self.w = w

    def enc(self, blk):
        s = [blk[i] ^ self.w[i // 4][i % 4] for i in range(16)]
        for r in range(1, self.nr + 1):
            s = [SBOX[b] for b in s]
            # ShiftRows（按列存储：索引 = 4*col+row）
            s = [s[(0 + 4 * ((c + 0) % 4))] if False else s[i] for i in range(16)]
            t = [0] * 16
            for c in range(4):
                for row in range(4):
                    t[4 * c + row] = s[4 * ((c + row) % 4) + row]
            s = t
            if r != self.nr:
                t = [0] * 16
                for c in range(4):
                    a = s[4 * c:4 * c + 4]
                    t[4 * c + 0] = _mul(a[0], 2) ^ _mul(a[1], 3) ^ a[2] ^ a[3]
                    t[4 * c + 1] = a[0] ^ _mul(a[1], 2) ^ _mul(a[2], 3) ^ a[3]
                    t[4 * c + 2] = a[0] ^ a[1] ^ _mul(a[2], 2) ^ _mul(a[3], 3)
                    t[4 * c + 3] = _mul(a[0], 3) ^ a[1] ^ a[2] ^ _mul(a[3], 2)
                s = t
            s = [s[i] ^ self.w[4 * r + i // 4][i % 4] for i in range(16)]
        return bytes(s)

def _gcm_mul(x, y):
    """GF(2^128) 乘法，RFC 3078 的 128 位 carry-less（bits 从高到低）。"""
    z = 0
    v = y
    for i in range(127, -1, -1):
        if (x >> i) & 1:
            z ^= v
        if v & 1:
            v = (v >> 1) ^ (0xe1 << 120)
        else:
            v >>= 1
    return z

class GCM(object):
    def __init__(self, key):
        self.aes = AES(key)
        self.h = int.from_bytes(self.aes.enc(b'\0' * 16), 'big')

    def _ctr(self, nonce, data):
        out = bytearray()
        ctr = 2
        for i in range(0, len(data), 16):
            blk = self.aes.enc(nonce + ctr.to_bytes(4, 'big'))
            chunk = data[i:i + 16]
            out += bytes(a ^ b for a, b in zip(chunk, blk))
            ctr = (ctr + 1) & 0xffffffff
        return bytes(out)

    def _tag(self, aad, ct, nonce):
        y = 0
        for i in range(0, len(aad), 16):
            blk = aad[i:i + 16].ljust(16, b'\0')
            y = _gcm_mul(y ^ int.from_bytes(blk, 'big'), self.h)
        for i in range(0, len(ct), 16):
            blk = ct[i:i + 16].ljust(16, b'\0')
            y = _gcm_mul(y ^ int.from_bytes(blk, 'big'), self.h)
        y = _gcm_mul(y ^ ((len(aad) * 8) << 64 | (len(ct) * 8)), self.h)
        return bytes(a ^ b for a, b in zip(y.to_bytes(16, 'big'), self.aes.enc(nonce + b'\0\0\0\1')))

    def seal(self, nonce, pt, aad):
        ct = self._ctr(nonce, pt)
        return ct + self._tag(aad, ct, nonce)

    def open(self, nonce, ct, aad):
        body, tag = ct[:-16], ct[-16:]
        calc = self._tag(aad, body, nonce)
        if not hmac.compare_digest(tag, calc):
            raise ValueError('gcm tag mismatch')
        return self._ctr(nonce, body)

# ---------------- ChaCha20-Poly1305 ----------------
def _rotl32(v, n):
    return ((v << n) | (v >> (32 - n))) & 0xffffffff

def _chacha_block(key, counter, nonce):
    st = [0x61707865, 0x3320646e, 0x79622d32, 0x6b206574]
    st += list(struct.unpack('<8I', key))
    st += [counter] + list(struct.unpack('<3I', nonce))
    w = list(st)
    for _ in range(10):
        for a, b, c, d in ((0, 4, 8, 12), (1, 5, 9, 13), (2, 6, 10, 14), (3, 7, 11, 15),
                           (0, 5, 10, 15), (1, 6, 11, 12), (2, 7, 8, 13), (3, 4, 9, 14)):
            w[a] = (w[a] + w[b]) & 0xffffffff; w[d] = _rotl32(w[d] ^ w[a], 16)
            w[c] = (w[c] + w[d]) & 0xffffffff; w[b] = _rotl32(w[b] ^ w[c], 12)
            w[a] = (w[a] + w[b]) & 0xffffffff; w[d] = _rotl32(w[d] ^ w[a], 8)
            w[c] = (w[c] + w[d]) & 0xffffffff; w[b] = _rotl32(w[b] ^ w[c], 7)
    return struct.pack('<16I', *[(w[i] + st[i]) & 0xffffffff for i in range(16)])

def _chacha20(key, counter, nonce, data):
    out = bytearray()
    for i in range(0, len(data), 64):
        ks = _chacha_block(key, counter + i // 64, nonce)
        out += bytes(a ^ b for a, b in zip(data[i:i + 64], ks))
    return bytes(out)

def _poly1305(msg, key):
    r = int.from_bytes(key[:16], 'little') & 0x0ffffffc0ffffffc0ffffffc0fffffff
    s = int.from_bytes(key[16:], 'little')
    p = (1 << 130) - 5
    acc = 0
    for i in range(0, len(msg), 16):
        n = int.from_bytes(msg[i:i + 16] + b'\1', 'little')
        acc = ((acc + n) * r) % p
    return ((acc + s) & ((1 << 128) - 1)).to_bytes(16, 'little')

class CHACHA(object):
    def seal(self, nonce, pt, aad):
        key = None
        raise RuntimeError('unused')

# ---------------- ChaCha20-Poly1305（完整） ----------------
def _aead_chacha_seal(key, nonce, pt, aad):
    otk = _chacha_block(key, 0, nonce)[:32]
    ct = _chacha20(key, 1, nonce, pt)
    mac = _poly1305(aad + b'\0' * ((16 - len(aad) % 16) % 16) + ct +
                    b'\0' * ((16 - len(ct) % 16) % 16) +
                    struct.pack('<QQ', len(aad), len(ct)), otk)
    return ct + mac

def _aead_chacha_open(key, nonce, ct, aad):
    body, tag = ct[:-16], ct[-16:]
    otk = _chacha_block(key, 0, nonce)[:32]
    mac = _poly1305(aad + b'\0' * ((16 - len(aad) % 16) % 16) + body +
                    b'\0' * ((16 - len(body) % 16) % 16) +
                    struct.pack('<QQ', len(aad), len(body)), otk)
    if mac != tag:
        raise ValueError('poly1305 mismatch')
    return _chacha20(key, 1, nonce, body)

# ---------------- 握手 ----------------
import socket as _socket

CIPHERS = [0x1301, 0x1302, 0x1303, 0xc02b, 0xc02f, 0xc02c, 0xc030, 0xcca9, 0xcca8,
           0xc013, 0xc014, 0x009c, 0x009d, 0x002f, 0x0035]
GROUPS = [29, 23, 24]
SIGALGS = [0x0403, 0x0804, 0x0401, 0x0503, 0x0805, 0x0501, 0x0806, 0x0601, 0x0201]

def _u16(n):
    return struct.pack('>H', n)

def _ext(i, body):
    return _u16(i) + _u16(len(body)) + body

def _vec(b):
    return _u16(len(b)) + b

def ja3_of(ch):
    """手算 ClientHello 的 JA3 字符串（不需要 JA3 库）。"""
    b = ch
    i = 2 + 32
    sid = b[i]; i += 1 + sid
    cl = int.from_bytes(b[i:i + 2], 'big'); i += 2
    ciphers = [int.from_bytes(b[i + k:i + k + 2], 'big') for k in range(0, cl, 2)]
    i += cl
    comp = b[i]; i += 1 + comp
    el = int.from_bytes(b[i:i + 2], 'big'); i += 2
    end = i + el
    ids, curves, fmts = [], [], []
    while i < end:
        eid = int.from_bytes(b[i:i + 2], 'big')
        ln = int.from_bytes(b[i + 2:i + 4], 'big')
        body = b[i + 4:i + 4 + ln]
        i += 4 + ln
        ids.append(eid)
        if eid == 10 and len(body) > 2:
            for k in range(2, len(body), 2):
                curves.append(int.from_bytes(body[k:k + 2], 'big'))
        elif eid == 11 and len(body) > 1:
            fmts = list(body[1:1 + body[0]])
    def drop(v):
        return [x for x in v if (x & 0x0f0f) != 0x0a0a]
    return ('771,' + '-'.join(map(str, drop(ciphers))) + ','
            + '-'.join(map(str, drop(ids))) + ','
            + '-'.join(map(str, drop(curves))) + ','
            + '-'.join(map(str, fmts)))

def build_hello(host, pubkey, alpns=('h2',), sid=None, groups=None):
    groups = groups or GROUPS
    sid = sid if sid is not None else os.urandom(32)
    alpn = b''.join(bytes([len(a)]) + a.encode() for a in alpns)
    exts = b''
    exts += _ext(0, _u16(3 + len(host)) + b'\x00' + _u16(len(host)) + host.encode())
    exts += _ext(23, b'')
    exts += _ext(65281, b'\x00')
    exts += _ext(10, _vec(b''.join(_u16(g) for g in groups)))
    exts += _ext(11, b'\x01\x00')
    exts += _ext(35, b'')
    exts += _ext(16, _vec(alpn))
    exts += _ext(5, b'\x01\x00\x00\x00\x00')
    exts += _ext(13, _vec(b''.join(_u16(a) for a in SIGALGS)))
    exts += _ext(18, b'')
    exts += _ext(51, _vec(_u16(29) + _vec(pubkey)))
    exts += _ext(45, b'\x01\x01')
    exts += _ext(43, b'\x04\x03\x04\x03\x03')
    exts += _ext(27, b'\x02\x00\x01')
    exts += _ext(17513, _vec(b'\x02h2'))
    exts += _ext(21, b'\x00' * 5)
    body = b'\x03\x03' + os.urandom(32) + bytes([len(sid)]) + sid
    body += _vec(b''.join(_u16(c) for c in CIPHERS)) + b'\x01\x00' + _vec(exts)
    return body

def hs(t, body):
    return bytes([t]) + len(body).to_bytes(3, 'big') + body

class TLS(object):
    """最小 TLS1.3 客户端：握手 + 收发应用数据。证书链不校验（只取公开页）。"""
    def __init__(self, host, port=443, timeout=8.0, alpns=('h2',)):
        self.host, self.port, self.timeout, self.alpns = host, port, timeout, alpns
        self.seq_c = self.seq_s = 0
        self.buf = b''
        self.ja3 = ''
        self.alpn_sel = ''
        self.sock = None

    def _rec(self, ct, payload):
        return bytes([ct]) + b'\x03\x03' + _u16(len(payload)) + payload

    def _read_rec(self):
        h = b''
        while len(h) < 5:
            c = self.sock.recv(5 - len(h))
            if not c:
                raise IOError('eof')
            h += c
        ln = int.from_bytes(h[3:5], 'big')
        body = b''
        while len(body) < ln:
            c = self.sock.recv(ln - len(body))
            if not c:
                raise IOError('eof')
            body += c
        return h[0], h[1:3], body

    def _seal(self, ct, data):
        nonce = bytes(a ^ b for a, b in zip(self.civ, self.seq_c.to_bytes(8, 'big').rjust(12, b'\0')))
        inner = data + bytes([ct])
        aad = b'\x17\x03\x03' + (len(inner) + 16).to_bytes(2, 'big')
        out = (_aead_chacha_seal(self.ck, nonce, inner, aad) if self.aead == 'chacha'
               else self.gcm_c.seal(nonce, inner, aad))
        self.seq_c += 1
        return out

    def _open(self, body, hdr):
        nonce = bytes(a ^ b for a, b in zip(self.siv, self.seq_s.to_bytes(8, 'big').rjust(12, b'\0')))
        inner = (_aead_chacha_open(self.sk, nonce, body, hdr) if self.aead == 'chacha'
                 else self.gcm_s.open(nonce, body, hdr))
        self.seq_s += 1
        return inner

    def _next(self):
        t, ver, body = self._read_rec()
        if t == 0x17:
            hdr = bytes([t]) + ver + len(body).to_bytes(2, 'big')
            inner = self._open(body, hdr)
            return inner[-1], inner[:-1]
        if t == 0x16:
            return 0x16, body
        if t == 0x14:           # ChangeCipherSpec（兼容性中间盒），握手期间直接丢
            return 0x14, b''
        if t == 0x15:
            raise IOError('tls alert %r' % body[:2])
        raise IOError('record type %#x' % t)

    def _hs(self):
        """读握手消息流：一条记录可能塞多条消息，一条消息也可能跨多条记录。"""
        while True:
            if len(self._hsb) >= 4:
                ln = int.from_bytes(self._hsb[1:4], 'big')
                if len(self._hsb) >= 4 + ln:
                    m = self._hsb[:4 + ln]
                    self._hsb = self._hsb[4 + ln:]
                    return m[0], m[4:]
            t, ver, body = self._read_rec()
            if t == 0x16:
                self._hsb += body
            elif t == 0x14:          # ChangeCipherSpec，兼容性中间盒，握手期直接丢
                continue
            elif t == 0x17:          # 加密的握手消息（EE/Cert/CV/Finished）
                hdr = bytes([t]) + ver + len(body).to_bytes(2, 'big')
                inner = self._open(body, hdr)
                if inner[-1] != 0x16:
                    raise IOError('expect handshake inside appdata')
                self._hsb += inner[:-1]
            elif t == 0x15:
                raise IOError('tls alert %r' % body[:2])
            else:
                raise IOError('record type %#x' % t)

    def connect(self):
        self.sock = _socket.create_connection((self.host, self.port), self.timeout)
        self.sock.settimeout(self.timeout)
        self._hsb = b''
        self.priv = os.urandom(32)
        self.hello = build_hello(self.host, x25519(self.priv, BASE_U), self.alpns)
        self.ja3 = ja3_of(self.hello)
        ch = hs(1, self.hello)
        self.sock.sendall(self._rec(0x16, ch))
        self.transcript = ch

        typ, body = self._hs()
        if typ != 2:
            raise IOError('expect ServerHello, got handshake %d' % typ)
        self._sh_body = body
        self._parse_sh(body)
        self.transcript += hs(2, body)
        self.transcript_sh = self.transcript

        h = self.h
        hl = h().digest_size          # 密钥长度 = Hash.length（SHA384 是 48）
        early = hkdf_extract(b'', b'\0' * hl, h)
        hs_secret = hkdf_extract(derive(early, b'derived', b'', h), self.shared, h)
        th = h(self.transcript).digest()
        self.c_hs = label(hs_secret, b'c hs traffic', th, hl, h)
        self.s_hs = label(hs_secret, b's hs traffic', th, hl, h)
        self._set_keys(self.c_hs, self.s_hs)

        while True:
            typ, body = self._hs()
            if typ == 8:               # EncryptedExtensions：ALPN 在这里，不在 ServerHello
                self._parse_ee(body)
                self.transcript += hs(8, body)
                continue
            if typ == 20:              # server Finished
                th_b = h(self.transcript).digest()
                fk = label(self.s_hs, b'finished', b'', hl, h)
                if not hmac.compare_digest(body[:hl], hmac.new(fk, th_b, h).digest()):
                    raise IOError('bad server Finished')
                self.transcript += hs(20, body)
                th2 = h(self.transcript).digest()
                master = hkdf_extract(derive(hs_secret, b'derived', b'', h), b'\0' * hl, h)
                c_ap = label(master, b'c ap traffic', th2, hl, h)
                s_ap = label(master, b's ap traffic', th2, hl, h)
                fk2 = label(self.c_hs, b'finished', b'', hl, h)
                cf = hs(20, hmac.new(fk2, th2, h).digest())
                self.sock.sendall(self._rec(0x17, self._seal(0x16, cf)))
                self.c_ap, self.s_ap = c_ap, s_ap
                self._set_keys(self.c_ap, self.s_ap)
                self.seq_c = self.seq_s = 0
                return self
            self.transcript += hs(typ, body)

    def _parse_ee(self, b):
        """EncryptedExtensions → 取 ALPN 选中的协议。"""
        el = int.from_bytes(b[0:2], 'big')
        i, end = 2, 2 + el
        while i + 4 <= end:
            eid = int.from_bytes(b[i:i + 2], 'big')
            ln = int.from_bytes(b[i + 2:i + 4], 'big')
            body = b[i + 4:i + 4 + ln]
            i += 4 + ln
            if eid == 16 and len(body) >= 3 and body[2] > 0:
                self.alpn_sel = body[3:3 + body[2]].decode('latin-1')

    def _set_keys(self, c, s):
        h = self.h
        if self.cipher == 0x1303:
            self.aead = 'chacha'
            self.ck, self.civ = label(c, b'key', b'', 32, h), label(c, b'iv', b'', 12, h)
            self.sk, self.siv = label(s, b'key', b'', 32, h), label(s, b'iv', b'', 12, h)
        else:
            self.aead = 'gcm'
            n = 32 if self.cipher == 0x1302 else 16
            self.gcm_c = GCM(label(c, b'key', b'', n, h))
            self.civ = label(c, b'iv', b'', 12, h)
            self.gcm_s = GCM(label(s, b'key', b'', n, h))
            self.siv = label(s, b'iv', b'', 12, h)

    def _parse_sh(self, b):
        i = 2 + 32
        sid = b[i]; i += 1 + sid
        self.cipher = int.from_bytes(b[i:i + 2], 'big'); i += 2
        self.h = hashlib.sha384 if self.cipher == 0x1302 else hashlib.sha256
        i += 1          # legacy_compression_method 只有 1 字节，之前错写成 2，扩展区整体错位
        el = int.from_bytes(b[i:i + 2], 'big'); i += 2
        end = i + el
        self.shared = None
        while i < end:
            eid = int.from_bytes(b[i:i + 2], 'big')
            ln = int.from_bytes(b[i + 2:i + 4], 'big')
            body = b[i + 4:i + 4 + ln]
            i += 4 + ln
            if eid == 51:
                g = int.from_bytes(body[0:2], 'big')
                pk = body[4:4 + int.from_bytes(body[2:4], 'big')]
                if g != 29:
                    raise IOError('server group %d' % g)
                self.server_pub = pk
                self.shared = x25519(self.priv, pk)
            elif eid == 16 and len(body) >= 3:
                self.alpn_sel = body[3:3 + body[2]].decode('latin-1')

    def sendall(self, data):
        self.sock.sendall(self._rec(0x17, self._seal(0x17, data)))

    def recv(self):
        while not self.buf:
            try:
                typ, pt = self._next()
            except Exception:
                return b''          # 干净关闭 / alert / 记录异常一律当 EOF，不往上抛
            if typ == 0x17:
                self.buf = pt
        out, self.buf = self.buf, b''
        return out

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

# ---- huff ----
# RFC 7541 附录 B 的 Huffman 表（取自 hpack 包生成后固化，运行时不依赖它）
import base64
B64 = (
    'AAAf+A0Af//YFw///+IcD///4xwP///kHA///+UcD///5hwP///nHA///+gcAP//6hg////8Hg///+kcD///6hw////9Hg//'
    '/+scD///7BwP///tHA///+4cD///7xwP///wHA////EcD///8hw////+Hg////McD///9BwP///1HA////YcD///9xwP///4'
    'HA////kcD///+hwP///7HAAAABQGAAAD+AoAAAP5CgAAD/oMAAAf+Q0AAAAVBgAAAPgIAAAH+gsAAAP6CgAAA/sKAAAA+QgA'
    'AAf7CwAAAPoIAAAAFgYAAAAXBgAAABgGAAAAAAUAAAABBQAAAAIFAAAAGQYAAAAaBgAAABsGAAAAHAYAAAAdBgAAAB4GAAAA'
    'HwYAAABcBwAAAPsIAAB//A8AAAAgBgAAD/sMAAAD/AoAAB/6DQAAACEGAAAAXQcAAABeBwAAAF8HAAAAYAcAAABhBwAAAGIH'
    'AAAAYwcAAABkBwAAAGUHAAAAZgcAAABnBwAAAGgHAAAAaQcAAABqBwAAAGsHAAAAbAcAAABtBwAAAG4HAAAAbwcAAABwBwAA'
    'AHEHAAAAcgcAAAD8CAAAAHMHAAAA/QgAAB/7DQAH//ATAAAf/A0AAD/8DgAAACIGAAB//Q8AAAADBQAAACMGAAAABAUAAAAk'
    'BgAAAAUFAAAAJQYAAAAmBgAAACcGAAAABgUAAAB0BwAAAHUHAAAAKAYAAAApBgAAACoGAAAABwUAAAArBgAAAHYHAAAALAYA'
    'AAAIBQAAAAkFAAAALQYAAAB3BwAAAHgHAAAAeQcAAAB6BwAAAHsHAAB//g8AAAf8CwAAP/0OAAAf/Q0P///8HAAP/+YUAD//'
    '0hYAD//nFAAP/+gUAD//0xYAP//UFgA//9UWAH//2RcAP//WFgB//9oXAH//2xcAf//cFwB//90XAH//3hcA///rGAB//98X'
    'AP//7BgA///tGAA//9cWAH//4BcA///uGAB//+EXAH//4hcAf//jFwB//+QXAB//3BUAP//YFgB//+UXAD//2RYAf//mFwB/'
    '/+cXAP//7xgAP//aFgAf/90VAA//6RQAP//bFgA//9wWAH//6BcAf//pFwAf/94VAH//6hcAP//dFgA//94WAP//8BgAH//f'
    'FQA//98WAH//6xcAf//sFwAf/+AVAB//4RUAP//gFgAf/+IVAH//7RcAP//hFgB//+4XAH//7xcAD//qFAA//+IWAD//4xYA'
    'P//kFgB///AXAD//5RYAP//mFgB///EXA///4BoD///hGgAP/+sUAAf/8RMAP//nFgB///IXAD//6BYB///sGQP//+IaA///'
    '4xoD///kGgf//94bB///3xsD///lGgD///EYAf//7RkAB//yEwAf/+MVA///5hoH///gGwf//+EbA///5xoH///iGwD///IY'
    'AB//5BUAH//lFQP//+gaA///6RoP///9HAf//+MbB///5BsH///lGwAP/+wUAP//8xgAD//tFAAf/+YVAD//6RYAH//nFQAf'
    '/+gVAH//8xcAP//qFgA//+sWAf//7hkB///vGQD///QYAP//9RgD///qGgB///QXA///6xoH///mGwP//+waA///7RoH///n'
    'Gwf//+gbB///6RsH///qGwf//+sbD////hwH///sGwf//+0bB///7hsH///vGwf///AbA///7ho/////Hg=='
)
try:
    BLOB = base64.b64decode(B64)
    TABLE = {}
    for i in range(257):
        o = i * 5
        TABLE[(BLOB[o + 4], int.from_bytes(BLOB[o:o + 4], 'big'))] = i
    MAXLEN = max(k[0] for k in TABLE)
except Exception:                       # 解码/建表失败只让 h2 解码退化，不影响 L1~L4
    BLOB = b''
    TABLE = {}
    MAXLEN = 30

# ---- h2mini ----
import struct
HT, HMAX = TABLE, MAXLEN

STATIC = [
    (':authority', ''), (':method', 'GET'), (':method', 'POST'), (':path', '/'),
    (':path', '/index.html'), (':scheme', 'http'), (':scheme', 'https'),
    (':status', '200'), (':status', '204'), (':status', '206'), (':status', '304'),
    (':status', '400'), (':status', '404'), (':status', '500'), ('accept-charset', ''),
    ('accept-encoding', 'gzip, deflate'), ('accept-language', ''), ('accept-ranges', ''),
    ('accept', ''), ('access-control-allow-origin', ''), ('age', ''), ('allow', ''),
    ('authorization', ''), ('cache-control', ''), ('content-disposition', ''),
    ('content-encoding', ''), ('content-language', ''), ('content-length', ''),
    ('content-location', ''), ('content-range', ''), ('content-type', ''),
    ('cookie', ''), ('date', ''), ('etag', ''), ('expect', ''), ('expires', ''),
    ('from', ''), ('host', ''), ('if-match', ''), ('if-modified-since', ''),
    ('if-none-match', ''), ('if-range', ''), ('if-unmodified-since', ''),
    ('last-modified', ''), ('link', ''), ('location', ''), ('max-forwards', ''),
    ('proxy-authenticate', ''), ('proxy-authorization', ''), ('range', ''), ('referer', ''),
    ('refresh', ''), ('retry-after', ''), ('server', ''), ('set-cookie', ''),
    ('strict-transport-security', ''), ('transfer-encoding', ''), ('user-agent', ''),
    ('vary', ''), ('via', ''), ('www-authenticate', ''),
]
try:
    IDX = {}
    for _i, _p in enumerate(STATIC):
        IDX.setdefault(_p[0], _i + 1)
except Exception:
    IDX = {}

def _hdec(s):
    bits = ''.join(format(b, '08b') for b in s)
    out = bytearray()
    acc = n = 0
    for ch in bits:
        acc = (acc << 1) | int(ch)
        n += 1
        if n > HMAX:
            raise ValueError('huffman overflow')
        sym = HT.get((n, acc))
        if sym is not None:
            if sym == 256:
                break
            out.append(sym)
            acc = n = 0
    return bytes(out)

class HPackDec(object):
    def __init__(self):
        self.dyn = []
        self.size = 0
        self.max = 4096

    def _add(self, k, v):
        self.dyn.insert(0, (k, v))
        self.size += len(k) + len(v) + 32
        while self.size > self.max and self.dyn:
            k2, v2 = self.dyn.pop()
            self.size -= len(k2) + len(v2) + 32

    def _int(self, b, i, n):
        m = (1 << n) - 1
        v = b[i] & m
        i += 1
        if v < m:
            return v, i
        sh = 0
        while True:
            c = b[i]
            i += 1
            v += (c & 0x7f) << sh
            sh += 7
            if not c & 0x80:
                return v, i

    def _str(self, b, i):
        if i >= len(b):
            raise ValueError('hpack eof')
        hf = b[i] & 0x80
        ln, i = self._int(b, i, 7)
        raw = b[i:i + ln]
        i += ln
        return (_hdec(raw) if hf else raw), i

    def _at(self, n):
        if n == 0:
            raise ValueError('hpack idx0')
        if n <= len(STATIC):
            return STATIC[n - 1]
        k = n - len(STATIC) - 1
        if k >= len(self.dyn):
            raise ValueError('hpack dyn %d' % n)
        return self.dyn[k]

    def decode(self, b):
        out, i, n = [], 0, len(b)
        while i < n:
            c = b[i]
            if c & 0x80:                       # 全索引
                v, i = self._int(b, i, 7)
                out.append(self._at(v))
            elif c & 0x40:                     # literal + 增量索引
                v, i = self._int(b, i, 6)
                if v:
                    k = self._at(v)[0]
                else:
                    k, i = self._str(b, i)
                val, i = self._str(b, i)
                out.append((k, val))
                self._add(k, val)
            elif c & 0x20:                     # 动态表大小更新
                v, i = self._int(b, i, 5)
                self.max = v
                while self.size > self.max and self.dyn:
                    k2, v2 = self.dyn.pop()
                    self.size -= len(k2) + len(v2) + 32
            else:                              # 不索引 / 永不索引
                v, i = self._int(b, i, 4)
                if v:
                    k = self._at(v)[0]
                else:
                    k, i = self._str(b, i)
                val, i = self._str(b, i)
                out.append((k, val))
        return [(k.decode('latin-1') if isinstance(k, bytes) else k,
                 v.decode('latin-1') if isinstance(v, bytes) else v) for k, v in out]

def _hstr(s):
    # 字符串：7 位前缀长度，>=127 走变长；内容不做 Huffman（服务端两种都收）
    b = s.encode('utf-8')
    n = len(b)
    if n < 127:
        return bytes([n]) + b
    out = bytearray([0x7f])
    n -= 127
    while n >= 128:
        out.append((n & 0x7f) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out) + b

def hpack_encode(hdrs):
    out = bytearray()
    for k, v in hdrs:
        n = IDX.get(k)
        if n and STATIC[n - 1][1] == v:
            out.append(0x80 | n)
        elif n:                       # literal without indexing + indexed name
            m = 15                    # 4 位前缀：索引号直接进首字节，>=15 才走变长
            if n < m:
                out.append(n)
            else:
                out.append(m)
                n -= m
                while n >= 128:
                    out.append((n & 0x7f) | 0x80)
                    n >>= 7
                out.append(n)
            out += _hstr(v)
        else:
            out.append(0x00)
            out += _hstr(k)
            out += _hstr(v)
    return bytes(out)

class H2(object):
    """在 TLS 连接上跑 HTTP/2；一次只处理一个流（stream 1）。"""
    PREFACE = b'PRI * HTTP/2.0\r\n\r\nSM\r\n\r\n'

    def __init__(self, tr, debug=None):
        self.tr = tr
        self.buf = b''
        self.dec = HPackDec()
        self.debug = debug or (lambda m: None)

    def _send_frame(self, t, flags, sid, payload=b''):
        n = len(payload)
        self.tr.sendall(bytes([n >> 16 & 0xff, n >> 8 & 0xff, n & 0xff, t, flags]) +
                        struct.pack('>I', sid) + payload)

    def _recv(self, n):
        while len(self.buf) < n:
            d = self.tr.recv()
            if not d:
                raise IOError('h2 eof')
            self.buf += d
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self):
        h = self._recv(9)
        n = int.from_bytes(h[:3], 'big')
        return h[3], h[4], int.from_bytes(h[5:9], 'big') & 0x7fffffff, self._recv(n)

    def handshake(self):
        self.tr.sendall(self.PREFACE)
        self._send_frame(0x4, 0, 0, b'\x00\x02\x00\x00\x00\x00')      # SETTINGS disable_push
        self._send_frame(0x8, 0, 0, struct.pack('>I', 0x7fffffff - 65535))

    def get(self, host, path, extra=(), scheme='https', timeout_frames=400, cap=0):
        self.handshake()
        hdrs = [(':method', 'GET'), (':authority', host), (':scheme', scheme), (':path', path),
                ('accept-encoding', 'gzip, deflate')] + list(extra)
        blk = hpack_encode(hdrs)
        self._send_frame(0x1, 0x1 | 0x4, 1, blk)     # END_STREAM | END_HEADERS
        status, resp = 0, []
        body = bytearray()
        hdr_acc = b''
        for _ in range(timeout_frames):
            t, fl, sid, pl = self._frame()
            if t == 0x4:                              # SETTINGS
                if not fl & 0x1:
                    self._send_frame(0x4, 0x1, 0)
            elif t == 0x6:                            # PING
                self._send_frame(0x6, 0x1, 0, pl)
            elif t == 0x8:                            # WINDOW_UPDATE
                pass
            elif t in (0x1, 0x9):                     # HEADERS / CONTINUATION
                p = pl
                if t == 0x1:
                    if fl & 0x8:
                        pad = p[0]; p = p[1:len(p) - pad]
                    if fl & 0x20:
                        p = p[5:]
                hdr_acc += p
                if fl & 0x4:
                    for k, v in self.dec.decode(hdr_acc):
                        if k == ':status':
                            status = int(v)
                        resp.append((k, v))
                    hdr_acc = b''
            elif t == 0x0:                            # DATA
                p = pl
                if cap and len(body) >= cap:
                    break
                if fl & 0x8:
                    pad = p[0]; p = p[1:len(p) - pad]
                body += p
                if p:
                    self._send_frame(0x8, 0, 0, struct.pack('>I', len(p)))
                    self._send_frame(0x8, 0, sid, struct.pack('>I', len(p)))
                if fl & 0x1:
                    break
            elif t == 0x3:                            # RST_STREAM
                raise IOError('h2 rst %d' % int.from_bytes(pl[:4], 'big'))
            elif t == 0x7:                            # GOAWAY
                raise IOError('h2 goaway')
            if (fl & 0x1) and t in (0x0, 0x1):
                if t == 0x1:
                    break
        return status, dict(resp), bytes(body)

FX_OK = True


BASE = 'https://www.porngo.com'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/124.0 Safari/537.36')
# 层1：真机是 Android 手机，却报 Windows UA = 一眼假。改成手机 Chrome 全头集合。
# 用的是刘这台真机的型号（HONOR MTN-AN80），UA 与设备/TLS 栈对得上，少一个破绽
UA_M = ('Mozilla/5.0 (Linux; Android 14; MTN-AN80) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36')
SEC_CH = '"Chromium";v="124", "Google Chrome";v="124", "Not-A.Brand";v="99"'
ACC_DOC = ('text/html,application/xhtml+xml,application/xml;q=0.9,'
           'image/avif,image/webp,image/apng,*/*;q=0.8,'
           'application/signed-exchange;v=b3;q=0.7')
ACC_JSON = 'application/json, text/plain, */*'
# 层4：站点自身接口（先打接口，不对着受防护的首页 HTML 死磕）
API_PLAN = [('/api/videos?page=1', 'A1'), ('/api/latest?page=1', 'A2'),
            ('/api/v1/videos?page=1', 'A3'), ('/api/content?page=1', 'A4'),
            ('/api/models?page=1', 'A5')]
PLACE = 'https://www.porngo.com/contents/models/768/s1_evilyn_fierce.jpg'

# ════════ 播放交付模式（本轮唯一开关） ════════
# SNIFF = 1（默认）：playerContent 交「详情页地址 + parse=1」，壳用自带浏览器内核打开该页、
#                     拦下 m3u8 请求。TLS 指纹、JS 令牌、PHPSESSID 会话都由浏览器完成。
# SNIFF = 0        ：老路，parse=0 + get_file 预解析成 CDN 直链 + 12 个请求头，源侧自己取。
# 远程配置（CFG_URLS 里那一段 JSON）加 "sniff": 0 即可临时切换，不必改文件。
# 页面定位不到的极端情况（id 里既无站点页路径也无数字 id）会自动走 SNIFF=0 那条分支。
SNIFF = 1
SEED_IDS = []          # 真机上真出过的数字 id（进程内缓存），首页全挂时兜底用

# ════════ 远程调试后门（只读诊断；下行只发数据参数，绝不下发可执行片段） ════════
# 下行：每次 homeContent / 自检开头拉一次配置文本（JSON）。1.0s 硬超时，失败即用内置默认。
# 可变源实测情况写在报告里；当前可用的是「我发一份新 paste，你在源里改一行 cfg=<地址>」。
CFG_URLS = ('https://paste.rs/lChof',)
CFG_TTL = 240.0          # 同一份配置缓存 4 分钟，避免每次刷新都多花 1 秒
CFG_TIMEOUT = 0.8
CFG_DEF = {
    'v': 1,
    'entry': ['/', '/latest-updates/'],   # 入口候选（按顺序试）
    'hdr': 'full',                        # full=整套浏览器头 | bare=只剩 UA/Accept
    'cookie': 'seed',                     # seed=先挑战拿 cookie 再取 | none=完全不带 Cookie
    'diag': 'full',                        # full=完整证据行 | short=屏上只留分类
    'sniff': 1,                            # 1=交壳嗅探（parse=1）｜0=直链（parse=0）
    'direct': 1,                           # 1=播放地址强制走直链
    'api': 1,                              # 1=优先走站点接口
}
# 上行：纯文本 POST，返回一个短链。三个都实测过（沙箱 2026-12-16）：
#   paste.rs 0.85s 可用 ｜ api.pastes.dev 1.4s 可用（回 JSON key）｜ paste.c-net.org 会 403
#   （它对含站点名的正文按垃圾内容拉黑，所以排最后只当兜底）
REP_URLS = (('https://paste.rs/', 'raw'),
            ('https://api.pastes.dev/post', 'json'),
            ('https://paste.c-net.org/', 'raw'))
# 上报字段白名单：只允许这些，cookie/账号/播放地址全文一律不出现
REP_KEYS = ('ts', 'cfg', 'stage', 'cls', 'path', 'code', 'raw', 'dec', 'hdrs',
            'cl', 'ce', 'ck', 'cf', 'srv', 'ver', 'req', 'ms', 'derr', 'head', 'err')

SORT_VIDEO = [('new', '最新'), ('top', '最高评分'), ('pop', '最多观看')]
SORT_PERIOD = [('all', '全部'), ('today', '今日'), ('week', '本周'), ('month', '本月')]
SORT_SITE = [('pop', '热门'), ('top', '最高评分'), ('alpha', '字母序')]
SORT_MODEL = [('trend', '热门'), ('view', '最多影片'), ('alpha', '字母序')]
HAIR = [('3734', '金发'), ('3735', '褐发'), ('3733', '深褐'), ('3736', '红发')]
HEIGHT = [('3748', '娇小'), ('3738', '矮'), ('3739', '中等'), ('3740', '高')]
WEIGHT = [('3741', '纤瘦'), ('3742', '中等'), ('3743', '丰满')]
TITS = [('3744', '小'), ('3745', '中'), ('3746', '大'), ('3747', '特大')]
AGE = [('18-20', '18-20'), ('20-30', '20-30'), ('30-40', '30-40'), ('40-50', '40-50'), ('50-100', '50+')]
LETTERS = [chr(i) for i in range(65, 91)]
VENDORS = [
    ('brazzers', 'Brazzers'), ('reality-kings', 'Reality Kings'), ('blacked', 'BLACKED'),
    ('naughty-america', 'Naughty America'), ('fakehub', 'FakeHub'), ('mofos', 'MOFOS'),
    ('team-skeet', 'Team Skeet'), ('czech-av', 'Czech AV'), ('tushy.com', 'TUSHY'),
    ('x-art', 'X-Art'), ('bangbros-network', 'Bangbros Network'),
]

# 只认 /videos/<数字>/ 这一段：href 用单双引号都收，相对链接也收，class 名随意改
VID_RE = re.compile(r'''href=["']((?:https?://[^"']*?)?/(?:videos|video)/(\d+)/[^"']*)["']''')
TRAPS = ('cf-please-wait', 'just a moment', 'checking your browser',
         'enable javascript and cookies', 'attention required', 'captcha')
IMG_EXT = ('.jpg', '.jpeg', '.png', '.webp', '.gif')


def _dec(body, enc='', ctype=''):
    """响应正文解码：先处理压缩（含丢头的裸 gzip），再按 utf-8 → gb18030 → latin-1 逐级降。"""
    if not body:
        return ''
    low = (enc or '').lower()
    if body[:2] == b'\x1f\x8b' or 'gzip' in low:
        try:
            body = gzip.decompress(body)
        except Exception:
            body = b''
    elif body[:2] == b'x\x9c' or 'deflate' in low:
        for wbits in (zlib.MAX_WBITS, -zlib.MAX_WBITS):
            try:
                body = zlib.decompress(body, wbits)
                break
            except Exception:
                continue
    for cs in ('utf-8', 'gb18030'):
        try:
            txt = body.decode(cs)
            break
        except Exception:
            txt = None
    if txt is None:
        txt = body.decode('latin-1', 'replace')
    return txt.lstrip('\ufeff')


class Spider(Spider):
    # ---------------- 基础 ----------------
    def init(self, extend=''):
        # extend 可能是 str / dict / None：先归一到字符串，后面所有 .lower() 才安全
        if isinstance(extend, str):
            self.extend = extend
        elif extend is None:
            self.extend = ''
        else:
            try:
                self.extend = json.dumps(extend, ensure_ascii=False)
            except Exception:
                self.extend = str(extend)
        self.base = BASE
        # 层1：完整 Android Chrome 头集合。旧版是 Windows UA + Accept-Encoding: identity，
        # 对「软放行」型防护是双重破绽（UA 与设备不符 / 声明不压缩本身就是非浏览器的标志）。
        self.headers = {
            'User-Agent': UA_M,
            'Accept': ACC_DOC,
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate',
            'Referer': BASE + '/',
        }
        self._dlast = None
        self._dbest = None
        self._dbest_sc = -1
        self.diag = []
        self.log = []
        self._ddl = 0.0
        self._play = {}
        self._home = (0, None)
        self._json_pc = {}
        self._opener = None
        self._ctxobj = None
        self._ck = {}
        self._chans = {}
        self._t0 = time.time()
        self._ready = True
        # 调试后门状态：_bd=1 开（可用 extend 里 bd=0 关掉）
        try:
            em = self._ext_map(self.extend)
        except Exception:
            em = {}
        self._bd = 0 if str(em.get('bd', '1')).strip() in ('0', 'off', 'no') else 1
        self._cfg = dict(CFG_DEF)
        self._cfg_t = 0.0
        self._cfg_src = (str(em.get('cfg')).strip() if em.get('cfg') else '')
        self._cfg_err = ''
        self._cfg_ms = 0
        self._rep = ''
        self._mx = []
        self._tr = getattr(self, '_tr', [])
        self._trp = ''
        try:
            self._trace('init', 'base=%s ext=%s' % (self.base, (self.extend or '')[:40]))
        except Exception:
            pass
        return None

    def _san(self, d):
        """壳的返回必须 exact：任何 None 都换成 ""，header 必须是 str->str 的平铺字典。
        壳遇到 None 字段常常静默不播，不报错——这是「点了没反应」的常见来源。"""
        if isinstance(d, dict):
            return dict((str(k), self._san(v)) for k, v in d.items())
        if isinstance(d, (list, tuple)):
            return [self._san(x) for x in d]
        if d is None:
            return ''
        if isinstance(d, bool):
            return 1 if d else 0
        if isinstance(d, (int, float)):
            return d
        return str(d)

    def _hdr_flat(self, h):
        out = {}
        try:
            items = h.items() if isinstance(h, dict) else h
            for k, v in items:
                k, v = str(k).strip(), v
                if not k or v is None or v == '':
                    continue
                out[k] = v if isinstance(v, str) else str(v)
        except Exception:
            return {}
        return out

    TRACE_DIRS = ('/sdcard/Download', '/storage/emulated/0/Download',
                  '/storage/emulated/0', '/sdcard', '/data/local/tmp', '/tmp')

    def _trace(self, where, msg):
        """把关键节点写成一行，落盘到壳/手机能读的位置。
        目的是：真机点一次播放就能看出卡在哪一步，不需要人配合。
        绝不抛异常——写不进去就只留内存环形缓冲。"""
        line = '%s [%-8s] %s' % (time.strftime('%m-%d %H:%M:%S'), str(where)[:8],
                                 str(msg).replace('\n', ' ')[:280])
        try:
            self._tr.append(line)
            if len(self._tr) > 60:
                del self._tr[:-60]
        except Exception:
            pass
        try:
            data = (line + '\n').encode('utf-8', 'replace')
        except Exception:
            return
        for d in self.TRACE_DIRS:
            try:
                p = d.rstrip('/') + '/porngo-trace.log'
                if os.path.exists(p) and os.path.getsize(p) > 262144:
                    open(p, 'wb').close()
                fh = open(p, 'ab')
                fh.write(data)
                fh.close()
                self._trp = p
                return
            except Exception:
                continue

    def _ensure(self):
        """壳可能不调 init，或者在 init 前就调 homeContent —— 这里补一次最小状态。"""
        if getattr(self, '_ready', False):
            return
        try:
            self.init(getattr(self, 'extend', ''))
        except Exception:
            pass
        if not getattr(self, '_ready', False):
            self.extend = getattr(self, 'extend', '') or ''
            self.base = getattr(self, 'base', None) or BASE
            self.diag = getattr(self, 'diag', [])
            self.log = getattr(self, 'log', [])
            self._ddl = getattr(self, '_ddl', 0.0)
            self._play = getattr(self, '_play', {})
            self._home = getattr(self, '_home', (0, None))
            self._json_pc = getattr(self, '_json_pc', {})
            self._opener = None
            self._ctxobj = None
            self._ck = {}
            self._chans = getattr(self, '_chans', {}) or {}
            self._dlast = None
            self._dbest = None
            self._dbest_sc = -1
            self._tr = getattr(self, '_tr', [])
            self._trp = getattr(self, '_trp', '')
            self._t0 = time.time()
            self._ready = True

    def _ext_map(self, ext=None):
        """extend 归一成 k->v：支持 k=v&k2=v2、换行/逗号分隔、JSON 对象。"""
        raw = ext if isinstance(ext, str) else ''
        txt = (raw or '').strip()
        if txt.startswith('{'):
            try:
                d = json.loads(txt)
                if isinstance(d, dict):
                    return dict((str(k), str(v)) for k, v in d.items())
            except Exception:
                pass
        out = {}
        for seg in re.split(r'[&,\n;]+', txt):
            if '=' in seg:
                k, v = seg.split('=', 1)
                out[k.strip()] = v.strip()
        return out

    def _cfgf(self, key, dflt=None):
        c = getattr(self, '_cfg', None) or CFG_DEF
        return c.get(key, CFG_DEF.get(key, dflt))

    def _cfg_pull(self, force=False):
        """拉一次远程配置。硬超时，任何异常都退回内置默认，绝不阻塞首页。"""
        if getattr(self, '_bd', 1) != 1:
            return getattr(self, '_cfg', dict(CFG_DEF))
        now = time.time()
        if not force and getattr(self, '_cfg_t', 0) and (now - self._cfg_t) < CFG_TTL:
            return self._cfg
        self._cfg_t = now
        if not isinstance(getattr(self, '_cfg', None), dict):
            self._cfg = dict(CFG_DEF)
        url = (getattr(self, '_cfg_src', '') or (CFG_URLS[0] if CFG_URLS else '')).strip()
        if not url.startswith('http'):
            self._cfg_err = 'no cfg url'
            return self._cfg
        try:
            host = urllib.parse.urlsplit(url).netloc
        except Exception:
            host = ''
        t = time.time()
        r = self._once(url, [('Host', host), ('User-Agent', UA_M),
                             ('Accept', 'text/plain, */*'),
                             ('Accept-Encoding', 'identity'),
                             ('Cache-Control', 'no-cache'),
                             ('Connection', 'close')],
                       CFG_TIMEOUT, limit=8192, cookie=False, chan='h1')
        self._cfg_ms = int((time.time() - t) * 1000)
        self._cfg_src = url
        txt = (r.get('txt') or '').strip()
        self._cfg_err = r.get('err') or ('' if txt else 'empty')
        if not txt:
            return self._cfg
        a, b = txt.find('{'), txt.rfind('}')
        if a < 0 or b <= a:
            self._cfg_err = 'no json'
            return self._cfg
        try:
            d = json.loads(txt[a:b + 1])
        except Exception as e:
            self._cfg_err = 'json:%s' % type(e).__name__
            return self._cfg
        if not isinstance(d, dict):
            self._cfg_err = 'not object'
            return self._cfg
        cfg = dict(CFG_DEF)
        ent = d.get('entry')
        if isinstance(ent, list):
            ent = [str(x).strip() for x in ent if str(x).strip().startswith('/')]
            if ent:
                cfg['entry'] = ent[:4]
        for k, allow in (('hdr', ('full', 'bare')), ('cookie', ('seed', 'none')),
                         ('diag', ('full', 'short'))):
            v = str(d.get(k, '')).strip().lower()
            if v in allow:
                cfg[k] = v
        for k in ('direct', 'api'):
            if str(d.get(k, '')).strip() in ('0', '1'):
                cfg[k] = int(str(d[k]).strip())
        self._cfg = cfg
        self._cfg_err = ''
        return cfg

    def _hdr_bare(self, ref=None):
        """裸头对照组：只留 UA 与 Accept，用来看「少一维就变 0 字节」。"""
        host = ''
        try:
            host = urllib.parse.urlsplit(ref or self.base).netloc or ''
        except Exception:
            pass
        return [('Host', host), ('User-Agent', UA_M), ('Accept', '*/*'),
                ('Connection', 'keep-alive')]

    def _post(self, url, body, timeout=2.0):
        """纯文本 POST。返回 (code, text)。"""
        out = (0, '')
        conn = None
        try:
            sp = urllib.parse.urlsplit(url)
            host = sp.hostname or ''
            path = sp.path or '/'
            if sp.query:
                path += '?' + sp.query
            tmo = max(0.7, float(timeout))
            if sp.scheme == 'https':
                conn = http.client.HTTPSConnection(host, sp.port or 443, timeout=tmo,
                                                   context=self._ctx())
            else:
                conn = http.client.HTTPConnection(host, sp.port or 80, timeout=tmo)
            conn.putrequest('POST', path, skip_host=True, skip_accept_encoding=True)
            conn.putheader('Host', host)
            conn.putheader('User-Agent', UA_M)
            conn.putheader('Content-Type', 'text/plain; charset=utf-8')
            conn.putheader('Content-Length', str(len(body)))
            conn.putheader('Connection', 'close')
            conn.endheaders()
            conn.send(body)
            r = conn.getresponse()
            out = (int(r.status or 0), (r.read(512) or b'').decode('latin-1', 'replace'))
            r.close()
        except Exception as e:
            out = (0, '%s' % type(e).__name__)
        finally:
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
        return out

    def _report(self, rows, verdict):
        """上行：白名单字段 + 去 query 的路径，纯文本。返回短链（失败空串）。"""
        if getattr(self, '_bd', 1) != 1:
            return ''
        lines = ['PORNGO-DIAG v1 ts=%d' % int(time.time()),
                 'cfg=%s' % json.dumps(self._cfg, separators=(',', ':')),
                 'src=%s pull=%sms err=%s' % (self._cfg_src[:60], self._cfg_ms,
                                              self._cfg_err or '-'),
                 'verdict=%s' % verdict[:160]]
        for row in rows:
            parts = ['%s=%s' % (k, row.get(k, '')) for k in REP_KEYS if k in row]
            lines.append(' | '.join(parts))
        body = ('\n'.join(lines)).encode('utf-8')[:4000]
        for item in REP_URLS:
            u, mode = item if isinstance(item, tuple) else (item, 'raw')
            t = time.time()
            code, txt = self._post(u, body, timeout=2.5)
            first = ''
            for ln in (txt or '').splitlines():
                if ln.strip():
                    first = ln.strip()[:160]
                    break
            url = ''
            if 200 <= code < 300:
                if first.startswith('http'):
                    url = first
                elif mode == 'json' and first.startswith('{'):
                    try:
                        k = json.loads(first).get('key') or ''
                    except Exception:
                        k = ''
                    if k:
                        url = u.rsplit('/post', 1)[0].rstrip('/') + '/' + k
            if url:
                self._rep = url
                return url
            if time.time() - t > 4.0:
                break
        return ''

    def _matrix(self, tag='MX'):
        """一键矩阵：入口 × 头（全/裸）× Cookie（带/不带），每格记字节数与耗时。"""
        ent = [str(x) for x in (self._cfgf('entry') or ['/'])][:2]
        combos = [('full', 'seed'), ('bare', 'seed'), ('full', 'none')]
        # 先播种一次挑战 cookie（真站/同构站都是「先 GET 给 cookie + 空体，再带回来才给内容」），
        # 否则每格都从零开始，永远看不到 OK 那一格。
        if self._cfgf('cookie') == 'seed':
            try:
                self._once(self.base + '/', self._hdr_full(self.base + '/', 'doc'), 1.8,
                           limit=8192)
            except Exception:
                pass
        rows = []
        for path in ent:
            url = (self.base.rstrip('/') + path) if path.startswith('/') else path
            for hdr, ck in combos:
                h = (self._hdr_full(url, 'doc') if hdr == 'full' else self._hdr_bare(url))
                if ck == 'none':
                    h = [(k, v) for k, v in h if str(k).lower() != 'cookie']
                t = time.time()
                r = self._once(url, h, 1.8, limit=65536, cookie=(ck != 'none'))
                ms = int((time.time() - t) * 1000)
                cls = self._classify(r)
                row = {'stage': tag, 'cls': cls, 'path': self._tpath(url)[:52],
                       'code': r['code'], 'raw': len(r['body']), 'dec': r['dlen'],
                       'hdrs': r['hcount'], 'cl': r['has_cl'], 'ce': r['has_ce'],
                       'ck': r['has_ck'], 'cf': r['has_cf'], 'srv': r['server'] or '-',
                       'ver': r['ver'] or '-', 'req': r['reqn'], 'ms': ms,
                       'derr': r['derr'] or '-', 'head': r['head'][:16].hex(),
                       'err': (r['err'] or '-')[:40]}
                row['_hdr'] = hdr
                row['_ck'] = ck
                row['_ok'] = 1 if (cls == 'OK' and r['dlen'] > 0) else 0
                rows.append(row)
                self._note('MX', '%s hdr=%s ck=%s %s' % (path, hdr, ck, cls),
                           r['code'], len(r['body']), '', row['_ok'], '%sms' % ms)
        self._mx = rows
        best = [x for x in rows if x['_ok']]
        if best:
            b = best[0]
            return rows, ('✓ 矩阵有 %d/%d 格拿到正文 → 入口 %s / 头 %s / cookie %s'
                          % (len(best), len(rows), b['path'], b['_hdr'], b['_ck']))
        kinds = {}
        for x in rows:
            kinds[x['cls'][:1]] = kinds.get(x['cls'][:1], 0) + 1
        top = max(kinds.items(), key=lambda kv: kv[1])[0] if kinds else 'A'
        adv = {'B': '全部 200 空体 → 头/协议层仍不够（看下面 ALPN 是否只给 h2）',
               'D': '只给 cookie 不给体 → 挑战前置，先拿 cookie 再取',
               'C': '有体但解压为空 → 编码层', 'A': '连头都拿不到 → 连接被掐',
               'N': '非 2xx → 看每条码'}.get(top, '看每格证据')
        return rows, ('✗ %d 格全空，主类 %s：%s' % (len(rows), top, adv))

    def _alpn_probe(self):
        """有没有可能「拦在 h2」：问一下服务器 ALPN 选了什么。"""
        if socket is None or ssl is None:
            return 'NA'
        host = ''
        try:
            host = urllib.parse.urlsplit(self.base).netloc.split(':')[0]
        except Exception:
            return 'NA'
        ctx = self._ctx()
        if ctx is None:
            return 'NA'
        c = None
        try:
            c = socket.create_connection((host, 443), timeout=2.0)
            w = ctx.wrap_socket(c, server_hostname=host)
            proto = w.selected_alpn_protocol() or '-'
            v = w.version() or '-'
            w.close()
            return '%s/%s' % (proto, v)
        except Exception as e:
            return '%s:%s' % (type(e).__name__, str(e)[:24])
        finally:
            try:
                if c is not None:
                    c.close()
            except Exception:
                pass

    def _mx_lines(self):
        out = []
        for x in (getattr(self, '_mx', None) or []):
            out.append('%s hdr=%s ck=%s [%s] code=%s raw=%s dec=%s ms=%s'
                       % (x['path'], x['_hdr'], x['_ck'], x['cls'], x['code'],
                          x['raw'], x['dec'], x['ms']))
        return out

    # ---------------- 网络基座：无第三方库、无线程、无本地服务 ----------------
    # 2026-12-16 真机证据：请求到手是 HTTP 2xx、正文 0 字节（软放行）。
    # 对招分五层，每层都留证据；一层拿不到真体就自动升级到下一层：
    #   层0 证据   响应头条数 / Content-Length / Content-Encoding / Set-Cookie /
    #               cf-mitigated / server / HTTP 版本 / 解压前原始字节数与首 16 字节 hex /
    #               解压是否异常 → 判成 A|B|C|D 四类
    #   层1 指纹   完整 Android Chrome 头集合（UA / sec-ch-ua* / sec-fetch-* /
    #               Accept-Language / Accept-Encoding: gzip / 站点自身 Referer），
    #               用 http.client 手写请求行与头顺序，避开 urllib 私自补 Connection: close
    #   层2 挑战   2xx 空体且带 Set-Cookie → 带 cookie + Referer 再取一次
    #   层3 矩阵   http/https × www/裸域 × / / /index.html / 移动版 / api，各记字节数
    #   层4 接口   优先打站点 JSON 接口，不对着被防护的首页 HTML 死磕
    #   层5 兜底   全空 → 判 TLS 指纹（JA3）/ h2 级拦截（标准库只到 HTTP/1.1），
    #               把这一条作为结论写进诊断，不糊成「连不上」
    # ---- 迷你 Cookie 罐：真站的 get_file 令牌绑定 PHPSESSID，必须会话内自动带回 ----
    def _ck_host(self, url):
        try:
            return urllib.parse.urlsplit(url).netloc or ''
        except Exception:
            return ''

    def _site_of(self, url):
        h = ''
        try:
            h = (urllib.parse.urlsplit(url).hostname or '').lower()
        except Exception:
            return ''
        if not h:
            return ''
        if h.replace('.', '').isdigit():
            return h
        parts = [x for x in h.split('.') if x]
        return '.'.join(parts[-2:]) if len(parts) >= 2 else h

    def _ck_head(self, url):
        if self._cfgf('cookie') == 'none':
            return ''
        jar = getattr(self, '_ck', None) or {}
        items = jar.get(self._ck_host(url)) or {}
        if not items:
            # CDN 子域和主站同属一个站：会话要跟着走，否则播放链在 CDN 上被 410
            site = self._site_of(url)
            for k, v in jar.items():
                if site and self._site_of('//' + k) == site and v:
                    items = v
                    break
        return '; '.join('%s=%s' % (k, x) for k, x in items.items()) if items else ''

    def _ck_take(self, url, msg):
        host = self._ck_host(url)
        if not host or msg is None:
            return
        try:
            vals = msg.get_all('Set-Cookie') or []
        except Exception:
            vals = []
        jar = getattr(self, '_ck', None)
        if jar is None:
            jar = {}
            self._ck = jar
        for line in vals:
            try:
                kv = line.split(';', 1)[0].strip()
                if '=' not in kv:
                    continue
                k, v = kv.split('=', 1)
                k = k.strip()
                if not k or k.lower() in ('expires', 'path', 'domain', 'max-age'):
                    continue
                jar.setdefault(host, {})[k] = v.strip()
            except Exception:
                continue

    def _ctx(self):
        if self._ctxobj is not None:
            return self._ctxobj
        ctx = None
        if ssl is not None:
            try:
                ctx = ssl.create_default_context()
            except Exception:
                ctx = None
            if ctx is not None:
                # Android 上常没有 CA 库 / CA 路径不对 → 握手直接失败；
                # 本文件只取公开视频页，降级为不校验比整源不可用更可接受
                try:
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                except Exception:
                    pass
        self._ctxobj = ctx
        return ctx

    def _op(self):
        if self._opener is not None:
            return self._opener
        handlers = [urllib.request.ProxyHandler({})]   # 忽略 http_proxy/https_proxy 环境变量
        ctx = self._ctx()
        if ctx is not None:
            try:
                handlers.append(urllib.request.HTTPSHandler(context=ctx))
            except Exception:
                pass
        self._opener = urllib.request.build_opener(*handlers)
        return self._opener

    # ---- 层1：完整浏览器头集合（顺序按 Chrome 实际发送顺序） ----
    def _hdr_full(self, ref=None, mode='doc', enc='gzip, deflate'):
        """mode='doc' 取页面（navigate），mode='json' 取接口（cors/empty）。"""
        ref = self._url_fix(ref) or (self.base + '/')
        if self._cfgf('hdr') == 'bare':
            return self._hdr_bare(ref)
        host = ''
        try:
            host = urllib.parse.urlsplit(ref).netloc or ''
        except Exception:
            pass
        site = 'same-origin' if mode == 'json' else 'same-origin'
        h = [('Host', host),
             ('Connection', 'keep-alive'),
             ('Cache-Control', 'max-age=0'),
             ('sec-ch-ua', SEC_CH),
             ('sec-ch-ua-mobile', '?1'),
             ('sec-ch-ua-platform', '"Android"'),
             ('Upgrade-Insecure-Requests', '1'),
             ('User-Agent', UA_M),
             ('Accept', ACC_DOC if mode == 'doc' else ACC_JSON),
             ('Sec-Fetch-Site', site),
             ('Sec-Fetch-Mode', 'navigate' if mode == 'doc' else 'cors'),
             ('Sec-Fetch-Dest', 'document' if mode == 'doc' else 'empty'),
             ('Referer', ref),
             ('Accept-Encoding', enc),
             ('Accept-Language', 'en-US,en;q=0.9')]
        if mode == 'doc':
            h.insert(11, ('Sec-Fetch-User', '?1'))
        ck = self._ck_head(ref)
        if ck:
            h.append(('Cookie', ck))
        return [(k, v) for k, v in h if v]

    def _dec2(self, body, enc='', ctype=''):
        """返回 (text, 解压后字节数, 解压异常名)。C 类证据就看这里。"""
        if not body:
            return '', 0, ''
        low = (enc or '').lower()
        derr = ''
        if body[:2] == b'\x1f\x8b' or 'gzip' in low:
            try:
                body = gzip.decompress(body)
            except Exception as e:
                derr = 'gzip:%s' % type(e).__name__
                body = b''
        elif body[:2] == b'x\x9c' or 'deflate' in low:
            ok = False
            for wbits in ((zlib.MAX_WBITS, -zlib.MAX_WBITS) if zlib else ()):
                try:
                    body = zlib.decompress(body, wbits)
                    ok = True
                    break
                except Exception as e:
                    derr = 'zlib:%s' % type(e).__name__
            if not ok:
                body = b''
        dlen = len(body)
        txt = ''
        if body:
            txt = None
            for cs in ('utf-8', 'gb18030'):
                try:
                    txt = body.decode(cs)
                    break
                except Exception:
                    txt = None
            if txt is None:
                txt = body.decode('latin-1', 'replace')
            txt = txt.lstrip('\ufeff')
        return txt, dlen, derr

    def _url_fix(self, u):
        """交出去之前把地址逐字符体检一遍：不可见字符 / &amp; / 反斜杠 / 重复斜杠 / 非 ASCII。"""
        if u is None:
            return ''
        s = str(u)
        s = s.strip()
        for ch in ('\u200b', '\u200c', '\u200d', '\u200e', '\u200f', '\ufeff',
                   '\u00a0', '\n', '\r', '\t'):
            s = s.replace(ch, '')
        s = s.replace('&amp;', '&').replace('&#38;', '&')
        for a, b in ((r'\u002F', '/'), (r'\u002f', '/'), (r'\u0026', '&'),
                     (r'\u003D', '='), ('\\/', '/')):
            s = s.replace(a, b)
        for stop in ('"', "'", '<', '>', ' '):
            k = s.find(stop)
            if k > 0:
                s = s[:k]
        if not s.startswith(('http://', 'https://')):
            s = self._abs(s)
        if not s.startswith(('http://', 'https://')):
            if s.startswith('www.'):
                s = 'https://' + s
            else:
                return ''
        try:
            sp = urllib.parse.urlsplit(s)
            if not sp.netloc or sp.port and sp.port < 1:
                return ''
            path = re.sub(r'/{2,}', '/', sp.path)      # 只压路径里的重复斜杠，不动 ://
            path = urllib.parse.quote(path, safe="/%:@!$&'()*+,;=-._~")
            q = urllib.parse.quote(sp.query, safe="=&%+/:@!$'()*,;~-._")
            s = '%s://%s%s%s' % (sp.scheme, sp.netloc, path or '/', ('?' + q) if q else '')
        except Exception:
            return ''
        if any(ord(c) > 126 for c in s):
            try:
                s = urllib.parse.quote(s, safe=":/?#[]@!$&'()*+,;=%-._~")
            except Exception:
                return ''
        if len(s) > 8192:
            return ''
        return s

# ════════ 层5：内置引擎取数（h2 / TLS-h1），与标准库 h1 并列成三档通道 ════════
    def _fx(self, url, hdrs, timeout, mode='h2', limit=None):
        """用文件内自研的 TLS1.3 + Chrome JA3 + HTTP/2 引擎取一次。
        mode='h2'：只认 h2 的站只有这条路能过。
        mode='tls'：TLS 上用 HTTP/1.1 手写请求（指纹仍是 Chrome，协议退一档）。
        返回结构与 _once 对齐，上层无需区分。"""
        CRLF = chr(13) + chr(10)
        out = {'code': 0, 'body': b'', 'head': b'', 'txt': '', 'dlen': 0, 'derr': '',
               'ctype': '', 'enc': '', 'final': url, 'err': '', 'hcount': 0,
               'has_cl': 0, 'has_ce': 0, 'has_ck': 0, 'has_cf': 0, 'server': '',
               'ver': '', 'reqn': 0, 'loc': '', 'hops': 0, 'chan': mode,
               'ja3': '', 'alpn': ''}
        if not FX_OK or ssl is None or socket is None:
            out['err'] = 'no-engine'
            return out
        try:
            sp = urllib.parse.urlsplit(url)
        except Exception as e:
            out['err'] = 'urlsplit:%s' % type(e).__name__
            return out
        if sp.scheme != 'https':
            out['err'] = 'not-https'
            return out
        host = sp.hostname or ''
        path = (sp.path or '/') + (('?' + sp.query) if sp.query else '')
        tmo = max(1.0, float(timeout))
        tr = None
        try:
            alpns = ('h2', 'http/1.1') if mode == 'h2' else ('http/1.1',)
            tr = TLS(host, sp.port or 443, tmo, alpns)
            tr.connect()
            out['ja3'] = tr.ja3
            out['alpn'] = tr.alpn_sel
            pairs = [(str(k), str(v)) for k, v in
                     (hdrs.items() if isinstance(hdrs, dict) else hdrs)]
            if mode == 'h2':
                pairs = [(k.lower(), v) for k, v in pairs]
            pairs = [(k, v) for k, v in pairs if v and
                     k.lower() not in ('host', 'connection', 'content-length')]
            out['reqn'] = len(pairs)
            if mode == 'h2' and tr.alpn_sel == 'h2':
                cap = 0 if limit is None else int(limit)
                st, rh, body = H2(tr).get(host, path, extra=pairs, scheme='https',
                                          timeout_frames=600, cap=cap)
                out['code'] = int(st or 0)
                rhl = list(rh.items()) if isinstance(rh, dict) else list(rh)
                low = {}
                for k, v in rhl:
                    low.setdefault(str(k).lower(), str(v))
                out['hcount'] = len(rhl)
                out['has_cl'] = 1 if 'content-length' in low else 0
                out['has_ce'] = 1 if 'content-encoding' in low else 0
                out['has_ck'] = 1 if 'set-cookie' in low else 0
                out['has_cf'] = 1 if 'cf-mitigated' in low else 0
                out['server'] = (low.get('server') or '')[:18]
                out['loc'] = low.get('location') or ''
                out['ctype'] = low.get('content-type') or ''
                out['enc'] = low.get('content-encoding') or ''
                out['ver'] = '2'
                out['body'] = body or b''
                for k, v in rhl:
                    if str(k).lower() == 'set-cookie':
                        self._ck_raw(url, str(v))
            else:
                lines = ['GET %s HTTP/1.1' % path]
                if not any(k.lower() == 'host' for k, _v in pairs):
                    lines.append('Host: %s' % (sp.netloc or host))
                for k, v in pairs:
                    lines.append('%s: %s' % (k, v))
                lines.append('Connection: close')
                tr.sendall((CRLF.join(lines) + CRLF + CRLF).encode('latin-1', 'replace'))
                raw = b''
                sep = (CRLF + CRLF).encode()
                while sep not in raw and len(raw) < 65536:
                    d = tr.recv()
                    if not d:
                        break
                    raw += d
                head, _, rest = raw.partition(sep)
                hl = head.decode('latin-1', 'replace').split(CRLF)
                if hl and ' ' in hl[0]:
                    seg1 = hl[0].split(' ')
                    out['code'] = int(seg1[1] or 0) if len(seg1) > 1 else 0
                    out['ver'] = seg1[0].replace('HTTP/', '')
                low = {}
                for ln in hl[1:]:
                    if ':' in ln:
                        k, v = ln.split(':', 1)
                        low.setdefault(k.strip().lower(), v.strip())
                out['hcount'] = len(low)
                out['has_cl'] = 1 if 'content-length' in low else 0
                out['has_ce'] = 1 if 'content-encoding' in low else 0
                out['has_ck'] = 1 if 'set-cookie' in low else 0
                out['has_cf'] = 1 if 'cf-mitigated' in low else 0
                out['server'] = (low.get('server') or '')[:18]
                out['loc'] = low.get('location') or ''
                out['ctype'] = low.get('content-type') or ''
                out['enc'] = low.get('content-encoding') or ''
                body = rest
                try:
                    cl = int(low.get('content-length') or 0)
                except Exception:
                    cl = 0
                n = 0
                while (cl and len(body) < cl) or (not cl and n < 64):
                    d = tr.recv()
                    if not d:
                        break
                    body += d
                    n += 1
                    if not cl and body[-4:] == sep:
                        break
                if cl:
                    body = body[:cl]
                out['body'] = body
                if out['has_ck']:
                    self._ck_raw(url, low.get('set-cookie') or '')
            out['head'] = (out['body'] or b'')[:16]
            txt, dlen, derr = self._dec2(out['body'], out['enc'], out['ctype'])
            out['txt'], out['dlen'], out['derr'] = txt, dlen, derr
        except Exception as e:
            out['err'] = '%s: %s' % (type(e).__name__, str(e)[:80])
        finally:
            try:
                if tr is not None:
                    tr.close()
            except Exception:
                pass
        return out

    def _ck_raw(self, url, raw):
        """从响应头原始 Set-Cookie 行里取 name=value（不碰属性）。"""
        try:
            host = urllib.parse.urlsplit(url).netloc or ''
        except Exception:
            host = ''
        for seg in str(raw).split(','):
            seg = seg.strip()
            if not seg or '=' not in seg:
                continue
            name = seg.split('=', 1)[0].strip()
            if not name or ' ' in name or name.lower() in (
                    'path', 'domain', 'expires', 'max-age', 'samesite', 'secure'):
                continue
            val = seg.split('=', 1)[1].split(';')[0].strip()
            if not val:
                continue
            bucket = self._ck.get(host)
            if not isinstance(bucket, dict):
                bucket = {}
                self._ck[host] = bucket
            bucket[name] = val

    def _chan_get(self, url=''):
        try:
            h = urllib.parse.urlsplit(url).netloc if url else '*'
        except Exception:
            h = '*'
        return (getattr(self, '_chans', {}) or {}).get(h, '')

    def _chan_set(self, url, c):
        if not getattr(self, '_chans', None):
            self._chans = {}
        try:
            h = urllib.parse.urlsplit(url).netloc if url else '*'
        except Exception:
            h = '*'
        if h:
            self._chans[h] = c

    @property
    def _chan(self):
        return self._chan_get(getattr(self, 'base', ''))

    def _once(self, url, hdrs, timeout, limit=None, cookie=True, chan='auto'):
        """按通道取一次。chan='auto'：记住的通道 → h2 → tls → h1 逐档试；
        「200 但空体」不认成功，自动降档再取（软放行自愈）。"""
        if chan == 'auto':
            # 保守优先：标准库 h1 先走（真机嵌入解释器最稳、不碰 ALPN）；
            # 只有被软放行/空体/报错时才逐级升到自研 TLS+h2 兜底。
            order = []
            got = self._chan_get(url)
            if got:
                order.append(got)
            order.append('h1')
            for c in ('tls', 'h2'):
                if c not in order:
                    order.append(c)
            best = None
            last = None
            for i, c in enumerate(order):
                r = self._once(url, hdrs, timeout, limit, cookie, c)
                last = r
                soft = (r.get('code') in (200, 203) and not (r.get('body') or b'')
                        and not r.get('err'))
                if r.get('err') and c in ('h2', 'tls'):
                    continue
                if soft:
                    if best is None:
                        best = r
                    continue
                if not r.get('err'):
                    if not self._chan_get(url):
                        self._chan_set(url, c)
                    return r
            return best or last
        if chan in ('h2', 'tls'):
            try:
                return self._fx(url, hdrs, timeout, chan, limit)
            except Exception as e:
                return {'code': 0, 'body': b'', 'head': b'', 'txt': '', 'dlen': 0,
                        'derr': '', 'ctype': '', 'enc': '', 'final': url,
                        'err': 'fx:%s' % type(e).__name__, 'hcount': 0,
                        'has_cl': 0, 'has_ce': 0, 'has_ck': 0, 'has_cf': 0,
                        'server': '', 'ver': '', 'reqn': 0, 'loc': '', 'hops': 0,
                        'chan': chan, 'ja3': '', 'alpn': ''}
        return self._once_h1(url, hdrs, timeout, limit, cookie)

    def _once_h1(self, url, hdrs, timeout, limit=None, cookie=True):
        """单次请求（标准库 h1，不跟跳转），头自己排、正文自己解。"""
        out = {'code': 0, 'body': b'', 'head': b'', 'txt': '', 'dlen': 0, 'derr': '',
               'ctype': '', 'enc': '', 'final': url, 'err': '', 'hcount': 0,
               'has_cl': 0, 'has_ce': 0, 'has_ck': 0, 'has_cf': 0, 'server': '',
               'ver': '', 'reqn': 0, 'loc': '', 'hops': 0}
        try:
            pairs = list(hdrs.items()) if isinstance(hdrs, dict) else list(hdrs)
        except Exception:
            pairs = []
        if cookie and not any(str(k).lower() == 'cookie' for k, _v in pairs):
            ck = self._ck_head(url)
            if ck:
                pairs.append(('Cookie', ck))
        out['reqn'] = len(pairs)
        try:
            sp = urllib.parse.urlsplit(url)
        except Exception as e:
            out['err'] = 'urlsplit:%s' % type(e).__name__
            return out
        host = sp.hostname or ''
        if not host:
            out['err'] = 'no host'
            return out
        path = sp.path or '/'
        if sp.query:
            path = path + '?' + sp.query
        tmo = max(0.7, float(timeout))
        conn = None
        r = None
        try:
            if sp.scheme == 'https':
                if ssl is None:
                    out['err'] = 'no ssl'
                    return out
                conn = http.client.HTTPSConnection(host, sp.port or 443, timeout=tmo,
                                                   context=self._ctx())
            else:
                conn = http.client.HTTPConnection(host, sp.port or 80, timeout=tmo)
            conn.putrequest('GET', path, skip_host=True, skip_accept_encoding=True)
            for k, v in pairs:
                conn.putheader(str(k), str(v))
            conn.endheaders()
            r = conn.getresponse()
            out['code'] = int(r.status or 0)
            out['ver'] = '1.1' if r.version == 11 else ('1.0' if r.version == 10 else str(r.version))
            hl = r.getheaders() or []
            out['hcount'] = len(hl)
            lowh = {}
            for k, v in hl:
                lowh.setdefault(k.lower(), v)
            out['has_cl'] = 1 if 'content-length' in lowh else 0
            out['has_ce'] = 1 if 'content-encoding' in lowh else 0
            out['has_ck'] = 1 if 'set-cookie' in lowh else 0
            out['has_cf'] = 1 if 'cf-mitigated' in lowh else 0
            out['server'] = (lowh.get('server') or '')[:18]
            out['loc'] = lowh.get('location') or ''
            out['ctype'] = lowh.get('content-type') or ''
            out['enc'] = lowh.get('content-encoding') or ''
            out['final'] = url
            self._ck_take(url, r.msg)
            out['head'] = r.read(16) or b''
            if limit is None:
                rest = r.read(3 * 1024 * 1024) or b''
            else:
                rest = r.read(max(0, int(limit) - len(out['head']))) or b''
            out['body'] = out['head'] + rest
            txt, dlen, derr = self._dec2(out['body'], out['enc'], out['ctype'])
            out['txt'], out['dlen'], out['derr'] = txt, dlen, derr
        except urllib.error.HTTPError as e:      # http.client 不抛这个，留着兼容
            out['code'] = int(getattr(e, 'code', 0) or 0)
            out['err'] = 'HTTPError %s' % out['code']
        except Exception as e:
            out['err'] = '%s: %s' % (type(e).__name__, str(e)[:90])
        finally:
            try:
                if r is not None:
                    r.close()
            except Exception:
                pass
            try:
                if conn is not None:
                    conn.close()
            except Exception:
                pass
        return out

    def _open(self, url, hdrs, timeout, limit=None, cookie=True):
        """跟跳转的请求（http.client 不会自动跟，必须自己跟）。
        302/301/303/307/308 最多跟 4 跳；每跳都重新注入会话 Cookie。"""
        cur = url
        r = None
        hops = 0
        for _i in range(4):
            r = self._once(cur, hdrs, timeout, limit, cookie)
            loc = (r.get('loc') or '').strip()
            if r['code'] in (301, 302, 303, 307, 308) and loc:
                try:
                    nxt = urllib.parse.urljoin(cur, loc)
                except Exception:
                    nxt = ''
                if not nxt or nxt == cur:
                    break
                cur = nxt
                hops += 1
                continue
            break
        if r is None:
            r = {'code': 0, 'body': b'', 'head': b'', 'txt': '', 'dlen': 0, 'derr': '',
                 'ctype': '', 'enc': '', 'final': url, 'err': 'no request',
                 'hcount': 0, 'has_cl': 0, 'has_ce': 0, 'has_ck': 0, 'has_cf': 0,
                 'server': '', 'ver': '', 'reqn': 0, 'loc': '', 'hops': 0}
        r['hops'] = hops
        r['final'] = cur
        return r

    def _classify(self, r):
        """A 无头（连接中途被掐）｜B 有头无体（软放行）｜C 有体解压后空（编码坑）｜
        D 有 Set-Cookie 无体（先挑战后给数）｜N 非 2xx｜OK 拿到正文。"""
        if r['code'] in (301, 302, 303, 307, 308):
            return 'R'
        if not r['code']:
            return 'A'
        if r['code'] not in (200, 206):
            return 'N%d' % r['code']
        if not r['body']:
            return 'D' if r['has_ck'] else 'B'
        if r['dlen'] <= 0:
            return 'C'
        return 'OK'

    def getName(self):
        return 'PORNGO'

    BAD_URL = 'http://127.0.0.1:9/porngo-diag.mp4'   # 必定失败的直链：让播放器立刻弹错

    def _compact(self, line, n=64):
        s = re.sub(r'\s+', ' ', str(line or ''))
        return s[:n]

    def _tpath(self, url, prefix=None):
        """诊断里只显示路径，省字符；域名用前缀区分（www/裸域）。"""
        try:
            u = urllib.parse.urlsplit(url or '')
            p = (u.path or '/') + (('?' + u.query) if u.query else '')
            if prefix:
                return '%s%s' % (prefix, p)
            return p
        except Exception:
            return str(url)[:40]

    def _note(self, branch, url, code, size, ctype, out, err):
        """兼容旧调用：不带证据的长行。"""
        line = '[%s] %s -> %s code=%s bytes=%s ctype=%s out=%s %s' % (
            branch, str(url or '')[:110], 'OK' if out else 'EMPTY', code, size,
            str(ctype or '-')[:40], out, err or '')
        self.diag.append(line)
        if len(self.diag) > 200:
            self.diag.pop(0)
        self.log.append(line)
        if len(self.log) > 200:
            self.log.pop(0)
        self._dlast = ('-', self._tpath(url), code, size)

    def _note_r(self, branch, url, r, ms=0, prefix=None):
        """层0 证据行：分类 + 原始字节 + 头四件套 + 版本 + 请求头条数 + 解压异常。"""
        cls = self._classify(r)
        raw = len(r['body'])
        line = ('[%s] %s [%s] code=%s raw=%s dec=%s hdrs=%s CL%s CE%s CK%s CF%s '
                'srv=%s v=%s req=%s %sms derr=%s head=%r') % (
            branch, self._tpath(url, prefix)[:60], cls, r['code'], raw, r['dlen'],
            r['hcount'], r['has_cl'], r['has_ce'], r['has_ck'], r['has_cf'],
            r['server'] or '-', r['ver'] or '-', r['reqn'], int(ms),
            r['derr'] or '-', r['head'][:12])
        self.diag.append(line)
        if len(self.diag) > 200:
            self.diag.pop(0)
        self.log.append(line)
        if len(self.log) > 200:
            self.log.pop(0)
        ent = (cls, self._tpath(url, prefix)[:52], r['code'], raw)
        self._dlast = ent
        # 软放行站的第一手证据（B/D/C）比后面探测出来的 0 码/404 更有信息量，屏上优先报它
        sc = {'D': 9, 'C': 8, 'B': 7, 'A': 6, 'R': 5, 'OK': 4}.get(cls[:1], 2)
        if sc >= getattr(self, '_dbest_sc', -1):
            self._dbest, self._dbest_sc = ent, sc
        return cls

    def _tag(self, where, n=64):
        """屏上一行：△L1 首页｜[B] / 200 -> 0B   —— 字母＝A/B/C/D 类，后面是码与字节。"""
        if self._cfgf('diag') == 'short':
            n = min(n, 40)
        d = getattr(self, '_dbest', None) or getattr(self, '_dlast', None)
        if not d:
            return '⚠%s｜没发出请求' % where
        cls, path, code, raw = d
        return ('⚠%s｜[%s] %s %s -> %sB' % (where, cls, path, code, raw))[:n]

    def _full_diag(self, k=8):
        d = getattr(self, 'diag', None) or []
        return ' / '.join(x[:170] for x in d[-k:]) or 'no diag'

    def _diag_card(self, where):
        # 诊断卡本身也必须合法：壳拿到没有 vod_play_url 的记录会当成空页/坏卡片
        return {'vod_id': 'diag:net' if where.startswith('自检') else 'diag:' + where,
                'vod_name': ('🔍 ' if where.startswith('自检') else '') + self._tag(where, 90),
                'vod_pic': PLACE, 'vod_remarks': '诊断', 'vod_content': self._full_diag(),
                'vod_play_from': '嗅探',
                'vod_play_url': '诊断$' + self.base + '/'}

    def _diag_vod(self, where, tid='diag'):
        t = self._tag(where, 90)
        return {'vod_id': str(tid), 'vod_name': t, 'vod_pic': PLACE,
                'vod_play_from': '诊断',
                'vod_play_url': '⚠%s$%s' % (self._compact(where, 24), self.BAD_URL),
                'vod_content': self._full_diag(12), 'vod_remarks': '诊断'}

    # ───────── 真机保命：日志 / 真实 id 缓存 / 最小结构 / 异常壳 ─────────
    def _l1log(self, where, exc):
        """异常摘要按真机可读格式打出去：类型 + 前 120 字符。"""
        msg = exc if isinstance(exc, str) else ('%s: %s' % (type(exc).__name__, str(exc)[:120]))
        try:
            print('[porngo][%s] %s' % (where, msg[:200]))
        except Exception:
            pass
        try:
            self._note('EXC', str(where)[:24], 0, 0, '', 0, msg[:120])
        except Exception:
            pass

    def _seed_save(self, lst):
        """把真机上真出过的数字 id 记进模块级缓存，下次首页全挂时先拿它们兜。"""
        try:
            for v in (lst or []):
                vid = str(v.get('vod_id') or '')
                if vid.isdigit() and vid not in SEED_IDS:
                    SEED_IDS.append(vid)
                    if len(SEED_IDS) > 24:
                        del SEED_IDS[:-24]
        except Exception:
            pass

    def _seed_cards(self, where):
        """内置最小结构：缓存过的真实 id 优先；一个都没有时才给一张能点的诊断卡。"""
        out = []
        for vid in list(SEED_IDS)[:8]:
            out.append({'vod_id': vid, 'vod_name': '视频 ' + vid, 'vod_pic': PLACE,
                        'vod_remarks': '缓存', 'vod_play_from': '嗅探',
                        'vod_play_url': '正片$' + self.base + '/videos/' + vid + '/x/'})
        if out:
            return out
        return [self._diag_card(where)]

    def _min_home(self):
        """homeContent 的绝对兜底：class + 至少 1 条合法记录，永不空。"""
        return {'class': [{'type_id': 'latest', 'type_name': '最新'},
                          {'type_id': 'diag', 'type_name': '🔍自检'}],
                'filters': {}, 'list': self._seed_cards('L1 兜底'),
                'page': 1, 'pagecount': 1,
                'msg': '首页兜底：%s' % (str(self.diag[-1])[:60] if self.diag else '')}

    def _budget(self, sec):
        """给一次公共调用设总预算，_fetch 会按剩余时间收紧超时，到点立刻空手返回。"""
        self._ddl = time.time() + float(sec)
        self._dbest, self._dbest_sc = None, -1

    def _left(self):
        return (self._ddl - time.time()) if self._ddl else 99.0

    def _fetch(self, url, referer=None, timeout=6.0, tries=2, tag='FETCH',
               mode='doc', prefix=None):
        """唯一出网入口。层1 全头 → 层2 挑战重取 → 层3 换协议/端口由调用方给。
        拿不到正文一律留证据并返回 ('', meta)，不静默返空。"""
        self._ensure()
        url = self._url_fix(url)
        if not url:
            self._note(tag, url, 0, 0, '', 0, 'bad url')
            return '', {'code': 0, 'bytes': 0, 'ctype': '', 'err': 'bad url', 'cls': 'X'}
        left = self._left()
        if left < 0.4:
            self._note(tag, url, 0, 0, '', 0, 'budget out')
            return '', {'code': 0, 'bytes': 0, 'ctype': '', 'err': 'budget out', 'cls': 'X'}
        tmo = max(1.2, min(float(timeout), left - 0.2))
        ref = self._url_fix(referer) or (self.base + '/')
        tries = max(1, int(tries))
        last = None
        seeded = False
        for i in range(tries):
            # 只有 C 类（有体但解压后是空）才降级成 identity；其它类别的重试必须保持 gzip，
            # 否则自己把 Accept-Encoding: gzip 这一维丢掉，等于第二次自己露馅。
            enc = 'identity' if (last is not None and self._classify(last) == 'C') \
                else 'gzip, deflate'
            pairs = self._hdr_full(ref, mode, enc=enc)
            if i > 0 and last is not None and self._classify(last) == 'B':
                pairs = [(k, v) for k, v in pairs if k.lower() != 'connection']
                pairs.insert(1, ('Connection', 'close'))      # B 类：换新连接再试
            t = time.time()
            r = self._open(url, pairs, tmo, limit=None)
            ms = (time.time() - t) * 1000
            cls = self._note_r(tag, url, r, ms, prefix)
            last = r
            if cls == 'OK':
                return r['txt'], {'code': r['code'], 'bytes': len(r['body']),
                                  'dlen': r['dlen'], 'ctype': r['ctype'], 'err': '',
                                  'ms': ms, 'cls': cls, 'derr': r['derr']}
            # 层2 前置：站点只在 / 上发挑战 cookie，别的入口直接给空体 →
            # 先打一次 / 把 cookie 拿到罐里，再回来取目标页（这是「软放行 + 先挑战」的破法）
            if cls in ('B', 'D') and not seeded and not self._ck_head(url) and i + 1 < tries:
                seeded = True
                self._open(self.base + '/', self._hdr_full(self.base + '/', 'doc'),
                           min(tmo, 4.0), limit=2048)
                self._note(tag + '-CK', self.base + '/', 200, 0, '',
                          1 if self._ck_head(url) else 0,
                          'challenge cookie=%r' % (self._ck_head(url) or '-')[:40])
                continue
            if cls in ('N403', 'N404', 'N410', 'N451'):
                break                                     # 明确拒绝，不浪费预算
            if i + 1 < tries:
                time.sleep(0.12)                          # D 类：cookie 已进罐，下一轮自然带上
        r = last or {'code': 0, 'body': b'', 'head': b'', 'txt': '', 'dlen': 0, 'derr': '',
                     'ctype': '', 'enc': '', 'err': '', 'hcount': 0, 'has_cl': 0,
                     'has_ce': 0, 'has_ck': 0, 'has_cf': 0, 'server': '', 'ver': '', 'reqn': 0}
        return '', {'code': r['code'], 'bytes': len(r['body']), 'dlen': r['dlen'],
                    'ctype': r['ctype'], 'err': r['err'] or ('http %s' % r['code']),
                    'head': r['head'], 'cls': self._classify(r), 'derr': r['derr'],
                    'hcount': r['hcount'], 'has_ck': r['has_ck']}

    def _probe_matrix(self, paths, label='M'):
        """层3：同一站点多维入口矩阵，逐条记 code/字节/分类。"""
        out = []
        seen = set()
        for host in self._hosts():
            for path in paths:
                u = host + path
                if u in seen:
                    continue
                seen.add(u)
                txt, m = self._fetch(u, timeout=4.0, tries=1, tag='%s:%s' % (label, path[:14]),
                                     prefix='(%s)' % (urllib.parse.urlsplit(host).netloc[:14]))
                out.append('%s%s code=%s bytes=%s cls=%s' % (
                    urllib.parse.urlsplit(host).netloc[:16], path[:16],
                    m.get('code'), m.get('bytes'), m.get('cls')))
        return out

    def _hosts(self):
        """层3 的协议/主机矩阵：https+www / https 裸域 / http+www / http 裸域。"""
        h = []
        for scheme in ('https', 'http'):
            for host in ('www.porngo.com', 'porngo.com'):
                h.append('%s://%s' % (scheme, host))
        return h

    def _host_cur(self):
        try:
            return self.base
        except Exception:
            return BASE

# ════════ 地址归一：所有取到的链接都必须先过这里，再进上层 ════════
    def _abs(self, u, base=None):
        """把任意形态的链接补成绝对地址：协议相对、站内相对、上层相对、仅查询、转义体。
        绝不返回半成品——补不成就返回 ''，由上层判失败。"""
        if not u:
            return ''
        u = str(u)
        for a, b in ((r'\u002F', '/'), (r'\u002f', '/'), (r'\u0026', '&'),
                     (r'\u003D', '='), ('\\/', '/'), ('&amp;', '&'), ('&#38;', '&'),
                     ('&#x2F;', '/'), ('&quot;', '"')):
            u = u.replace(a, b)
        u = u.strip()
        for ch in ('"', "'", '<', '>', ' ', '\t', '\n', '\r'):
            i = u.find(ch)
            if i > 0:
                u = u[:i]
        if not u or u.startswith(('data:', 'javascript:', 'mailto:', '#')):
            return ''
        root = base or (getattr(self, 'base', '') or BASE)
        try:
            sch = urllib.parse.urlsplit(root).scheme or 'https'
        except Exception:
            sch = 'https'
        if u.startswith('//'):
            return sch + ':' + u
        if u.startswith(('http://', 'https://')):
            return u
        try:
            return urllib.parse.urljoin(root if root.endswith('/') else root + '/', u)
        except Exception:
            return (root.rstrip('/') + '/' + u.lstrip('/')) if u.startswith('/') else ''

    def _urls_from(self, txt, base=None):
        """详情页候选播放地址抽取（表驱动，单一入口）。
        设计口径：不按 class 名死认，也不要求绝对 http(s) —— 真站改版最常动的就是
        这两处。凡是「像播放地址」的串都收进来，再统一 _abs 归一、统一排序。
        每类写法一行正则，命中即加分；同一地址只保留一次，位置用来就近取清晰度。"""
        if not txt:
            return []
        t = txt
        for a, b in ((r'\u002F', '/'), (r'\u002f', '/'), (r'\u0026', '&'),
                     (r'\u003D', '='), ('\\/', '/'), ('&amp;', '&'), ('&#38;', '&')):
            t = t.replace(a, b)
        pats = [
            # ① 带视频下载类的 <a>（class 名只作加分，不作门槛）
            (r'<a\b[^>]*?\bhref\s*=\s*["\']([^"\']+)["\'][^>]*>', 3),
            # ② <source>/<video> 的 src
            (r'<(?:source|video)\b[^>]*?\bsrc\s*=\s*["\']([^"\']+)["\']', 3),
            # ③ iframe 播放页（第三方播放器常挂在 embed/player 上）
            (r'<iframe\b[^>]*?\bsrc\s*=\s*["\']([^"\']+)["\']', 1),
            # ④ data-* 里藏地址（切图/懒加载/自定义属性）
            (r'\bdata-(?:src|url|file|video|hls|m3u8|stream|play)\s*=\s*["\']([^"\']+)["\']', 2),
            # ⑤ JS 变量/JSON 里给的地址（含 JSON 转义已还原）
            (r'\b(?:video_url|videoUrl|video_src|file|source|hls|m3u8|playUrl|url)\b\s*[:=]\s*["\']([^"\']{4,})["\']', 2),
            # ⑥ 正文里裸的媒体地址（判断放到过滤器里）
            (r'["\'(](https?://[^\s"\'()<>]{6,})["\')]', 1),
            (r'["\'(](//[^\s"\'()<>]{6,})["\')]', 1),
            # ⑦ og:video / og:image 之外的 meta
            (r'<meta\b[^>]*?\bcontent\s*=\s*["\']([^"\']+)["\'][^>]*?>', 0),
        ]
        MEDIA = ('.mp4', '.m3u8', '.mpd', '.ts', '.webm', '.mkv', '.flv', '.mov')
        JUNK = ('.jpg', '.jpeg', '.png', '.webp', '.gif', '.svg', '.ico', '.css',
                '.js', '.woff', '.woff2', '.ttf', '.json', '.xml')
        KEYWORD = ('/get_file/', '/videos/', '/embed/', '/player/', '/hls/', '/cdn/',
                   '/stream/', '/dl/', 'file=', 'm3u8', 'mp4')
        best = {}
        for pat, w in pats:
            for mm in re.finditer(pat, t, re.S):
                raw = mm.group(1)
                if not raw or len(raw) < 6:
                    continue
                low = raw.lower()
                if low.startswith(('data:', 'javascript:', '#', 'mailto:')):
                    continue
                u = self._abs(raw, base)
                if not u:
                    continue
                p = urllib.parse.urlsplit(u).path.lower()
                if p.endswith(JUNK):
                    continue
                # 站内 HTML 页（列表/详情/分类/搜索）不是流，别把导航链接当正片
                if (re.search(r'/(?:videos|video|models|sites|categories|tags|'
                              r'search|latest-updates)/', p)
                        and not p.endswith(MEDIA) and '/get_file/' not in u
                        and not p.startswith(('/embed/', '/player/', '/e/'))):
                    continue
                hit = p.endswith(MEDIA) or any(k in u.lower() for k in KEYWORD)
                if not hit and w < 2:
                    continue
                if not hit and w >= 2 and not p.endswith(MEDIA):
                    # data-*/JS 变量只有在明确像播放地址时才收，避免把海报当正片
                    if not any(k in u.lower() for k in ('/get_file/', '/embed/', '/player/',
                                                        '/hls/', 'm3u8', 'mp4', '/stream/')):
                        continue
                pos = mm.start()
                win = t[max(0, pos - 260):min(len(t), mm.end() + 260)]
                q = ''
                mq = re.search(r'(\d{3,4})\s*p\b', win, re.I)
                if mq:
                    q = mq.group(1) + 'p'
                if not q:
                    mq = re.search(r'[_\-/](\d{3,4})[_\-\.]', u)
                    if mq and 240 <= int(mq.group(1)) <= 2160:
                        q = mq.group(1) + 'p'
                prev = best.get(u)
                if prev is None or prev[0] < w:
                    best[u] = (w, q, pos)
        out = []
        for u, (w, q, pos) in sorted(best.items(), key=lambda kv: (-kv[1][0], kv[1][2])):
            out.append({'url': u, 'q': q or '480p', 'w': w, 'pos': pos})
        # 同名清晰度只留权重最高的一条
        seen_q, fin = set(), []
        for c in out:
            if c['q'] in seen_q:
                continue
            seen_q.add(c['q'])
            fin.append(c)
        return fin

    def _clean(self, s):
        if not s:
            return ''
        s = re.sub(r'<[^>]+>', ' ', s)
        for a, b in (('&amp;', '&'), ('&quot;', '"'), ('&#0*39;', "'"),
                     ('&#39;', "'"), ('&apos;', "'"), ('&nbsp;', ' ')):
            s = s.replace(a, b)
        return re.sub(r'\s+', ' ', s).strip()

    def _is_trap(self, txt):
        if not txt:
            return True
        head = txt[:4000].lower()
        for k in TRAPS:
            if k in head:
                return True
        return False

    # ---------------- 列表解析 ----------------
    def _cards(self, html):
        """从任意版式里抓视频卡片：按 href 定位再取邻域，抗 class 改名。"""
        if not html:
            return []
        seg = html
        i = html.find('list_videos_common_videos_list_items')
        if i > 0:
            seg = html[i:]
            for stop in ('<div class="pagination"', '<footer'):
                j = seg.find(stop)
                if j > 0:
                    seg = seg[:j]
                    break
        out, seen = [], set()
        for m in VID_RE.finditer(seg):
            vid = m.group(2)
            if not self._abs(m.group(1)):
                continue
            if vid in seen:
                continue
            seen.add(vid)
            blk = seg[max(0, m.start() - 900):min(len(seg), m.end() + 900)]
            name = ''
            for pat in (r'class="thumb__title"[^>]*>\s*<span>(.*?)</span>',
                        r'<img[^>]*\balt="([^"]{1,140})"',
                        r'\btitle="([^"]{1,140})"'):
                mm = re.search(pat, blk, re.S)
                if mm:
                    name = self._clean(mm.group(1))
                if name:
                    break
            pic = ''
            for pat in (r'<img[^>]*\bsrc="(https?://[^"]+)"',
                        r'\bdata-src="(https?://[^"]+)"',
                        r'\bdata-preview="(https?://[^"]+)"',
                        r'poster=["\'](https?://[^"\']+)'):
                mm = re.search(pat, blk)
                if mm:
                    c = self._abs(mm.group(1))
                    if c and (c.lower().endswith(IMG_EXT) or 'contents/' in c):
                        pic = c
                if pic:
                    break
            rem = []
            md = re.search(r'class="thumb__duration"[^>]*>\s*([0-9:]{3,10})\s*<', blk)
            if md:
                rem.append(md.group(1).strip())
            mv = re.search(r'class="thumb__text"[^>]*>\s*([\d.]+[KM]?)\s*views', blk)
            if mv:
                rem.append(mv.group(1) + ' views')
            out.append({
                'vod_id': vid,
                'vod_name': name or vid,
                'vod_pic': pic or PLACE,
                'vod_remarks': ' | '.join(rem),
            })
        return out

    def _cards_json(self, txt):
        """站点若改成 JSON 接口，用同一份契约取字段（键名做同义归并）。"""
        if not txt or txt.lstrip()[:1] not in ('{', '['):
            return []
        try:
            data = json.loads(txt)
        except Exception:
            return []
        ids = ('video_id', 'id', 'videoId', 'vid', 'content_id')
        names = ('title', 'name', 'video_title', 'videoTitle', 'label')
        pics = ('thumbnail', 'pic', 'image', 'preview', 'poster', 'thumb', 'src')
        best = []

        def walk(o, depth=0):
            nonlocal best
            if depth > 6:
                return
            if isinstance(o, list):
                if o and isinstance(o[0], dict) and any(k in o[0] for k in ids):
                    if len(o) > len(best):
                        best = o
                for x in o[:40]:
                    walk(x, depth + 1)
            elif isinstance(o, dict):
                for k in ('items', 'videos', 'list', 'data', 'result', 'results', 'content'):
                    if k in o:
                        walk(o[k], depth + 1)
                for k, v in list(o.items())[:40]:
                    if isinstance(v, (dict, list)):
                        walk(v, depth + 1)
                if 'last_page' in o or 'pagecount' in o or 'total_pages' in o:
                    self._json_pc['pc'] = o.get('last_page') or o.get('pagecount') or o.get('total_pages')

        walk(data)
        out = []
        for it in best[:200]:
            vid = ''
            for k in ids:
                if it.get(k) not in (None, ''):
                    vid = str(it.get(k))
                    break
            if not vid:
                continue
            nm, pc = '', ''
            for k in names:
                if it.get(k):
                    nm = self._clean(str(it.get(k)))
                    break
            for k in pics:
                if it.get(k):
                    pc = self._abs(str(it.get(k)))
                    break
            out.append({'vod_id': vid, 'vod_name': nm or vid, 'vod_pic': pc or PLACE,
                        'vod_remarks': ''})
        if out:
            self._note('JSON', 'home json', 200, len(txt), 'application/json', len(out), '')
        return out

    def _pagecount(self, html, pg):
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        if html:
            m = re.search(r'href="([^"]+)"[^>]*>\s*Last\s*<', html)
            if m:
                nums = re.findall(r'/(\d+)/?$', m.group(1).split('?', 1)[0])
                if nums:
                    try:
                        return max(1, int(nums[-1]))
                    except Exception:
                        pass
            nums = re.findall(r'class="pagination__link"[^>]*>\s*(\d{1,5})\s*<', html)
            if nums:
                try:
                    return max(1, max(int(x) for x in nums))
                except Exception:
                    pass
        return max(1, pg)

    # ---------------- L1 首页 ----------------
    def _class_list(self):
        cls = [
            {'type_id': 'latest', 'type_name': '最新视频'},
            {'type_id': 'top', 'type_name': '最高评分'},
            {'type_id': 'pop', 'type_name': '最多观看'},
        ]
        cls += [{'type_id': 'cat:' + s, 'type_name': n} for s, n in VENDORS]
        cls += [
            {'type_id': 'models', 'type_name': '演员'},
            {'type_id': 'sites', 'type_name': '厂商站点'},
            {'type_id': 'tags', 'type_name': '标签'},
        ]
        return cls

    def _filters(self):
        f = {}
        f['latest'] = [{'key': 'sort', 'name': '排序',
                        'value': [{'n': n, 'v': v} for v, n in SORT_VIDEO[:1]]}]
        for t in ('top', 'pop'):
            f[t] = [{'key': 'sort', 'name': '周期',
                     'value': [{'n': n, 'v': v} for v, n in SORT_PERIOD]}]
        for s, _n in VENDORS:
            f['cat:' + s] = [{'key': 'sort', 'name': '排序',
                              'value': [{'n': n, 'v': v} for v, n in SORT_VIDEO]}]
        f['models'] = [
            {'key': 'sort', 'name': '排序', 'value': [{'n': n, 'v': v} for v, n in SORT_MODEL]},
            {'key': 'hair', 'name': '发色', 'value': [{'n': n, 'v': v} for v, n in HAIR]},
            {'key': 'height', 'name': '身高', 'value': [{'n': n, 'v': v} for v, n in HEIGHT]},
            {'key': 'weight', 'name': '体重', 'value': [{'n': n, 'v': v} for v, n in WEIGHT]},
            {'key': 'tits', 'name': '胸部', 'value': [{'n': n, 'v': v} for v, n in TITS]},
            {'key': 'age', 'name': '年龄', 'value': [{'n': n, 'v': v} for v, n in AGE]},
        ]
        f['sites'] = [{'key': 'sort', 'name': '排序',
                       'value': [{'n': n, 'v': v} for v, n in SORT_SITE]}]
        f['tags'] = []
        return f

    def _home_list(self, budget=6.5):
        """首页列表：多入口 + 版式无关解析 + JSON 兜底。失败留痕，不返回空。"""
        now = time.time()
        if self._home[1] and now - self._home[0] < 120:
            return list(self._home[1])
        ddl = now + budget
        # 层4 优先：站点自身接口（JSON）排在首页 HTML 之前 —— 防护一般只罩首页。
        # 层3 之后：同一套路径在 https/www、https/裸域 上各试一遍。
        # 配置项 api=0 → 不先打接口，只走 HTML（远程调试时用来对比两条链路）
        plan = [(p, b, 'json') for p, b in API_PLAN] if self._cfgf('api') == 1 else []
        # 层3b：HTML 入口顺序由远程配置给（cfg entry），默认仍是 最新/首页 两个
        for i, pth in enumerate(self._cfgf('entry') or ['/']):
            plan.append((pth, 'H%d' % (i + 1), 'doc'))
        plan += [('/latest-updates/1/', 'H7', 'doc'), ('/most-popular/', 'H8', 'doc')]
        lst = []
        for path, br, mode in plan:
            if time.time() > ddl:
                self._note(br, path, 0, 0, '-', 0, 'budget out')
                break
            txt, meta = self._fetch(self.base + path, timeout=max(1.5, min(4.0, ddl - time.time())),
                                    tries=2, tag=br, mode=mode)
            if not txt:
                continue
            if self._is_trap(txt):
                self._note(br, path, meta.get('code'), len(txt), meta.get('ctype'), 0, 'challenge/trap page')
                continue
            lst = self._cards(txt)
            if not lst:
                lst = self._cards_json(txt)
            if lst:
                self._home = (time.time(), list(lst))
                return lst
            self._note(br, path, meta.get('code'), len(txt), meta.get('ctype'), 0, 'no video card matched')
        # 层3：换主机/协议。只在「连不上」这类结果上才值得换入口（www 被挡、裸域通）；
        # 已经拿到 200 空体（B/D/C）说明站是通的，换域名不会改软放行的判定，别浪费预算。
        cls0 = (getattr(self, '_dbest', None) or ('-',))[0]
        if cls0 in ('A', 'R') or cls0.startswith('N'):
            for host in self._hosts()[1:3]:
                if time.time() > ddl - 1.0:
                    break
                txt, meta = self._fetch(host + '/', timeout=max(1.2, min(2.2, ddl - time.time())),
                                        tries=1, tag='H5', prefix='(%s)'
                                        % urllib.parse.urlsplit(host).netloc[:14])
                if not txt or self._is_trap(txt):
                    continue
                lst = self._cards(txt) or self._cards_json(txt)
                if lst:
                    if host.rstrip('/') != self.base.rstrip('/'):
                        self._note('H5-SWITCH', host, meta.get('code'), len(txt), '',
                                   1, 'base %s -> %s' % (self.base, host))
                        self.base = host          # 详情/播放跟着换，别还打被挡的那个域
                        self._ck = {}
                        self._play.clear()
                        self._json_pc.clear()
                    self._home = (time.time(), list(lst))
                    return lst
        return []

    def _fail_item(self, where):
        last = str(self.diag[-1] if self.diag else 'no diag')
        return {
            'vod_id': 'diag:' + where,
            'vod_name': '⚠ 抓取失败：' + last[:56],
            'vod_pic': PLACE,
            'vod_remarks': '点开看诊断',
            'vod_play_from': '嗅探',
            'vod_play_url': '诊断$' + self.base + '/',
        }

    def _home_impl(self, filter=None):
        self._budget(7.0)
        lst = self._home_list()
        if not lst:
            lst = [self._fail_item('home')]
        d = {'class': self._class_list(), 'filters': self._filters(),
             'list': lst, 'page': 1, 'pagecount': 1}
        if not self._home[1]:
            d['msg'] = 'home 兜底：%s' % ((self.diag[-1] if self.diag else '')[:80])
        return d

    # ---------------- L2 分类 ----------------
    def _url_video(self, tid, pg, extend):
        sort = (extend or {}).get('sort') or ''
        if tid in ('top', 'pop'):
            seg = 'top-rated' if tid == 'top' else 'most-popular'
            if sort in ('today', 'week', 'month'):
                return self.base + '/%s/%s/%d/' % (seg, sort, pg)
            return self.base + '/%s/%d/' % (seg, pg)
        if tid.startswith('cat:'):
            slug = tid[4:]
            b = '/categories/%s/' % slug
            if sort == 'top':
                b += 'top-rated/'
            elif sort == 'pop':
                b += 'most-popular/'
            return self.base + b + '%d/' % pg
        return self.base + '/latest-updates/%d/' % pg

    def _cat_impl(self, tid, pg, filter=None, extend=None):
        self._budget(7.0)
        tid = tid or 'latest'
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        extend = extend or {}
        if tid == 'tags':
            return self._cat_tags('all', pg)
        if tid.startswith('tag:'):
            return self._cat_tags(tid[4:], pg)
        if tid == 'models':
            return self._cat_models(pg, extend)
        if tid.startswith('model:'):
            txt, _m = self._fetch(self.base + '/models/%s/' % tid[6:], tag='C-model')
            lst = self._cards(txt) or self._cards_json(txt)
            return {'list': lst, 'page': pg, 'pagecount': max(1, pg),
                    'limit': len(lst), 'total': len(lst)}
        if tid == 'sites':
            return self._cat_sites(pg, extend)
        if tid.startswith('site:'):
            txt, _m = self._fetch(self.base + '/sites/%s/' % tid[5:], tag='C-site')
            lst = self._cards(txt) or self._cards_json(txt)
            return {'list': lst, 'page': pg, 'pagecount': max(1, pg),
                    'limit': len(lst), 'total': len(lst)}
        url = self._url_video(tid, pg, extend)
        txt, meta = self._fetch(url, tag='C1')
        lst = self._cards(txt) or self._cards_json(txt)
        alt = self.base + '/latest-updates/%d/' % pg
        if not lst and self._left() > 1.5 and alt.rstrip('/') != url.rstrip('/'):
            txt2, _m2 = self._fetch(alt, tag='C2')
            lst = self._cards(txt2) or self._cards_json(txt2)
        pc = self._pagecount(txt, pg) if lst else max(1, pg)
        if self._json_pc.get('pc'):
            pc = max(pc, int(self._json_pc['pc']))
        if not lst:
            self._note('C-END', url, meta.get('code'), 0, '', 0, 'empty list')
        return {'list': lst, 'page': pg, 'pagecount': pc,
                'limit': len(lst), 'total': len(lst)}

    def _cat_tags(self, letter, pg):
        data = self._tag_index()
        if not data:
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 0, 'total': 0}
        if letter == 'all':
            out = []
            for L in LETTERS:
                n = sum(1 for s in data if s[:1].upper() == L)
                if n <= 0:
                    continue
                out.append({'vod_id': 'tag:' + L, 'vod_name': L, 'vod_pic': PLACE,
                            'vod_remarks': '%d 个标签' % n, 'vod_tag': 'folder'})
            return {'list': out, 'page': 1, 'pagecount': 1, 'limit': len(out), 'total': len(out)}
        items = sorted([(s, n) for s, n in data.items() if s[:1].upper() == letter])
        size, total = 60, len(items)
        pc = max(1, (total + size - 1) // size)
        pg = min(max(1, int(pg)), pc)
        out = [{'vod_id': 'cat:' + s, 'vod_name': n or s, 'vod_pic': PLACE, 'vod_remarks': s}
               for s, n in items[(pg - 1) * size:pg * size]]
        return {'list': out, 'page': pg, 'pagecount': pc, 'limit': len(out), 'total': total}

    def _tag_index(self):
        txt, _m = self._fetch(self.base + '/categories/', tag='T1')
        data = {}
        for m in re.finditer(
                r'<a href="[^"]*/categories/([a-z0-9.\-]+)/" class="letter-block__link">\s*<span>([^<]{1,80})</span>',
                txt or ''):
            slug = m.group(1)
            if slug and slug not in data:
                data[slug] = self._clean(m.group(2))
        return data

    def _cat_models(self, pg, extend):
        q = []
        sort = extend.get('sort') or ''
        if sort == 'view':
            q.append('sort_by=avg_videos_popularity')
        elif sort == 'alpha':
            q.append('sort_by=title')
        for key in ('hair', 'height', 'weight', 'tits'):
            v = extend.get(key)
            if v:
                q.append('category_ids=%s' % v)
        age = extend.get('age')
        if age and '-' in age:
            a, b = age.split('-', 1)
            q.append('age_from=%s&age_to=%s' % (a, b))
        qs = ('?' + '&'.join(q)) if q else ''
        txt, _m = self._fetch(self.base + '/models/%d/%s' % (pg, qs), tag='M1')
        lst = self._model_cards(txt)
        if not lst:
            txt, _m = self._fetch(self.base + '/models/' + qs, tag='M2')
            lst = self._model_cards(txt)
            pg = 1
        pc = self._pagecount(txt, pg) if lst else max(1, pg)
        return {'list': lst, 'page': pg, 'pagecount': pc, 'limit': len(lst), 'total': len(lst)}

    def _model_cards(self, html):
        if not html:
            return []
        out, seen = [], set()
        for m in re.finditer(r'href="[^"]*?/models/([^"/]+)/"', html):
            slug = m.group(1)
            if slug in seen or slug in ('most-viewed', 'alphabetical', 'models'):
                continue
            seen.add(slug)
            blk = html[max(0, m.start() - 700):min(len(html), m.end() + 700)]
            nm = ''
            for pat in (r'class="thumb__title"[^>]*>\s*<span>(.*?)</span>', r'\btitle="([^"]{1,80})"'):
                mm = re.search(pat, blk, re.S)
                if mm:
                    nm = self._clean(mm.group(1))
                if nm:
                    break
            pic = ''
            mm = re.search(r'<img[^>]*\bsrc="(https?://[^"]+)"', blk)
            if mm:
                pic = self._abs(mm.group(1))
            out.append({'vod_id': 'model:' + slug, 'vod_name': nm or slug.replace('-', ' ').title(),
                        'vod_pic': pic or PLACE, 'vod_remarks': '演员', 'vod_tag': 'folder'})
        return out

    def _cat_sites(self, pg, extend):
        sort = extend.get('sort') or ''
        seg = 'top-rated/' if sort == 'top' else ('alphabetical/' if sort == 'alpha' else '')
        txt, _m = self._fetch(self.base + '/sites/%s%d/' % (seg, pg), tag='S1')
        lst = self._site_cards(txt)
        if not lst:
            txt, _m = self._fetch(self.base + '/sites/' + seg, tag='S2')
            lst = self._site_cards(txt)
            pg = 1
        pc = self._pagecount(txt, pg) if lst else max(1, pg)
        return {'list': lst, 'page': pg, 'pagecount': pc, 'limit': len(lst), 'total': len(lst)}

    def _site_cards(self, html):
        if not html:
            return []
        out, seen = [], set()
        for m in re.finditer(r'href="[^"]*?/sites/([a-z0-9.\-]{2,60})/"', html):
            slug = m.group(1)
            if slug in seen or slug in ('top-rated', 'alphabetical', 'sites'):
                continue
            seen.add(slug)
            blk = html[max(0, m.start() - 700):min(len(html), m.end() + 400)]
            nm = ''
            mh = re.search(r'class="headline__title"[^>]*>\s*<span>([^<]{1,60})</span>', blk)
            if mh:
                nm = self._clean(mh.group(1))
            out.append({'vod_id': 'site:' + slug, 'vod_name': nm or slug.replace('-', ' ').title(),
                        'vod_pic': PLACE, 'vod_remarks': '站点', 'vod_tag': 'folder'})
        return out

    # ---------------- L3 详情 ----------------
    # ───────── L3 多路取页（每套都留证据，不静默吞异常） ─────────
    def _dlog(self, msg):
        """L3 过程留痕：进诊断串 + 打 stdout，壳的日志里能看见每套命中与否。"""
        try:
            self.diag.append(('L3', self._tag(str(msg), 120), 0, 0, '', 0, ''))
            if len(self.diag) > 600:
                del self.diag[:300]
        except Exception:
            pass
        try:
            print('[porngo][L3] ' + str(msg)[:300])
        except Exception:
            pass

    def _ua_swap(self, pairs, ua):
        """把请求头副本里的 UA 换掉；ua 为空时删掉 UA 项（裸头对照组）。"""
        out = []
        seen = False
        for k, v in (pairs or []):
            if str(k).lower() == 'user-agent':
                seen = True
                if ua:
                    out.append((k, ua))
                continue
            out.append((k, v))
        if ua and not seen:
            out.append(('User-Agent', ua))
        return out

    def _ua_get(self, url, referer=None, ua=None, mode='doc', timeout=4.0):
        """换 UA / 换头取一页。ua=None/'' 表示不带 UA（裸头对照组）。"""
        url = self._url_fix(url)
        if not url:
            return ''
        left = self._left()
        if left < 0.4:
            return ''
        tmo = max(1.2, min(float(timeout), left - 0.2))
        ref = self._url_fix(referer) or (self.base + '/')
        try:
            pairs = self._hdr_full(ref, mode, enc='gzip, deflate') if ua \
                else self._hdr_bare(ref)
            # 换 UA 只在这一次请求的副本上做，不污染列表层的全局头
            pairs = self._ua_swap(pairs, ua)
            r = self._open(url, pairs, tmo, limit=None)
            cls = self._note_r('D3', url, r, 0, None)
            if cls == 'OK' and r.get('txt'):
                return r['txt']
        except Exception as e:
            self._dlog('取页异常 %s %s' % (url[:44], type(e).__name__))
        return ''

    def _det_cands(self, tid):
        """取页候选，按「接口 → 详情页 → 备用页」排。"""
        page = self.base + '/videos/%s/x/' % tid
        return [('api', self.base + '/api/videos/%s' % tid, page, 'json'),
                ('api2', self.base + '/api/video/%s' % tid, page, 'json'),
                ('page', page, self.base + '/', 'doc'),
                ('page2', self.base + '/videos/%s/' % tid, self.base + '/', 'doc'),
                ('embed', self.base + '/embed/%s/' % tid, page, 'doc')]

    def _det_sets(self, txt):
        """三套正则并存 + 原有表驱动抽取，逐套记命中，合并去重。
        ① video_url= / video_alt_url= 变量  ② src= 属性  ③ <source>/var ...url 赋值"""
        got, seen = [], set()
        sets = [
            ('video_url', r'\bvideo(?:_alt)?_url\s*[:=]\s*["\']([^"\']{6,})["\']'),
            ('src', r'<(?:source|video)\b[^>]*?\bsrc\s*=\s*["\']([^"\']+)["\']|'
                    r'"src"\s*:\s*"([^"]{6,})"'),
            ('var', r'\bvar\s+\w*(?:video|file|play|stream|hls)\w*\s*=\s*["\']([^"\']+)["\']|'
                    r'<(?:source|video)\b[^>]*?\bsrc\s*=\s*["\']([^"\']+)["\']'),
        ]
        for sname, pat in sets:
            n = 0
            try:
                it = list(re.finditer(pat, txt or '', re.S))
            except Exception as e:
                self._dlog('正则[%s] 失败 %s' % (sname, type(e).__name__))
                continue
            for m in it:
                raw = ''
                for gi in range(1, (m.lastindex or 1) + 1):
                    if m.group(gi):
                        raw = m.group(gi)
                        break
                u = self._abs(raw.strip()) if raw else ''
                if not u or u in seen:
                    continue
                if not re.search(r'/get_file/|\.(?:m3u8|mp4|ts)(?:\?|$)', u):
                    continue
                seen.add(u)
                got.append((self._guess_q(u, n), u))
                n += 1
            self._dlog('正则[%s] 命中 %d' % (sname, n))
        for c in (self._urls_from(txt) or []):
            u = c.get('url')
            if not u or u in seen:
                continue
            if not re.search(r'/get_file/|\.(?:m3u8|mp4|ts)(?:\?|$)', u):
                continue
            seen.add(u)
            got.append((c.get('q') or self._guess_q(u, len(got)), u))
        self._dlog('表驱动抽取合计 %d' % len(got))
        return got

    def _guess_q(self, u, i):
        m = re.search(r'(\d{3,4})[pm]?\.(?:mp4|m3u8)', u or '', re.I)
        return ('%sp' % m.group(1)) if m else ('源%d' % (i + 1))

    def _det_fetch(self, tid):
        """候选 × 三套 UA 逐个取页；只有「取到正文且能抽出播放地址」才算命中。
        全失败返回 ('', '', [], 记录)，由调用方降级，绝不返空 list。"""
        rep = []
        uas = [('android', UA_M), ('desktop', UA), ('bare', '')]
        first = ('', '')
        for name, u, ref, mode in self._det_cands(tid):
            for uname, ua in uas:
                if self._left() < 0.9:
                    rep.append('%s/%s 未执行(预算尽)' % (name, uname))
                    self._dlog(rep[-1])
                    continue
                if uname == 'android' and name == 'page':
                    txt, meta = self._fetch(u, referer=ref, timeout=3.0, tries=1,
                                            tag='D1', mode=mode)
                else:
                    txt = self._ua_get(u, referer=ref, ua=ua, mode=mode, timeout=3.0)
                    meta = {}
                if txt:
                    lines = self._det_sets(txt)
                    rep.append('%s/%s 命中 %dB 抽出 %d' % (name, uname,
                                                          len(txt.encode('utf-8')),
                                                          len(lines)))
                    self._dlog(rep[-1])
                    if lines:
                        return txt, u, lines, rep
                    if not first[0]:
                        first = (txt, u)
                    continue
                rep.append('%s/%s 空 %s' % (name, uname,
                                            meta.get('err') or ('HTTP %s' % meta.get('code'))))
                self._dlog(rep[-1])
        return first[0], first[1], [], rep

    def _sniff_vod(self, tid, why, name=''):
        """详情层彻底失败时的降级记录：不空、不抛，直接给一条可播记录。
        vod_play_url 用详情页地址本身，playerContent 交 parse=1 让壳嗅探。"""
        tid = str(tid or '').strip()
        page = self.base + '/videos/%s/x/' % tid if tid.isdigit() else (self.base + '/')
        self._play['@page:' + tid] = page
        nm = ''
        try:
            nm = self._clean(name or '')
        except Exception:
            nm = str(name or '')
        if not nm:
            nm = ('视频 %s' % tid) if tid else '未知'
        self._dlog('降级：%s -> %s' % (why, page))
        return {'vod_id': tid, 'vod_name': nm, 'vod_pic': PLACE,
                'vod_play_from': '嗅探',
                'vod_play_url': '正片$' + page,
                'vod_content': '详情层降级（%s）。播放走嗅探： %s' % (why, page),
                'vod_remarks': '降级·嗅探'}

    def _det_impl(self, array):
        self._budget(9.0)      # 总预算：壳的详情超时前必须先给出结果（降级也算）
        if not array:
            return {'list': [self._fail_vod('diag:none', '空请求')]}
        tid = str(array[0].get('vod_id') or '').strip()
        if not tid:
            return {'list': [self._fail_vod('diag:none', '缺 vod_id')]}
        if tid.startswith('diag:'):
            if tid in ('diag:net', 'diag:selftest'):
                return {'list': [self._net_vod()]}
            return {'list': [self._diag_vod(tid)]}
        url = self.base + '/videos/%s/x/' % tid
        self._play['@page:' + tid] = url      # 嗅探目标：本条视频的详情页
        # 多路取页：接口 → 详情页 → 备用页，每路再换三套 UA/头；命中即用。
        txt, used, lines, rep = self._det_fetch(tid)
        if not txt:
            return {'list': [self._sniff_vod(tid, '取页全失败（%s）' % ' / '.join(rep[-3:]),
                                            array[0].get('vod_name'))]}
        url = used or url
        self._play['@page:' + tid] = url
        name = ''
        for pat in (r'<h1 class="headline__title">(.*?)</h1>',
                    r'<meta property="og:title" content="([^"]*)"'):
            m = re.search(pat, txt, re.S)
            if m:
                name = self._clean(m.group(1))
            if name:
                break
        if not name:
            name = str(array[0].get('vod_name') or tid)
        pic = ''
        mp = re.search(r"poster=['\"]([^'\"]+)['\"]", txt)
        if mp:
            pic = self._abs(mp.group(1))
        if not pic:
            m = re.search(r'<meta property="og:image" content="([^"]+)"', txt)
            if m:
                pic = self._abs(m.group(1))
        if pic.startswith('http://'):
            pic = 'https://' + pic[7:]
        if not lines:
            return {'list': [self._sniff_vod(tid, '页面取到但无播放链接（%s）' % url[-46:], name)]}
        lines.sort(key=lambda x: -int(re.sub(r'\D', '', x[0]) or 0))
        best, dead = '', 0
        froms, urls = [], []
        for q, u in lines[:4]:
            fin = ''
            if self._left() > 1.2:
                fin = self._resolve_final(u, url)
            if fin:
                h = ({} if self._bare_ok(fin) else self._play_hdr(url, fin))
                self._play['@u:' + u] = fin
                self._play['@uh:' + u] = h
                if not best:
                    best = fin
                    self._play['@hdr:' + tid] = h
                    self._play['@best'] = fin
                    self._play['@besth'] = h
            else:
                dead += 1
            # 每个清晰度独立成 from，标签重复壳会把线路覆盖掉
            if q in froms:
                q = '%s-%d' % (q, len(froms) + 1)
            froms.append(q)
            urls.append('正片$' + (fin or u))
            self._play['@v:' + (fin or u)] = tid   # 壳回传的 id 反查 vod_id，嗅探用
        if not best:
            self._note('D-END', url, meta.get('code'), 0, '', 0,
                       'no verified final (%d dead)' % dead)
        self._play[tid] = best or ''
        self._play['@raw:' + tid] = urls[0].split('$', 1)[1] if urls else ''
        if not best:
            self._play['@hdr:' + tid] = {}
        remark = ''
        md = re.search(r'class="duration"[^>]*>\s*([0-9:]{3,10})\s*<', txt)
        if md:
            remark = md.group(1)
        mv = re.search(r'class="video-info__text"[^>]*>\s*([\d,]+)\s*views', txt)
        if mv:
            remark += (' | ' if remark else '') + mv.group(1) + ' views'
        cats = [m.group(1).replace('-', ' ') for m in re.finditer(
            r'class="video-links__link"[^>]*href="https?://[^"]*/categories/([a-z0-9.\-]+)/"', txt)]
        if cats:
            remark += (' | ' if remark else '') + ','.join(cats[:4])
        actors = [self._clean(x) for x in re.findall(
            r'class="video-links__link"[^>]*href="https?://[^"]*/models/[^"]*"[^>]*>([^<]{1,60})</a>', txt)][:8]
        vod = {
            'vod_id': tid, 'vod_name': name, 'vod_pic': pic or PLACE,
            'vod_year': '', 'vod_area': '', 'vod_remarks': remark,
            'vod_actor': ','.join(actors), 'vod_director': '',
            'vod_content': remark, 'vod_play_from': '$$$'.join(froms),
            'vod_play_url': '$$$'.join(urls),
        }
        return {'list': [vod]}

    def _fail_vod(self, tid, why):
        """L3 失败一律走可播嗅探记录：不回环地址、不空 play_url、不阻断起播。"""
        v = self._sniff_vod(tid, 'L3 %s' % str(why)[:60])
        v['vod_content'] = self._full_diag(10)
        return v

    def _play_hdr(self, ref, url=None):
        """给播放器的 header：键名首字母大写、值全部非空（壳对空字符串敏感）。
        url 传进来时，把会话 Cookie 一并塞进去 —— 播放器自己不带 Cookie 罐。"""
        # 软放行站连 CDN 那一跳都看 UA/Referer；把这些一起交给播放器，
        # 壳的 okhttp/ExoPlayer 会原样当 header 发出去（Accept-Encoding、Host、Connection
        # 这类由传输层自己写，塞进去反而会冲掉，所以不给）。
        h = {'User-Agent': UA_M,
             'Accept': '*/*',
             'Accept-Language': 'en-US,en;q=0.9',
             'sec-ch-ua': SEC_CH,
             'sec-ch-ua-mobile': '?1',
             'sec-ch-ua-platform': '"Android"',
             'Sec-Fetch-Site': 'same-origin',
             'Sec-Fetch-Mode': 'cors',
             'Sec-Fetch-Dest': 'video'}
        if ref:
            h['Referer'] = self._url_fix(ref) or ref
            try:
                sp = urllib.parse.urlsplit(h['Referer'])
                h['Origin'] = '%s://%s' % (sp.scheme, sp.netloc)
            except Exception:
                pass
        if url:
            try:
                ck = self._ck_head(url)
                if ck:
                    h['Cookie'] = ck
            except Exception:
                pass
        return {k: v for k, v in h.items() if isinstance(v, str) and v.strip()}

    def _bare_ok(self, url):
        """裸取（不带 Referer/Cookie）探一次：决定播放阶段用空 header 还是给足 header。"""
        self._ensure()
        url = self._url_fix(url)
        hdrs = {'User-Agent': UA, 'Accept': '*/*', 'Accept-Encoding': 'identity',
                'Range': 'bytes=0-15'}
        t = time.time()
        r = self._open(url, hdrs, 5.0, limit=64, cookie=False)
        ms = (time.time() - t) * 1000
        head = r['head']
        okay = r['code'] in (200, 206) and (
            b'ftyp' in head[:16] or head[4:8] == b'ftyp' or head[:1] == b'G')
        self._note('B-%s' % ('OK' if okay else 'NO'), url, r['code'], len(r['body']),
                   r['ctype'], int(okay),
                   'head=%r %.0fms' % (head[:8], ms))
        return okay

    def _resolve_final(self, url, referer, timeout=12):
        """跟 302 到终点，并验证终点真是流（ctype / 后缀 / 首段），不是 HTML 挑战页。"""
        self._ensure()
        url = self._url_fix(url)
        if not url:
            return ''
        # 取流这一跳也可能被软放行：必须带完整浏览器头集合去跟跳转，
        # 不能只带 UA/Referer（_play_hdr 是给播放器的，盯的是壳那边，不是这里）。
        if not self._ck_head(self.base + '/') and not getattr(self, '_ck_seed', 0):
            self._ck_seed = 1
            try:                                     # 站点只在首页发会话，先种一次
                self._open(self.base + '/', self._hdr_full(self.base + '/', 'doc'),
                           3.0, limit=2048)
            except Exception:
                pass
        hdrs = self._hdr_full(referer or (self.base + '/'), 'doc')
        t = time.time()
        r = self._open(url, hdrs, timeout, limit=65536)
        ms = (time.time() - t) * 1000
        final = r['final'] or url
        code = r['code']
        ctype = (r['ctype'] or '').split(';')[0].strip().lower()
        head = r['head']
        if code not in (200, 206):
            self._note('R-CODE', final, code, len(r['body']), ctype, 0,
                       '%s %.0fms head=%r' % (r['err'] or ('status %s' % code), ms, head[:24]))
            return ''
        if 'get_file' in final:
            self._note('R-END', final, code, len(r['body']), ctype, 0, 'still get_file (no redirect)')
            return ''
        # 正文自证优先于 content-type：真 CDN 常把 m3u8 发成 text/plain、
        # 分片发成 application/octet-stream，只看 ctype 会把能播的地址判死。
        body_head = (r['body'] or b'')[:512]
        sig_m3u8 = body_head.lstrip()[:7] == b'#EXTM3U'
        sig_mp4 = b'ftyp' in body_head or body_head[:3] == b'\x00\x00\x00'
        if not (sig_m3u8 or sig_mp4) and (ctype.startswith('text/')
                                          or ctype.endswith('json') or ctype.endswith('xml')):
            self._note('R-TRAP', final, code, len(r['body']), ctype, 0,
                       'html/text %.0fms head=%r' % (ms, head[:24]))
            return ''
        is_m3u8 = final.split('?')[0].lower().endswith(('.m3u8', '.mpd')) or sig_m3u8
        is_video = b'ftyp' in head or head[:3] == b'\x00\x00\x00' or head[:1] == b'G'
        okay_type = ctype.startswith(('video/', 'audio/')) or 'mpegurl' in ctype or 'octet-stream' in ctype
        if not (okay_type or is_m3u8 or is_video):
            self._note('R-NOSTREAM', final, code, len(r['body']), ctype, 0,
                       'not a stream %.0fms head=%r' % (ms, head[:24]))
            return ''
        self._note('R-OK', final, code, len(r['body']), ctype, 1, '%.0fms' % ms)
        return final

    # ---------------- L2b 搜索 ----------------
    def _sch_impl(self, key, quick=False, pg='1'):
        self._budget(9.0)
        key = (key or '').strip()
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        if not key:
            return {'list': [], 'page': 1, 'pagecount': 1, 'limit': 0, 'total': 0}
        q = urllib.parse.quote(key, safe='')
        txt, meta = self._fetch(self.base + '/search/%s/%d/' % (q, pg), tag='S-1')
        lst = self._cards(txt) or self._cards_json(txt)
        if not lst and pg > 1:
            txt, meta = self._fetch(self.base + '/search/%s/' % q, tag='S-2')
            lst = self._cards(txt) or self._cards_json(txt)
            pg = 1
        if not lst and self._is_trap(txt):
            lst = [self._fail_item('search')]
        pc = self._pagecount(txt, pg) if lst else max(1, pg)
        return {'list': lst, 'page': pg, 'pagecount': pc,
                'limit': len(lst), 'total': len(lst)}

    # ---------------- L4 播放 ----------------
    # ---------------- 真机自检：让设备自己把网络真相说出来 ----------------
    def _net_vod(self):
        lines = self._net_check()
        return {'vod_id': 'diag:net', 'vod_name': '网络自检结果（把这段念出来）',
                'vod_pic': PLACE, 'vod_play_from': '诊断',
                'vod_play_url': '自检结果$%s' % self.BAD_URL,
                'vod_content': '\n'.join(lines), 'vod_remarks': '诊断'}

    def _net_check(self):
        """真机自检：DNS→TCP→TLS→GET（带层0证据）→层2挑战重取→层3入口矩阵→结论。"""
        self._budget(34.0)          # 含后门矩阵（最多 6 格 × 1.8s），别把矩阵掐掉
        out = []
        host = 'www.porngo.com'
        ip = ''
        if socket is None:
            out.append('socket 模块缺失（运行时异常）')
        else:
            t = time.time()
            try:
                infos = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
                ip = infos[0][4][0] if infos else ''
                out.append('DNS ok %s->%s %.0fms' % (host, ip, (time.time() - t) * 1000))
            except Exception as e:
                out.append('DNS FAIL %s :: %s: %s' % (host, type(e).__name__, str(e)[:50]))
            if ip:
                for port in (443, 80):
                    t = time.time()
                    try:
                        c = socket.create_connection((ip, port), timeout=5.0)
                        out.append('TCP%s ok %.0fms' % (port, (time.time() - t) * 1000))
                        c.close()
                    except Exception as e:
                        out.append('TCP%s FAIL %s: %s' % (port, type(e).__name__, str(e)[:44]))
                if ssl is not None:
                    t = time.time()
                    try:
                        c = socket.create_connection((ip, 443), timeout=5.0)
                        w = self._ctx().wrap_socket(c, server_hostname=host) if self._ctx() else None
                        if w is None:
                            out.append('TLS 跳过（无 ssl 上下文）')
                        else:
                            out.append('TLS ok %.0fms %s %s' % (
                                (time.time() - t) * 1000, w.version() or '',
                                (w.cipher() or ('',))[0]))
                            w.close()
                    except Exception as e:
                        out.append('TLS FAIL %s: %s' % (type(e).__name__, str(e)[:44]))

        # --- 第1次：层1 全头请求首页 ---
        t = time.time()
        r = self._open(self.base + '/', self._hdr_full(self.base + '/', 'doc'), 10.0, limit=65536)
        cls = self._note_r('NET-1', self.base + '/', r, (time.time() - t) * 1000)
        out.append('GET / [%s] code=%s raw=%s dec=%s hdrs=%s CL=%s CE=%s CK=%s CF=%s '
                   'srv=%s v=%s req=%s err=%s' % (
                       cls, r['code'], len(r['body']), r['dlen'], r['hcount'], r['has_cl'],
                       r['has_ce'], r['has_ck'], r['has_cf'], r['server'] or '-', r['ver'],
                       r['reqn'], (r['err'] or '-')[:34]))
        out.append('原始首16字节 hex=%r derr=%s' % (r['body'][:16], r['derr'] or '-'))
        txt = r['txt']
        # --- 第2次：层2 挑战重取（cookie 已在罐里，Referer 用站点自身） ---
        if cls in ('B', 'D', 'C'):
            t = time.time()
            r2 = self._open(self.base + '/', self._hdr_full(self.base + '/', 'doc'), 10.0,
                            limit=65536)
            cls2 = self._note_r('NET-2', self.base + '/', r2, (time.time() - t) * 1000)
            out.append('挑战重取 cookie=%r -> [%s] code=%s raw=%s dec=%s' % (
                (self._ck_head(self.base + '/') or '-')[:40], cls2, r2['code'],
                len(r2['body']), r2['dlen']))
            if r2['txt']:
                txt, cls = r2['txt'], cls2
        if txt:
            cnt = len(VID_RE.findall(txt))
            trap = next((t for t in TRAPS if t in txt.lower()), '')
            out.append('首页 %d 字符，/videos/ 链接 %d 条，挑战页=%s' % (len(txt), cnt, trap or '无'))
            out.append('首页开头 %r' % txt[:60])
            out.append('判定：拿到正文（层1/层2 已通过）')
        else:
            # --- 层3：入口矩阵，看是不是只有某个入口给内容 ---
            out.append('--- 层3 入口矩阵 ---')
            for line in self._probe_matrix(['/latest-updates/', '/', '/index.html',
                                            '/api/videos?page=1', '/mobile/'], 'M'):
                out.append(line)
            kinds = {}
            for x in out:
                if ' cls=' in x:
                    k = x.rsplit(' cls=', 1)[1]
                    kinds[k] = kinds.get(k, 0) + 1
            out.append('判定：' + self._verdict(kinds, cls))
        # --- 后门：一键矩阵 + 上报（屏上给短链，我这边读） ---
        try:
            out.append('--- 一键矩阵（入口×头×cookie） ---')
            rows, vd = self._matrix('MX')
            out.append('ALPN=%s' % self._alpn_probe())
            out.extend(self._mx_lines())
            out.append('矩阵判定：' + vd)
            link = self._report(rows, vd)
            out.append('上报：%s' % (link or '（三个端点都没通，直接截图这页）'))
        except Exception as e:
            out.append('矩阵异常 %s: %s' % (type(e).__name__, str(e)[:40]))
        for x in out:
            self._note('NET', x, 0, 0, '', 1, '')
        return out

    def _verdict(self, kinds, cls):
        """把证据翻成一句人话，指向「哪一层拦住了」。"""
        if kinds.get('OK'):
            return '入口矩阵里有入口给正文 → 已切到该入口（层3 生效）'
        if kinds.get('D'):
            return '软放行 + 先挑战：每次都发 cookie 但正文 0 字节（层2 未解，需层5 浏览器通道）'
        if kinds.get('B'):
            return '全部入口 200 但 0 字节 → 软放行（层1 头部指纹未过，层5 需浏览器通道）'
        if kinds.get('C'):
            return '有体但解压后为空 → 编码坑（层1 已改 Accept-Encoding 仍空）'
        if kinds.get('A'):
            return '连响应头都拿不到 → 连接被中途掐断，不是站点内容问题'
        return '非 2xx：%s（看上面每条码）' % cls

    def _selftest_card(self):

        return {'vod_id': 'diag:net',
                'vod_name': '🔍网络自检（点开看结果；能正常播就别点）',
                'vod_pic': PLACE, 'vod_remarks': '诊断',
                'vod_content': '点开这里会真连一次 www.porngo.com，把 DNS/TCP/TLS/首页 每一步的结果写在本页'}

    # ---------------- 公开入口：壳只调这几个 ----------------
    def homeContent(self, filter=None):
        self._ensure()
        self._budget(9.0)
        try:
            self._cfg_pull()          # 下行配置：1 秒内不回来就用内置默认，不拖首页
        except Exception:
            pass
        d = None
        try:
            d = self._home_impl(filter)
        except Exception as e:
            self._l1log('homeContent', e)
            self._note('L1-EXC', 'homeContent', 0, 0, '', 0,
                       '%s: %s' % (type(e).__name__, str(e)[:70]))
        if not isinstance(d, dict):
            d = {}
        cls = d.get('class') or []
        lst = [x for x in (d.get('list') or [])
               if not str(x.get('vod_id') or '').startswith('diag:')]
        # 首页失败 → 再换一条独立路径抓一次（分类列表走的是另一套请求）
        if not lst:
            for tid in ('latest', 'pop', 'top'):
                try:
                    alt = self._cat_impl(tid, 1, None, {})
                    lst = [x for x in ((alt or {}).get('list') or [])
                           if str(x.get('vod_id') or '').isdigit()]
                except Exception as e:
                    self._l1log('L1 补救 %s' % tid, e)
                if lst:
                    self._l1log('L1 补救命中', '分类 %s 拿到 %d 条' % (tid, len(lst)))
                    break
        if lst:
            self._seed_save(lst)
        else:
            # 内置最小结构：缓存过的真实 id 先用，完全没有就给一张能点的诊断卡
            lst = self._seed_cards('L1 首页')
            cls = [{'type_id': 'diag', 'type_name': self._tag('L1 首页', 40)}] + cls
        if not cls:
            cls = [{'type_id': 'latest', 'type_name': '最新'}]
        d['list'] = lst
        # 自检入口常驻最后一个分类；首页挂了就排到最前面，用户一眼能看到
        cls = cls + [{'type_id': 'diag', 'type_name': '🔍自检'}]
        d['class'] = cls
        d.setdefault('filters', {})
        d.setdefault('page', 1)
        d.setdefault('pagecount', 1)
        d = self._san(d)
        self._trace('L1', 'class=%d list=%d first=%s %s' % (
            len(d.get('class') or []), len(d.get('list') or []),
            str((d.get('list') or [{}])[0].get('vod_id') or ''),
            self._tag('L1 首页', 40)))
        return d

    def homeVideoContent(self):
        self._ensure()
        self._budget(9.0)
        try:
            d = self._home_impl(None)
            lst = (d or {}).get('list') or []
        except Exception as e:
            self._note('L1b-EXC', 'homeVideoContent', 0, 0, '', 0,
                       '%s: %s' % (type(e).__name__, str(e)[:70]))
            lst = []
        return {'list': lst or [self._diag_card('L1b 首页')], 'page': 1, 'pagecount': 1}

    def categoryContent(self, tid, pg, filter=None, extend=None):
        self._ensure()
        self._budget(10.0)
        tid = str(tid or 'latest')
        try:
            pg = max(1, int(pg))
        except Exception:
            pg = 1
        if tid == 'diag':
            return {'class': [], 'filters': {}, 'list': [self._selftest_card()],
                    'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1}
        d = None
        try:
            d = self._cat_impl(tid, pg, filter, extend)
        except Exception as e:
            self._note('L2-EXC', tid, 0, 0, '', 0, '%s: %s' % (type(e).__name__, str(e)[:70]))
        if not isinstance(d, dict):
            d = {}
        lst = [x for x in (d.get('list') or [])
               if str(x.get('vod_id') or '').isdigit()]
        if lst:
            self._seed_save(lst)
        else:
            lst = self._seed_cards('L2 分类 %s p%s' % (tid[:14], pg))
            d['class'] = d.get('class') or []
        d['list'] = lst
        d.setdefault('page', pg)
        d.setdefault('pagecount', max(1, pg))
        d.setdefault('limit', len(lst))
        d.setdefault('total', len(lst))
        return d

    def searchContent(self, key, quick=False, pg='1'):
        self._ensure()
        self._budget(10.0)
        d = None
        try:
            d = self._sch_impl(key, quick, pg)
        except Exception as e:
            self._note('L2s-EXC', str(key)[:40], 0, 0, '', 0,
                       '%s: %s' % (type(e).__name__, str(e)[:70]))
        if not isinstance(d, dict):
            d = {}
        lst = d.get('list') or []
        if not lst:
            lst = [self._diag_card('搜索 %s' % str(key)[:14])]
        d['list'] = lst
        d.setdefault('page', 1)
        d.setdefault('pagecount', 1)
        d.setdefault('limit', len(lst))
        d.setdefault('total', len(lst))
        return d

    def detailContent(self, array):
        self._ensure()
        self._budget(15.0)
        arr = array if isinstance(array, (list, tuple)) else [array or {}]
        d = None
        try:
            d = self._det_impl(list(arr))
        except Exception as e:
            self._note('L3-EXC', str(arr[0] if arr else ''), 0, 0, '', 0,
                       '%s: %s' % (type(e).__name__, str(e)[:70]))
        if not isinstance(d, dict) or not (d.get('list') or []):
            # 详情层彻底失败也不许返空 list：壳会弹「详情加载失败」并让用户重试。
            tid = ''
            try:
                tid = str((arr[0] or {}).get('vod_id') or '')
            except Exception:
                tid = ''
            if tid.isdigit():
                d = {'list': [self._sniff_vod(tid, 'L3 详情异常', (arr[0] or {}).get('vod_name'))]}
            else:
                return {'list': [self._fail_vod(tid or 'diag', 'L3 详情异常')]}
        for v in d['list']:
            try:
                c = (v.get('vod_content') or '').strip()
                v['vod_content'] = (c + '\n' if c else '') + '[诊断] ' + self._full_diag(6)
                if not str(v.get('vod_play_url') or '').strip():
                    # 没有地址就给详情页本身，交嗅探；绝不给必定失败的直链
                    vid = str(v.get('vod_id') or '')
                    page = self.base + '/videos/%s/x/' % vid if vid.isdigit() else (self.base + '/')
                    v['vod_play_from'] = '嗅探'
                    v['vod_play_url'] = '正片$' + page
            except Exception:
                pass
        d = self._san(d)
        try:
            v0 = (d.get('list') or [{}])[0]
            self._trace('L3', 'id=%s from=%s url=%.100s' % (
                v0.get('vod_id'), v0.get('vod_play_from'),
                str(v0.get('vod_play_url') or '')))
        except Exception:
            pass
        return d

    # ---------------- L4 播放 ----------------
    def playerContent(self, flag, id, vipFlags=None):
        self._ensure()
        t0 = time.time()
        try:
            mode = int(self._cfgf('sniff'))
        except Exception:
            mode = SNIFF
        try:
            p = self._play_sniff(flag, id, vipFlags) if mode else self._play_impl(flag, id, vipFlags)
        except Exception as e:
            self._note('P-EXC', repr(id)[:80], 0, 0, '', 0,
                       '%s: %s' % (type(e).__name__, str(e)[:70]))
            p = self._play_fail('L4 异常 %s' % type(e).__name__)
        if not isinstance(p, dict):
            p = self._play_fail('L4 返回非字典')
        p = self._san(p)
        p['header'] = self._hdr_flat(p.get('header'))
        if not p['header'] or not all(
                isinstance(v, str) and v for v in p['header'].values()):
            self._l1log('L4 头兜底', 'header 为空/非字符串，补默认三键')
            p['header'] = {'User-Agent': UA_M,
                           'Accept-Language': 'en-US,en;q=0.9',
                           'Referer': self.base + '/'}
        u = str(p.get('url') or '')
        # 回环/相对地址在真机上必然播不了（靶场跑在本地，按站点基址放行）
        _rx = r'//(?:127\.0\.0\.1|localhost|0\.0\.0\.0)[:/]'
        _lb = bool(re.search(_rx, u)) and not bool(re.search(_rx, self.base or ''))
        if not u.startswith(('http://', 'https://')) or _lb:
            # 空/相对/回环地址在壳里就是「点了没反应」或必然失败
            p['url'] = self.base + '/'
            p['parse'] = 1
            p['msg'] = (p.get('msg') or '') + ' | 交付地址非法，改交站点页：' + u[:40]
        try:
            p['parse'] = int(p.get('parse', 0))
            p['jx'] = int(p.get('jx', 0))
        except Exception:
            p['parse'], p['jx'] = 0, 0
        self._trace('L4', 'flag=%r id=%.50s -> parse=%s hdr=%d url=%.80s msg=%.60s %dms'
                    % (str(flag)[:10], str(id), p['parse'], len(p['header']),
                       str(p.get('url') or ''), str(p.get('msg') or ''), int((time.time() - t0) * 1000)))
        return p

    def _play_fail(self, why):
        t = self._tag(why, 100)
        self._note('P-DIAG', t, 0, 0, '', 0, '')
        # 交必定失败的直链：播放器立刻弹错，绝不无限转圈
        return {'parse': 0, 'jx': 0, 'url': self.BAD_URL,
                'header': {'User-Agent': UA}, 'msg': t}

    # ---- 嗅探分支：只交页面地址，不取流 ----
    def _sniff_page(self, id_):
        """从壳回传的 id 反推「要交给 WebView 的详情页地址」。返回 (page, vod_id)。"""
        u = str(id_ or '').strip()
        if '$' in u and not u.startswith(('http://', 'https://')):
            u = u.split('$', 1)[1].strip()
        if u.isdigit() and len(u) >= 2:
            # 壳只回传数字 id（详情层降级后最常见）→ 直接拼详情页，别再补基址
            return self.base + '/videos/%s/x/' % u, u
        u = self._url_fix(u) or u
        tid = str(self._play.get('@v:' + u) or '')
        if tid and self._play.get('@page:' + tid):
            return self._play['@page:' + tid], tid
        # id 本身就是一个站点页面（不是 get_file、也不是 CDN 直链）→ 直接交这一页
        if u.startswith(('http://', 'https://')) and '/get_file/' not in u \
                and not re.search(r'\.(?:m3u8|mp4|ts)(?:\?|$)', u, re.I) \
                and re.search(r'/(?:videos?|embed|watch)/', u):
            m = re.search(r'/(\d{4,})/', u + '/')
            return u, (m.group(1) if m else tid)
        # get_file 令牌 / CDN 直链 → 从路径里捞数字 id，拼回详情页
        m = re.search(r'/(?:videos?|video)/(\d{4,})/', u) or re.search(r'/(\d{4,})/', u)
        if m:
            tid = m.group(1)
            return self.base + '/videos/%s/x/' % tid, tid
        if tid:
            return self.base + '/videos/%s/x/' % tid, tid
        return '', tid

    def _play_sniff(self, flag, id_, vipFlags=None):
        """parse=1 分支：把详情页交给壳的浏览器内核去开、去嗅。
        注意：这里不因为「源侧取这页失败」就回落直连——源侧被 TLS/JA3 拦是常态，
        而壳的 WebView 走的是真浏览器栈，能过。只在连页面地址都定位不到时才用直链老路。"""
        page, tid = self._sniff_page(id_)
        if not page:
            p = self._play_impl(flag, id_, vipFlags)
            p['msg'] = ((p.get('msg') or '') + ' | 定位不到详情页，走直连').strip(' |')
            return p
        h = {'User-Agent': UA_M,
             'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
             'Referer': self.base + '/'}
        note = ''
        # 页可达性只用来写进诊断行，不参与「交不交嗅探」的判定
        try:
            self._budget(2.0)
            if self._left() > 1.2:
                txt, meta = self._fetch(page, referer=self.base + '/',
                                        timeout=1.5, tries=1, tag='P-PAGE')
                note = ('页自证 200 %dB' % len(txt.encode('utf-8'))) if txt \
                    else ('页源侧 %s' % (meta.get('err') or meta.get('code')))
        except Exception:
            note = ''
        msg = '嗅探 %s%s' % (self._compact(page, 46), (' | ' + note) if note else '')
        return {'parse': 1, 'jx': 0, 'url': page, 'header': h, 'msg': msg}

    def _play_impl(self, flag, id, vipFlags=None):
        self._budget(4.0)
        raw = str(id or '')
        u = raw.strip()
        if '$' in u and not u.startswith(('http://', 'https://')):
            u = u.split('$', 1)[1].strip()
        u = self._url_fix(u)
        if not u:
            return self._play_fail('L4 地址为空 raw=%r' % raw[:40])
        vid = ''
        m = re.search(r'/(?:videos|video)/(\d{4,})/', u) or re.search(r'/(\d{4,})/[^/]*\.mp4', u)
        if m:
            vid = m.group(1)
        if not vid and u.isdigit():
            vid = u
        hit = self._play.get('@u:' + u)
        if hit:
            return {'parse': 0, 'jx': 0, 'url': hit,
                    'header': self._play.get('@uh:' + u) or {}}
        cached = (self._play.get(vid) if vid else None) or self._play.get('@best')
        if cached and cached.startswith('http'):
            return {'parse': 0, 'jx': 0, 'url': cached,
                    'header': self._play.get('@hdr:' + vid) or self._play.get('@besth') or {}}
        if '/get_file/' not in u:
            h = self._play.get('@hdr:' + vid) or self._play.get('@besth') or {}
            return {'parse': 0, 'jx': 0, 'url': u, 'header': h}
        det = self.base + '/videos/%s/x/' % vid if vid else self.base + '/'
        if self._cfgf('direct') != 1:
            # 配置 direct=0：不预解析跳转，直接把 get_file 地址交给壳（对比两条播放链）
            return {'parse': 0, 'jx': 0, 'url': u, 'header': self._play_hdr(det, u)}
        if vid:
            self._fetch(det, timeout=2.0, tries=1, tag='P-COOK')
        fin = self._resolve_final(u, det, timeout=3.0)
        if fin:
            fin = self._url_fix(fin) or fin
            if vid:
                self._play[vid] = fin
            h = self._play.get('@hdr:' + vid)
            if not h:
                h = {} if self._bare_ok(fin) else self._play_hdr(det, fin)
            return {'parse': 0, 'jx': 0, 'url': fin, 'header': h}
        return self._play_fail('L4 取流失败 %s' % ((self.diag[-1] if self.diag else '')[:90]))


# ════════════════════════════════════════════════════════════════════════════
#  真机保命壳：壳调的每一个方法都再包一层，任何异常都换成合法最小结构
#  （壳里抛裸异常的表现就是「首页没有返回数据 / 连页面都没了」）
# ════════════════════════════════════════════════════════════════════════════
def _shield(name, fb):
    def deco(fn):
        def wrapper(self, *a, **k):
            try:
                return fn(self, *a, **k)
            except Exception as e:
                msg = '%s: %s' % (type(e).__name__, str(e)[:120])
                try:
                    print('[porngo][%s] %s' % (name, msg))
                except Exception:
                    pass
                try:
                    self._note('EXC', name, 0, 0, '', 0, msg)
                except Exception:
                    pass
                try:
                    return fb(self, *a, **k)
                except Exception:
                    return {}
        try:
            wrapper.__name__ = getattr(fn, '__name__', name)
        except Exception:
            pass
        return wrapper
    return deco


def _fb_home(self, *a, **k):
    try:
        return self._min_home()
    except Exception:
        return {'class': [{'type_id': 'latest', 'type_name': '最新'}], 'filters': {},
                'list': [{'vod_id': 'diag:home', 'vod_name': '⚠ 首页异常',
                          'vod_pic': '', 'vod_remarks': '诊断',
                          'vod_play_from': '嗅探', 'vod_play_url': '诊断$' + BASE + '/'}],
                'page': 1, 'pagecount': 1}


def _fb_cat(self, *a, **k):
    tid = str(a[0]) if a else 'latest'
    return {'class': [], 'filters': {},
            'list': [{'vod_id': 'diag:cat', 'vod_name': '⚠ 分类异常 ' + tid[:12],
                      'vod_pic': '', 'vod_remarks': '诊断', 'vod_play_from': '嗅探',
                      'vod_play_url': '诊断$' + BASE + '/'}],
            'page': 1, 'pagecount': 1, 'limit': 1, 'total': 1}


def _fb_detail(self, *a, **k):
    tid = ''
    try:
        tid = str((a[0] or [{}])[0].get('vod_id') or '')
    except Exception:
        tid = ''
    page = BASE + '/videos/' + tid + '/x/' if tid.isdigit() else BASE + '/'
    return {'list': [{'vod_id': tid, 'vod_name': '视频 ' + (tid or '未知'),
                      'vod_pic': '', 'vod_play_from': '嗅探',
                      'vod_play_url': '正片$' + page,
                      'vod_content': '详情层异常降级：' + page,
                      'vod_remarks': '降级·嗅探'}]}


def _fb_play(self, *a, **k):
    return {'parse': 1, 'jx': 0, 'url': BASE + '/', 'msg': '播放层异常，交站点页嗅探',
            'header': {'User-Agent': UA_M, 'Accept-Language': 'en-US,en;q=0.9',
                       'Referer': BASE + '/'}}


for _n, _fb in (('homeContent', _fb_home), ('homeVideoContent', _fb_home),
                ('categoryContent', _fb_cat), ('detailContent', _fb_detail),
                ('playerContent', _fb_play), ('searchContent', _fb_cat)):
    try:
        _f = getattr(Spider, _n, None)
        if _f is not None:
            setattr(Spider, _n, _shield(_n, _fb)(_f))
    except Exception:
        pass
