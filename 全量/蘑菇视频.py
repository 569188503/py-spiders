#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
蘑菇视频 TVBox py源 v20261224
来源: 用户给的 i 短剧插件 蘑菇视频.js v1.0.4 (静态逆向 com.asdfg.ducgpq),
照其协议移植: POST {host}/api/v2/*, JSON 公共参数
{app_id:"1",device_info:"android",uuid,version:"2.2.1",request_id,sign},
sign=md5(md5(request_id+SALT)+SALT), SALT="xxxxxx5200", 无需登录。
响应整包 Base64 后 AES-128-CBC/PKCS7, key=md5(SALT)十六进制前16字符,
iv=后16字符; 信封 {code,message,data}, code==200 成功。
域名: 先用兜底 https://newapi.jzzxtg.com, 失败经 DoH 查
newapi.mgsp.me 的 TXT (Base64 的 {"url":[...]}) 自动发现新域名再试
(doh.pub/alidns/google 三解析器, IP 形式主机跳过)。
封面: init 下发 photo_domain (2026-12-24 实测 https://iii5.winitss.cn:10443,
兜底 https://biii.winitss.cn), 封面字节 AES-128-CBC 加密,
key=iv=md5(文件名去扩展名)原始字节, localProxy 纯Python解密懒加载, 不内嵌。
播放: vod/playurl 带签名 m3u8 (HLS AES-128, key URI 在清单内),
三线路 优化(8)/默认(1)/海外(9), 播放走 localProxy 重写清单/密钥/切片
(壳播放器不带UA/移动拦CDN端口时直连播不了, 2026-12-24 手机报障修), 无代理才直连,
header dict 带 okhttp UA, 线路名蘑菇专线, 集名第1集。
分类: 2026-12-24 index/all 实测子分类静态硬编码 (父分类 types 返回空,
必须用子分类 id), 已排除未成年相关分类 4 个 (77/54/66/70),
标题再过未成年词过滤。home 静态分类 + list。
约束: init零网络, 构造预初始化不调init不崩, 13秒总时限, 空结果诊断卡
(翻页/搜索空返回空列表不循环)。移动关VPN直连待手机验。
"""
import sys, re, json, ssl, gzip, time, html, hashlib, base64, uuid
from urllib.parse import quote, quote_plus, unquote, urlparse
import urllib.request, urllib.error
sys.path.append('..')
try:
    _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base: pass

UA = 'okhttp/4.12.0'
SALT = 'xxxxxx5200'
FALLBACK_HOST = 'https://newapi.jzzxtg.com'
FALLBACK_PHOTO = 'https://biii.winitss.cn'
DOH = ['https://doh.pub/dns-query?name=newapi.mgsp.me&type=TXT',
       'https://dns.alidns.com/resolve?name=newapi.mgsp.me&type=TXT',
       'https://dns.google/resolve?name=newapi.mgsp.me&type=TXT']
_H = hashlib.md5(SALT.encode()).hexdigest()
AES_KEY, AES_IV = _H[:16].encode(), _H[16:].encode()
BAN = ['萝莉', '未成年', '学生', '校园', '校服', 'jk', '少女', '幼女',
       '儿童', '小学生', 'loli', 'underage']
SIZE = 20
CATS = [
        ('', '全部推荐'), ('76', '原创热点·性虐调教-制作主人小母狗'), ('79', '原创热点·国产自拍-美好性福时光'),
        ('42', '原创热点·热点黑料'), ('80', '原创热点·大奶聚集地--有谁能不爱'), ('140', '原创热点·颅内高潮'),
        ('84', '原创热点·网红尤物-诱惑主播'), ('81', '原创热点·花样百出-多人性爱'), ('83', '原创热点·户外野战-露出痴女'),
        ('78', '原创热点·人性沦丧-迷奸强奸'), ('82', '原创热点·媚黑激战-黑人爆操'), ('45', '原创热点·本站原创'),
        ('139', '原创热点·寂寞少妇'), ('11', '国产·用户自拍'), ('126', '国产·女同'),
        ('18', '国产·外流偷拍'), ('124', '国产·淫荡孕妇'), ('13', '国产·直播录播'),
        ('19', '国产·网红福利姬'), ('123', '国产·美腿足交'), ('12', '国产·探花约炮'),
        ('125', '国产·女子spa'), ('127', '国产·网盘泄密'), ('128', '国产·良家'),
        ('129', '国产·熟女'), ('24', '华人AV·糖心Vlog'), ('20', '华人AV·麻豆传媒'),
        ('23', '华人AV·星空传媒'), ('85', '华人AV·色控'), ('22', '华人AV·天美传媒'),
        ('27', '华人AV·蜜桃传媒'), ('26', '华人AV·精东影业'), ('28', '华人AV·其他自制AV'),
        ('14', '华人AV·国产三级片'), ('16', '华人AV·A I 猎奇'), ('8', '日韩AV·高清无码'),
        ('7', '日韩AV·高清有码'), ('9', '日韩AV·中字有码'), ('109', '日韩AV·人妻NTR'),
        ('110', '日韩AV·COS性爱'), ('111', '日韩AV·多人多p'), ('67', '日韩AV·真实破处'),
        ('10', '日韩AV·中字无码'), ('121', '日韩AV·水果派'), ('15', '日韩AV·日韩三级片'),
        ('122', '网黄·桥本香菜'), ('101', '网黄·鸡教练'), ('100', '网黄·冉冉学姐'),
        ('51', '网黄·苏畅'), ('52', '网黄·御梦子'), ('53', '网黄·辛尤里'),
        ('55', '网黄·娜奥米'), ('56', '网黄·黛西宝贝'), ('59', '网黄·妮可'),
        ('58', '网黄·麋鹿女孩'), ('60', '网黄·桃子派'), ('30', '成人动漫·中字动漫'),
        ('39', '成人动漫·里番动漫'), ('29', '成人动漫·同人漫'), ('17', '成人动漫·3D动漫'),
        ('40', '成人动漫·MMD'), ('108', '成人动漫·原神'), ('105', '成人动漫·王者荣耀'),
        ('112', '成人动漫·崩坏'), ('31', '欧美·欧美up'), ('38', '欧美·黑人专栏'),
        ('106', '欧美·捷克接头搭讪'), ('107', '欧美·欧美剧情'), ('120', '欧美·啄木鸟系列'),
        ('33', '欧美·欧美杂类'), ('32', '欧美·欧美SM'), ('131', '综艺·综艺'),
        ('117', '综艺·米砂'), ('115', '综艺·我的模特'), ('113', '综艺·思春社'),
        ('116', '综艺·中指通'), ('118', '综艺·半夜不睡觉'), ('114', '综艺·ed是什么'),
        ('34', '综艺·性爱姿势'), ('36', '综艺·前戏技巧'), ('35', '综艺·知识科普'),
        ('37', '综艺·经验分享'), ('65', '暗网·人间炼狱-真实缅北'), ('91', '暗网·父女忌恋'),
        ('93', '暗网·姐弟情深'), ('98', '暗网·小马拉大车'), ('95', '暗网·侄女与舅舅'),
        ('69', '暗网·SM调教'), ('72', '暗网·恐怖情色'), ('73', '暗网·恶心恐怖'),
        ('71', '暗网·变态家族'), ('74', '暗网·灵异玄幻'),
]

# ---------------- AES-128-CBC 解密（纯 Python 兜底） ----------------
# 响应解密 + 封面解密共用; pycryptodome / javax.crypto 存在时自动用快的。

def _aes_build_sbox():
    sbox = [0] * 256; isbox = [0] * 256
    def _xt(a):
        return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF
    exp = [0] * 512; log = [0] * 256; x = 1
    for i in range(255):
        exp[i] = x; log[x] = i; x = _xt(x) ^ x
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    for i in range(256):
        v = exp[255 - log[i]] if i else 0
        s = v
        for r in (1, 2, 3, 4):
            s ^= ((v << r) | (v >> (8 - r))) & 0xFF
        sbox[i] = (s ^ 0x63) & 0xFF; isbox[sbox[i]] = i
    return sbox, isbox


_AES_SBOX, _AES_ISBOX = _aes_build_sbox()
_AES_RK = {}


def _aes_gmul(a, b):
    p = 0
    while b:
        if b & 1: p ^= a
        a = ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF
        b >>= 1
    return p & 0xFF


_MUL = {m: [_aes_gmul(x, m) for x in range(256)] for m in (9, 11, 13, 14)}


def _aes_expand_key(key):
    key = bytes(key)
    if key in _AES_RK: return _AES_RK[key]
    nk = len(key) // 4; nr = {4: 10, 6: 12, 8: 14}[nk]
    rcon = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)
    w = [list(key[i:i + 4]) for i in range(0, len(key), 4)]
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1][:]
        if i % nk == 0:
            t = [_AES_SBOX[b] for b in (t[1:] + t[:1])]; t[0] ^= rcon[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_AES_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    rk = [b for word in w for b in word]
    _AES_RK[key] = (rk, nr)
    return rk, nr


def _aes_dec_block(blk, rk, nr):
    s = [blk[i] ^ rk[16 * nr + i] for i in range(16)]
    for rnd in range(nr - 1, 0, -1):
        s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]
        s = [_AES_ISBOX[b] for b in s]
        s = [s[i] ^ rk[16 * rnd + i] for i in range(16)]
        o = [0] * 16
        for c in range(4):
            a0, a1, a2, a3 = s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]
            o[4 * c] = _MUL[14][a0] ^ _MUL[11][a1] ^ _MUL[13][a2] ^ _MUL[9][a3]
            o[4 * c + 1] = _MUL[9][a0] ^ _MUL[14][a1] ^ _MUL[11][a2] ^ _MUL[13][a3]
            o[4 * c + 2] = _MUL[13][a0] ^ _MUL[9][a1] ^ _MUL[14][a2] ^ _MUL[11][a3]
            o[4 * c + 3] = _MUL[11][a0] ^ _MUL[13][a1] ^ _MUL[9][a2] ^ _MUL[14][a3]
        s = o
    s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]
    s = [_AES_ISBOX[b] for b in s]
    return bytes(s[i] ^ rk[i] for i in range(16))


def _aes_cbc_decrypt_raw(data, key, iv):
    data, key, iv = bytes(data), bytes(key), bytes(iv)
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    except Exception:
        pass
    try:
        from java import jclass
        Cipher = jclass("javax.crypto.Cipher")
        SecretKeySpec = jclass("javax.crypto.spec.SecretKeySpec")
        IvParameterSpec = jclass("javax.crypto.spec.IvParameterSpec")
        c = Cipher.getInstance("AES/CBC/NoPadding")
        c.init(2, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        return bytes(c.doFinal(data))
    except Exception:
        pass
    rk, nr = _aes_expand_key(key)
    out = bytearray(); prev = iv
    for off in range(0, len(data) - 15, 16):
        blk = data[off:off + 16]
        d = _aes_dec_block(blk, rk, nr)
        out.extend(d[i] ^ prev[i] for i in range(16))
        prev = blk
    return bytes(out)


def _aes_cbc_decrypt(data, key, iv):
    out = _aes_cbc_decrypt_raw(data[:len(data) // 16 * 16], key, iv)
    if out:
        pad = out[-1]
        if 1 <= pad <= 16 and out[-pad:] == bytes([pad]) * pad:
            out = out[:-pad]
    return out


# ---------------- Spider ----------------

class Spider(_Base):
    def __init__(self):
        self._host = FALLBACK_HOST; self._photo = ''; self._photo_ts = 0
        self._device = str(uuid.uuid4()); self._err = ''
        self._home_cache = (0, []); self._pic_base = ''
    def getName(self): return '蘑菇视频'
    def init(self, extend=''):
        if not hasattr(self, '_host'):
            self.__init__()
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict):
                    if e.get('host'):
                        self._host = str(e['host']).rstrip('/')
                    if e.get('photo'):
                        self._photo = str(e['photo']).rstrip('/'); self._photo_ts = time.time()
        except Exception:
            pass
        return {}
    def destroy(self): return {}
    # ---- net ----
    def _raw(self, method, url, body, deadline, timeout_cap=6):
        left = deadline - time.time()
        if left <= 0.5: raise TimeoutError('总时限已到')
        hdr = {'User-Agent': UA, 'Accept': 'application/json'}
        data = None
        if body is not None:
            data = json.dumps(body).encode(); hdr['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=data, headers=hdr, method=method)
        try:
            with urllib.request.urlopen(req, timeout=min(timeout_cap, left), context=_SSL) as r:
                raw = r.read()
                if r.headers.get('Content-Encoding') == 'gzip':
                    try: raw = gzip.decompress(raw)
                    except Exception: pass
                return r.status, raw.decode('utf-8', 'ignore')
        except urllib.error.HTTPError as e:
            raw = e.read() if hasattr(e, 'read') else b''
            return e.code, raw.decode('utf-8', 'ignore') if isinstance(raw, bytes) else str(raw)
    def _sanitize_base(self, url):
        url = str(url or '').strip().rstrip('/')
        if not re.match(r'^https?://', url): return ''
        host = urlparse(url).hostname or ''
        if re.match(r'^\d{1,3}(\.\d{1,3}){3}$', host) or ':' in host: return ''
        return url
    def _discover(self, deadline):
        out = []
        for doh in DOH:
            if deadline - time.time() <= 1.5: break
            try:
                status, txt = self._raw('GET', doh, None, deadline, timeout_cap=2.5)
                if status != 200: continue
                ans = (json.loads(txt) or {}).get('Answer') or []
                for a in ans:
                    data = str(a.get('data') or '').strip().strip('"')
                    try:
                        cfg = json.loads(base64.b64decode(data + '=' * (-len(data) % 4)).decode('utf-8', 'ignore'))
                    except Exception:
                        continue
                    for u in cfg.get('url') or []:
                        cand = self._sanitize_base(u)
                        if cand and cand not in out: out.append(cand)
                if out: break
            except Exception:
                continue
        return out[:3]
    def _api_once(self, base, path, extra, deadline):
        rid = str(uuid.uuid4())
        body = {'app_id': '1', 'device_info': 'android', 'uuid': self._device,
                'version': '2.2.1', 'request_id': rid,
                'sign': hashlib.md5((hashlib.md5((rid + SALT).encode()).hexdigest() + SALT).encode()).hexdigest()}
        if extra: body.update(extra)
        status, txt = self._raw('POST', base + path, body, deadline)
        txt = (txt or '').strip()
        j = None
        if txt.startswith('{'):
            try: j = json.loads(txt)
            except Exception: j = None
        if j is None:
            try:
                j = json.loads(_aes_cbc_decrypt(base64.b64decode(txt), AES_KEY, AES_IV).decode('utf-8'))
            except Exception:
                raise RuntimeError('蘑菇接口解密失败 HTTP %s %s' % (status, path))
        if not isinstance(j, dict) or j.get('code') not in (200, 1):
            raise RuntimeError('蘑菇接口失败 HTTP %s %s: %s' % (status, path, (j or {}).get('message') or (j or {}).get('msg') or j))
        return j.get('data')
    def _api(self, path, extra=None, deadline=None):
        deadline = deadline or (time.time() + 13)
        bases = [self._host] if self._host else []
        if FALLBACK_HOST not in bases: bases.append(FALLBACK_HOST)
        last = None
        for base in bases:
            if deadline - time.time() <= 0.5: break
            try:
                data = self._api_once(base, path, extra, deadline)
                self._host = base
                return data
            except Exception as e:
                last = e
        # 已知域名全挂: DoH TXT 自动发现新域名再试
        for base in self._discover(deadline):
            if base in bases or deadline - time.time() <= 0.5: continue
            try:
                data = self._api_once(base, path, extra, deadline)
                self._host = base
                return data
            except Exception as e:
                last = e
        raise RuntimeError('蘑菇线路暂不可用: %s' % last)
    def _photo_base(self, deadline):
        if self._photo and time.time() - self._photo_ts < 1800:
            return self._photo
        try:
            cfg = self._api('/api/v2/init', deadline=deadline) or {}
            lst = cfg.get('photo_domain') or []
            cand = self._sanitize_base(lst[0]) if lst else ''
            # photo_domain 可带端口 (iii5.winitss.cn:10443), _sanitize_base 只查 hostname, 保留端口
            self._photo = cand or FALLBACK_PHOTO
        except Exception:
            self._photo = self._photo or FALLBACK_PHOTO
        self._photo_ts = time.time()
        return self._photo
    # ---- helpers ----
    def _banned(self, s):
        s = str(s or '').lower()
        return any(b in s for b in BAN)
    def _cover_url(self, base, cover):
        cover = html.unescape(str(cover or '')).strip()
        if not cover or cover.startswith('data:'): return ''
        if re.match(r'^https?://', cover):
            host = urlparse(cover).hostname or ''
            if re.match(r'^\d{1,3}(\.\d{1,3}){3}$', host):
                return base + re.sub(r'^https?://[^/?#]+', '', cover)
            return cover
        return base + '/' + cover.lstrip('/')
    def _pic(self, base, cover):
        p = self._cover_url(base, cover)
        if not p: return ''
        try:
            proxy = self.getProxyUrl()
        except Exception:
            proxy = ''
        if proxy:
            return proxy + '&action=pic&url=' + quote_plus(p) + '&f=cover.jpg'
        return p
    def _fmt_dur(self, sec):
        try: sec = int(sec or 0)
        except Exception: sec = 0
        if not sec: return ''
        h, m, s = sec // 3600, sec % 3600 // 60, sec % 60
        return '%d:%02d:%02d' % (h, m, s) if h else '%d:%02d' % (m, s)
    def _fmt_count(self, n):
        try: n = int(n or 0)
        except Exception: n = 0
        if n >= 100000000: return ('%.1f亿' % (n / 100000000)).replace('.0亿', '亿')
        if n >= 10000: return ('%.1f万' % (n / 10000)).replace('.0万', '万')
        return str(n)
    def _item(self, base, n):
        if not isinstance(n, dict) or not n.get('id'): return None
        title = str(n.get('title') or '').strip()
        if not title or self._banned(title): return None
        users = [str(u.get('name') or '').strip() for u in (n.get('users') or [])
                 if isinstance(u, dict) and u.get('name') and not self._banned(u.get('name'))]
        parts = []
        dur = self._fmt_dur(n.get('duration'))
        if dur: parts.append('时长 ' + dur)
        if n.get('views') is not None: parts.append('播放 ' + self._fmt_count(n.get('views')))
        if users: parts.append('UP主 ' + '、'.join(users))
        return {'vod_id': str(n['id']), 'vod_name': title,
                'vod_pic': self._pic(base, n.get('cover')),
                'vod_remarks': dur or (self._fmt_count(n.get('views')) + '播放' if n.get('views') else ''),
                'vod_content': ' · '.join(parts)}
    def _diag(self, msg):
        return [{'vod_id': 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                 'vod_remarks': '诊断', 'vod_content': msg}]
    def _list(self, path, extra, deadline):
        """返回 (items, has_more, err); err 非空时 items 为诊断卡。"""
        try:
            base = self._photo_base(deadline)
            data = self._api(path, extra, deadline=deadline) or {}
        except Exception as e:
            self._err = str(e)
            return self._diag(str(e)), False, str(e)
        raw = data.get('list') or [] if isinstance(data, dict) else []
        items, seen = [], set()
        for n in raw:
            v = self._item(base, n)
            if v and v['vod_id'] not in seen:
                seen.add(v['vod_id']); items.append(v)
        return items, len(raw) >= SIZE, ''
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        return {'class': classes, 'list': self.homeVideoContent()['list']}
    def homeVideoContent(self):
        ts, cached = self._home_cache
        if cached and time.time() - ts < 120:
            return {'list': cached}
        items, _, err = self._list('/api/v2/vod/list', {'limit': SIZE, 'page': 1},
                                   time.time() + 13)
        if not err and items:
            self._home_cache = (time.time(), items)
        return {'list': items or self._diag('蘑菇首页无内容')}
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1)
        extra = {'limit': SIZE, 'page': pg}
        if tid: extra['types'] = str(tid)
        items, has_more, err = self._list('/api/v2/vod/list', extra, time.time() + 13)
        if err:
            if pg > 1: items = []
            return {'list': items, 'page': pg, 'pagecount': pg, 'limit': SIZE, 'total': pg * SIZE}
        if not items:
            return {'list': self._diag('蘑菇本分类无内容') if pg == 1 else [],
                    'page': pg, 'pagecount': pg, 'limit': SIZE, 'total': pg * SIZE}
        pages = 999 if has_more else pg
        return {'list': items, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = str(key or '').strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': SIZE, 'total': 0}
        items, has_more, err = self._list('/api/v2/vod/clever',
                                          {'limit': SIZE, 'page': pg, 'wd': key},
                                          time.time() + 13)
        if err: items = []
        pages = 999 if has_more else pg
        return {'list': items, 'page': pg, 'pagecount': pages,
                'limit': SIZE, 'total': pages * SIZE}
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '').strip()
        deadline = time.time() + 13
        if not vid.isdigit():
            msg = '蘑菇详情缺少视频 id: %s' % vid
            return {'list': [{'vod_id': vid or 'diag', 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': msg,
                    'vod_play_from': '蘑菇专线', 'vod_play_url': '暂无播放地址$diag'}]}
        try:
            base = self._photo_base(deadline)
            v = self._api('/api/v2/vod/info', {'id': int(vid)}, deadline=deadline) or {}
            if not v: raise RuntimeError('蘑菇没有返回视频详情')
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '蘑菇专线', 'vod_play_url': '暂无播放地址$diag'}]}
        title = str(v.get('title') or vid).strip()
        if self._banned(title):
            msg = '该内容已按未成年相关过滤'
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ ' + msg, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': msg,
                    'vod_play_from': '蘑菇专线', 'vod_play_url': '暂无播放地址$diag'}]}
        labels = [str(l.get('name') or '').strip() for l in (v.get('labels') or [])
                  if isinstance(l, dict) and l.get('name') and not self._banned(l.get('name'))]
        users = [str(u.get('name') or '').strip().lstrip('#') for u in (v.get('users') or [])
                 if isinstance(u, dict) and u.get('name') and not self._banned(u.get('name'))]
        info = []
        if labels: info.append('标签：' + ' / '.join(labels))
        if users: info.append('UP主：' + '、'.join(users))
        if v.get('nubmer'): info.append('番号：' + str(v['nubmer']))
        stats = []
        if v.get('views') is not None: stats.append('播放 ' + self._fmt_count(v['views']))
        if v.get('favorites') is not None: stats.append('收藏 ' + self._fmt_count(v['favorites']))
        if v.get('comments') is not None: stats.append('评论 ' + self._fmt_count(v['comments']))
        if stats: info.append(' · '.join(stats))
        hls = str(v.get('hls_type') or 'vodhls')
        try: line = int(v.get('line_id') or 1)
        except Exception: line = 1
        lines = []
        for ln in [8, 1, 9]:
            if ln not in lines: lines.append(ln)
        names = {1: '蘑菇直连线', 8: '蘑菇专线', 9: '蘑菇海外线'}
        play_from = '$$$'.join(names.get(ln, '蘑菇专线%d' % ln) for ln in lines)
        play_url = '$$$'.join('第1集$%s:%s:%d' % (vid, hls, ln) for ln in lines)
        return {'list': [{'vod_id': vid, 'vod_name': title,
                'vod_pic': self._pic(base, v.get('cover')),
                'vod_remarks': ' · '.join(stats),
                'vod_content': '\n'.join(info),
                'vod_actor': '、'.join(users),
                'vod_type': ' / '.join(labels),
                'vod_play_from': play_from, 'vod_play_url': play_url}]}
    def playerContent(self, flag, id, vipFlags):
        m = re.match(r'^(\d+):([^:]+):(\d+)$', str(id or ''))
        if not m:
            return {'parse': 0, 'url': '', 'header': {'User-Agent': UA}}
        vid, hls, line = int(m.group(1)), m.group(2), int(m.group(3))
        deadline = time.time() + 13
        lines = []
        for ln in [line, 8, 1, 9]:
            if ln not in lines: lines.append(ln)
        for ln in lines:
            if deadline - time.time() <= 0.5: break
            try:
                data = self._api('/api/v2/vod/playurl',
                                 {'vod_id': vid, 'hls_type': hls, 'line_id': ln},
                                 deadline=deadline) or {}
                url = html.unescape(str(data.get('play_url') or '')).replace('\\/', '/')
                if url:
                    try: proxy = self.getProxyUrl()
                    except Exception: proxy = ''
                    if proxy:
                        return {'parse': 0, 'url': proxy + '&action=m3u8&url=' + quote_plus(url) + '&f=index.m3u8',
                                'header': {'User-Agent': UA}}
                    return {'parse': 0, 'url': url, 'header': {'User-Agent': UA}}
            except Exception:
                continue
        return {'parse': 0, 'url': '', 'header': {'User-Agent': UA}}
    # ---- play proxy ----
    def _play_proxy(self, action, url):
        host = urlparse(url).hostname or ''
        if not re.match(r'^https?://', url) or '/vodhls/' not in url or not (
                host.endswith(('.winitss.cn', '.mldbf.cc', '.51danshang.cn'))):
            return [404, 'text/plain; charset=utf-8', b'bad play url']
        last = None
        for _ in range(3):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=10, context=_SSL) as r:
                    content = r.read()
                if content: break
            except Exception as e:
                last = e; content = getattr(e, 'partial', b'') or b''
                if content and action != 'm3u8': break
        if not content:
            return [502, 'text/plain; charset=utf-8', ('play fetch error: %s' % last).encode()]
        if action == 'seg':
            return [200, 'video/mp2t', content]
        if action == 'key':
            return [200, 'application/octet-stream', content]
        try: proxy = self.getProxyUrl()
        except Exception: proxy = ''
        if not proxy:
            return [200, 'application/vnd.apple.mpegurl', content]
        from urllib.parse import urljoin
        out = []
        for line in content.decode('utf-8', 'ignore').splitlines():
            if 'URI="' in line:
                line = re.sub(r'URI="([^"]+)"',
                    lambda m: 'URI="' + proxy + '&action=key&url=' + quote_plus(urljoin(url, m.group(1))) + '&f=key.bin"', line)
            elif line and not line.startswith('#'):
                line = proxy + '&action=seg&url=' + quote_plus(urljoin(url, line.strip())) + '&f=seg.ts'
            out.append(line)
        return [200, 'application/vnd.apple.mpegurl', ('\n'.join(out) + '\n').encode()]
    # ---- cover proxy ----
    def localProxy(self, param):
        param = param or {}
        action = str(param.get('action') or '')
        if action in ('m3u8', 'seg', 'key'):
            return self._play_proxy(action, unquote(str(param.get('url') or '')))
        url = unquote(str(param.get('url') or ''))
        host = urlparse(url).hostname or ''
        learned = urlparse(self._photo).hostname if getattr(self, '_photo', '') else ''
        if not re.match(r'^https?://', url) or not (
                host.endswith('.winitss.cn') or host == 'winitss.cn' or (learned and host == learned)):
            return [404, 'text/plain; charset=utf-8', b'bad pic url']
        # 原域名取不到时换已知图床域名同路径再试
        path = re.sub(r'^https?://[^/?#]+', '', url)
        cands = []
        # 上次成功的图床域名优先, 避免每张封面都先等慢域名超时
        for b in (getattr(self, '_pic_base', ''), '', FALLBACK_PHOTO, getattr(self, '_photo', '')):
            cand = (b + path) if b else url
            if cand not in cands: cands.append(cand)
        content = b''; last = None
        for cand in cands:
            try:
                req = urllib.request.Request(cand, headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=6, context=_SSL) as r:
                    content = r.read()
                if content:
                    m = re.match(r'^(https?://[^/?#]+)', cand)
                    if m: self._pic_base = m.group(1)
                    break
            except Exception as e:
                last = e
                partial = getattr(e, 'partial', b'') or b''
                if len(partial) > len(content): content = partial
                if content: break
        if not content:
            return [502, 'text/plain; charset=utf-8', ('pic fetch error: %s' % last).encode()]
        if content[:2] == b'\xff\xd8' or content[:4] == b'\x89PNG':
            return [200, 'image/jpeg', content]
        name = url.split('?')[0].rstrip('/').split('/')[-1].split('.')[0]
        if name and 'vlog' not in url:
            k = hashlib.md5(name.encode()).digest()
            try:
                out = _aes_cbc_decrypt(content, k, k)
                if out[:2] == b'\xff\xd8' or out[:4] == b'\x89PNG':
                    return [200, 'image/jpeg', out]
            except Exception:
                pass
        return [502, 'text/plain; charset=utf-8', b'pic decrypt failed']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
