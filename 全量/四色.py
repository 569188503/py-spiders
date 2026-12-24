# -*- coding: utf-8 -*-
"""
四色 TVBox 爬虫 — 按 PyFongmi Spider Guide v2.3 规范重写
站点: 四色 (R3E2O)
兼容: OK影视 / FongMi 影视
"""
import sys, re, json, base64, hashlib, time, threading
from urllib.parse import quote, unquote, urljoin, urlparse

sys.path.append('..')
try:
    from base.spider import Spider as _B
except:
    class _B: pass

try:
    import requests
except:
    requests = None

# ============================================================
# 常量
# ============================================================
U = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
# 2026-12-22 实测：图床已换 https://4simg.yidi.la（首页 video_image_url），
# 返回 data:image/jpg;base64 文本，须 localProxy 解码成真图；旧 4sbase64.dt188.site 已断连。
IMG_HOST = 'https://4simg.yidi.la'
_IMG_HOSTS = ['https://4simg.yidi.la', 'https://4sbase64.dt188.site']
# 自动挡：2026-12-22 实测域名已轮换到 .cc（v4j0e.cc 首页 200 + 150 video-item，
# d2o9s.cc 首页可达但偶发截断）；旧 .top 多已断连/跳转，保留作发现入口。
# 2026-12-24 巡查实测：域名又轮换，旧候选全部 302 跳到新域名
# www.x1c7v.cc / www.a6o2i.cc 的 /enter/index.html 入口页；新域名
# /index/home.html 直达 200 + 150 video-item。旧版把入口页直接丢弃、
# 不顺跳转发现新域名，分类全出诊断卡。现新域名排最前，且竞速时
# 撞入口页会顺最终跳转域名重试同一业务路径（自动追新域名）。
# 手机移动直连根因：旧版串行探 6 个域名（每只 10-20 秒）超时叠乘，壳超时杀进程=没内容。
# 现改为并行竞速 + 总时限封顶 + init 不联网，活域名先到先用。
_DOMAIN_CANDIDATES = ['https://www.x1c7v.cc', 'https://www.a6o2i.cc',
                      'https://www.v4j0e.cc', 'https://www.d2o9s.cc',
                      'http://www.v4j0e.cc', 'http://www.d2o9s.cc',
                      'https://www.t9a3m.top', 'http://www.b5y0e.top',
                      'https://www.t5j3r.top', 'http://www.t9a3m.top']
_HOST_CACHE = {'host': '', 'ts': 0}
_DIAG = {'msg': ''}
_DOMAIN_CACHE_TTL = 1800  # 域名缓存 30 分钟
_ENTER_PATH = '/enter.html'

_AES_KEY = 'IdTJq0HklpuI6mu8iB%OO@!vd^4K&uXW'
_AES_IV = '$0v@krH7V2883346'

CLASSES = [
    {'type_id': 'juqing', 'type_name': '剧情区'},
    {'type_id': 'shipin', 'type_name': '电影区'},
    {'type_id': 'jingpin', 'type_name': '精品区'},
    {'type_id': 'image', 'type_name': '图片区'},
    {'type_id': 'lulu', 'type_name': '撸撸区'},
    {'type_id': 'novel', 'type_name': '小说区'},
    {'type_id': 'yousheng', 'type_name': '有声区'},
]

ZONE_SUB = {
    'juqing': [('最新剧情','/cYcL2p1cWluZy9saXN0cy5odG1s.html'),('  麻豆传媒','/cYcL2p1cWluZy9saXN0Lem6u%2BixhuS8oOWqki5odG1s.html'),('  天美传媒','/cYcL2p1cWluZy9saXN0LeWkqee%2BjuS8oOWqki5odG1s.html'),('  星空果冻','/cYcL2p1cWluZy9saXN0LeaYn%2BepuuaenOWGuy5odG1s.html'),('  蜜桃精东','/cYcL2p1cWluZy9saXN0LeicnOahg%2BeyvuS4nC5odG1s.html'),('  韩国伦理','/cYcL2p1cWluZy9saXN0LemfqeWbveS8pueQhi5odG1s.html'),('  COSPLAY','/cYcL2p1cWluZy9saXN0LUNPU1BMQVkuaHRtbA%3D%3D.html'),('  经典三级','/cYcL2p1cWluZy9saXN0Lee7j%2BWFuOS4iee6py5odG1s.html'),('  中文字幕','/cYcL2p1cWluZy9saXN0LeS4reaWh%2BWtl%2BW5lS5odG1s.html')],
    'shipin': [('最新电影','/cYcL3NoaXBpbi9saXN0cy5odG1s.html'),('  日本av','/cYcL3NoaXBpbi9saXN0LeaXpeacrGF2Lmh0bWw%3D.html'),('  韩国热舞','/cYcL3NoaXBpbi9saXN0LemfqeWbveeDreiIni5odG1s.html'),('  欧美精品','/cYcL3NoaXBpbi9saXN0Leasp%2Be%2BjueyvuWTgS5odG1s.html'),('  动漫电影','/cYcL3NoaXBpbi9saXN0LeWKqOa8q%2BeUteW9sS5odG1s.html'),('  国产自拍','/cYcL3NoaXBpbi9saXN0LeWbveS6p%2BiHquaLjS5odG1s.html'),('  岛国无码','/cYcL3NoaXBpbi9saXN0LeWym%2BWbveaXoOeggS5odG1s.html'),('  JVID','/cYcL3NoaXBpbi9saXN0LUpWSUQuaHRtbA%3D%3D.html'),('  SM调教','/cYcL3NoaXBpbi9saXN0LVNN6LCD5pWZLmh0bWw%3D%3D.html')],
    'jingpin': [('最新精选','/cYcL2ppbmdwaW4vbGlzdHMuaHRtbA%3D%3D.html'),('  软萌福利姬','/cYcL2ppbmdwaW4vbGlzdC3ova%2FokIznpo%2FliKnlp6wuaHRtbA%3D%3D.html'),('  黑料头条','/cYcL2ppbmdwaW4vbGlzdC3pu5HmlpnlpLTmnaEuaHRtbA%3D%3D.html'),('  明星AI','/cYcL2ppbmdwaW4vbGlzdC3mmI7mmJ9BSS5odG1s.html'),('  人妖伪娘','/cYcL2ppbmdwaW4vbGlzdC3kurrlppbkvKrlqJguaHRtbA%3D%3D.html'),('  onlyfans','/cYcL2ppbmdwaW4vbGlzdC1vbmx5ZmFucy5odG1s.html'),('  探花系列','/cYcL2ppbmdwaW4vbGlzdC3mjqLoirHns7vliJcuaHRtbA%3D%3D.html'),('  主播大秀','/cYcL2ppbmdwaW4vbGlzdC3kuLvmkq3lpKfnp4AuaHRtbA%3D%3D.html'),('  韩国主播','/cYcL2ppbmdwaW4vbGlzdC3pn6nlm73kuLvmkq0uaHRtbA%3D%3D.html')],
    'image': [('卡通动漫','/cYcL3R1cGlhbi9saXN0LeWNoemAmuWKqOa8qy5odG1s.html'),('  亚洲图片','/cYcL3R1cGlhbi9saXN0LeS6mua0suWbvueJhy5odG1s.html'),('  欧美图片','/cYcL3R1cGlhbi9saXN0Leasp%2Be%2BjuWbvueJhy5odG1s.html'),('  偷拍自拍','/cYcL3R1cGlhbi9saXN0LeWBt%2BaLjeiHquaLjS5odG1s.html'),('  乱伦熟女','/cYcL3R1cGlhbi9saXN0LeS5seS8pueGn%2BWlsy5odG1s.html'),('  同性美图','/cYcL3R1cGlhbi9saXN0LeWQjOaAp%2Be%2BjuWbvi5odG1s.html'),('  美腿丝袜','/cYcL3R1cGlhbi9saXN0Lee%2BjuiFv%2BS4neiinC5odG1s.html'),('  辣椒漫画','/cYcL3R1cGlhbi9saXN0Le62jOaApeWKqOa8qy5odG1s.html')],
    'lulu': [('推女郎','/cYcL21laW52L2xpc3Qt5o6o5aWz6YOOLmh0bWw%3D.html'),('  头条女神','/cYcL21laW52L2xpc3Qt5aS05p2h5aWz56WeLmh0bWw%3D.html'),('  3Agirl写真','/cYcL21laW52L2xpc3QtM0FnaXJs5YaZ55yfLmh0bWw%3D.html'),('  推女神','/cYcL21laW52L2xpc3Qt5o6o5aWz56WeLmh0bWw%3D.html'),('  爱蜜社','/cYcL21laW52L2xpc3Qt54ix6Jyc56S%2BLmh0bWw%3D.html'),('  美媛馆新刊','/cYcL21laW52L2xpc3Qt576O5aqb6aaG5paw5YiKLmh0bWw%3D.html'),('  秀人网','/cYcL21laW52L2xpc3Qt56eA5Lq6572RLmh0bWw%3D.html'),('  日本女优','/cYcL21laW52L2xpc3Qt5ZKo6K6v55uG57O7Lmh0bWw%3D.html')],
    'novel': [('家庭乱伦','/cYcL3hpYW9zaHVvL2xpc3Qt5a625bqt5Lmx5LymLmh0bWw%3D.html'),('  武侠古典','/cYcL3hpYW9zaHVvL2xpc3Qt5q2m5L6g5Y%2Bk5YW4Lmh0bWw%3D.html'),('  都市生活','/cYcL3hpYW9zaHVvL2xpc3Qt6YO95biC55Sf5rS7Lmh0bWw%3D.html'),('  校园春色','/cYcL3hpYW9zaHVvL2xpc3Qt5qCh5Zut5pil6ImyLmh0bWw%3D.html'),('  明星系列','/cYcL3hpYW9zaHVvL2xpc3Qt5piO5pif57O75YiXLmh0bWw%3D.html'),('  午夜怪谈','/cYcL3hpYW9zaHVvL2xpc3Qt5Y2I5aSc5oCq6LCILmh0bWw%3D.html'),('  十大名著','/cYcL3hpYW9zaHVvL2xpc3Qt5Y2B5aSn5ZCN6JGXLmh0bWw%3D.html'),('  长篇连载','/cYcL3hpYW9zaHVvL2xpc3Qt6ZW%2F56%2BH6L%2Be6L29Lmh0bWw%3D.html')],
    'yousheng': [('长篇有声','/cYcL3lvdXNoZW5nL2xpc3Qt6ZW%2F56%2BH5pyJ5aOwLmh0bWw%3D.html'),('  短篇有声','/cYcL3lvdXNoZW5nL2xpc3Qt55%2Bt56%2BH5pyJ5aOwLmh0bWw%3D.html')],
}

# ============================================================
# AES 解密（纯 Python fallback）
# ============================================================
_sbox = [99,124,119,123,242,107,111,197,48,1,103,43,254,215,171,118,202,130,201,125,250,89,71,240,173,212,162,175,156,164,114,192,183,253,147,38,54,63,247,204,52,165,229,241,113,216,49,21,4,199,35,195,24,150,5,154,7,18,128,226,235,39,178,117,9,131,44,26,27,110,90,160,82,59,214,179,41,227,47,132,83,209,0,237,32,252,177,91,106,203,190,57,74,76,88,207,208,239,170,251,67,77,51,133,69,249,2,127,80,60,159,168,81,163,64,143,146,157,56,245,188,182,218,33,16,255,243,210,205,12,19,236,95,151,68,23,196,167,126,61,100,93,25,115,96,129,79,220,34,42,144,136,70,238,184,20,222,94,11,219,224,50,58,10,73,6,36,92,194,211,172,98,145,149,228,121,231,200,55,109,141,213,78,169,108,86,244,234,101,122,174,8,186,120,37,46,28,166,180,198,232,221,116,31,75,189,139,138,112,62,181,102,72,3,246,14,97,53,87,185,134,193,29,158,225,248,152,17,105,217,142,148,155,30,135,233,206,85,40,223,140,161,137,13,191,230,66,104,65,153,45,15,176,84,187,22]
_inv_sbox = [82,9,106,213,48,54,165,56,191,64,163,158,129,243,215,251,124,227,57,130,155,47,255,135,52,142,67,68,196,222,233,203,84,123,148,50,166,194,35,61,238,76,149,11,66,250,195,78,8,46,161,102,40,217,36,178,118,91,162,73,109,139,209,37,114,248,246,100,134,104,152,22,212,164,92,204,93,101,182,146,108,112,72,80,253,237,185,218,94,21,70,87,167,141,157,132,144,216,171,0,140,188,211,10,247,228,88,5,184,179,69,6,208,44,30,143,202,63,15,2,193,175,189,3,1,19,138,107,58,145,17,65,79,103,220,234,151,242,207,206,240,180,230,115,150,172,116,34,231,173,53,133,226,249,55,232,28,117,223,110,71,241,26,113,29,41,197,137,111,183,98,14,170,24,190,27,252,86,62,75,198,210,121,32,154,219,192,254,120,205,90,244,31,221,168,51,136,7,199,49,177,18,16,89,39,128,236,95,96,81,127,169,25,181,74,13,45,229,122,159,147,201,156,239,160,224,59,77,174,42,245,176,200,235,187,60,131,83,153,97,23,43,4,126,186,119,214,38,225,105,20,99,85,33,12,125]
_rcon = [0,1,2,4,8,16,32,64,128,27,54]

def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1: p ^= a
        hi = a & 0x80; a = ((a << 1) & 0xff) ^ (0x1b if hi else 0); b //= 2
    return p

def _expand_key(k):
    Nk = len(k) // 4; Nr = Nk + 6; w = [list(k[i:i+4]) for i in range(0, len(k), 4)]
    for i in range(Nk, 4 * (Nr + 1)):
        t = w[i - 1][:]
        if i % Nk == 0:
            t = [_sbox[x] for x in t[1:] + t[:1]]; t[0] ^= _rcon[i // Nk]
        elif Nk > 6 and i % Nk == 4:
            t = [_sbox[x] for x in t]
        w.append([w[i - Nk][j] ^ t[j] for j in range(4)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(Nr + 1)], Nr

def _aes_block_decrypt(block, key):
    rks, Nr = _expand_key(key)
    s = [[block[4 * c + r] for c in range(4)] for r in range(4)]
    def _add_rk(s, rk):
        for c in range(4):
            for r in range(4): s[r][c] ^= rk[4 * c + r]
    def _inv_sub(s):
        for r in range(4):
            for c in range(4): s[r][c] = _inv_sbox[s[r][c]]
    def _inv_shift(s):
        s[1] = s[1][-1:] + s[1][:-1]; s[2] = s[2][-2:] + s[2][:-2]; s[3] = s[3][-3:] + s[3][:-3]
    def _inv_mix(s):
        for c in range(4):
            a = [s[r][c] for r in range(4)]
            s[0][c] = _gmul(a[0],14) ^ _gmul(a[1],11) ^ _gmul(a[2],13) ^ _gmul(a[3],9)
            s[1][c] = _gmul(a[0],9) ^ _gmul(a[1],14) ^ _gmul(a[2],11) ^ _gmul(a[3],13)
            s[2][c] = _gmul(a[0],13) ^ _gmul(a[1],9) ^ _gmul(a[2],14) ^ _gmul(a[3],11)
            s[3][c] = _gmul(a[0],11) ^ _gmul(a[1],13) ^ _gmul(a[2],9) ^ _gmul(a[3],14)
    _add_rk(s, rks[Nr])
    for rnd in range(Nr - 1, 0, -1):
        _inv_shift(s); _inv_sub(s); _add_rk(s, rks[rnd]); _inv_mix(s)
    _inv_shift(s); _inv_sub(s); _add_rk(s, rks[0])
    return bytes(s[r][c] for c in range(4) for r in range(4))

def _aes_cbc_decrypt(ct, key, iv):
    out = b''; prev = iv
    for i in range(0, len(ct), 16):
        block = ct[i:i + 16]
        dec = _aes_block_decrypt(block, key)
        out += bytes(a ^ b for a, b in zip(dec, prev)); prev = block
    pad = out[-1]
    if 1 <= pad <= 16 and out.endswith(bytes([pad]) * pad):
        out = out[:-pad]
    return out

def _py_aes_decrypt(ciphertext):
    """AES-CBC 解密。明文/URL/中文直接返回。"""
    if not ciphertext or not isinstance(ciphertext, str):
        return ciphertext
    ciphertext = unquote(ciphertext).strip()
    if ciphertext.startswith(('http://', 'https://')):
        return ciphertext
    if re.search(r'[\u4e00-\u9fff]', ciphertext):
        return ciphertext
    key = _AES_KEY.encode('utf-8')
    iv = _AES_IV.encode('utf-8')
    try:
        raw = ciphertext + '=' * ((4 - len(ciphertext) % 4) % 4)
        ct = base64.b64decode(raw)
        if ct.startswith(b'Salted__') and len(ct) > 16:
            ct = ct[16:]
        try:
            from Crypto.Cipher import AES
            from Crypto.Util.Padding import unpad
            out = unpad(AES.new(key, AES.MODE_CBC, iv).decrypt(ct), 16)
        except Exception:
            out = _aes_cbc_decrypt(ct, key, iv)
        txt = out.decode('utf-8', 'ignore').strip().strip('"').strip("'")
        return txt if txt else ciphertext
    except Exception:
        return ciphertext

def _batch_decrypt(enc_list):
    if not enc_list:
        return {}
    return {enc: _py_aes_decrypt(enc) for enc in enc_list}

# ============================================================
# 域名发现
# ============================================================
def _http_get_final_url(url, timeout=5):
    """GET 跟跳转，返回 (最终URL, 状态码, 文本)。截断页有内容也算可用。"""
    try:
        if requests is not None:
            r = requests.get(url, headers={'User-Agent': U}, timeout=timeout, allow_redirects=True)
            r.encoding = 'utf-8'
            return r.url, r.status_code, r.text
    except Exception:
        pass
    try:
        import urllib.request, http.client
        req = urllib.request.Request(url, headers={'User-Agent': U})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.geturl(), r.status, r.read().decode('utf-8', 'ignore')
        except http.client.IncompleteRead as e:
            return url, 200, (e.partial or b'').decode('utf-8', 'ignore')
    except Exception:
        return '', 0, ''


def _valid_home(text):
    return bool(text) and 'video-item' in text and 'enter-content' not in text


def _race_fetch(path, hosts, deadline_secs=9, validate=None):
    """并行竞速同一路径，第一个有效响应胜出；总时限封顶，输家线程 daemon 不拖壳。"""
    validate = validate or (lambda t: bool(t) and 'enter-content' not in t)
    result = {}
    lock = threading.Lock()
    def worker(h):
        remain = deadline - time.time()
        if remain <= 0.5:
            return
        final_url, code, text = _http_get_final_url(h + path, timeout=min(6, remain))
        # 域名轮换：旧域名跳到新域名入口页时，顺最终域名重试同一业务路径
        if code == 200 and text and 'enter-content' in text and final_url:
            parsed0 = urlparse(final_url)
            if parsed0.netloc and parsed0.netloc not in h:
                remain = deadline - time.time()
                if remain > 0.5:
                    new_host = f'{parsed0.scheme}://{parsed0.netloc}'
                    final_url, code, text = _http_get_final_url(
                        new_host + path, timeout=min(6, remain))
        if code == 200 and validate(text):
            parsed = urlparse(final_url or h)
            host = f'{parsed.scheme}://{parsed.netloc}' if parsed.netloc else h
            with lock:
                if 'text' not in result:
                    result['host'] = host
                    result['text'] = text
    deadline = time.time() + deadline_secs
    threads = []
    for h in hosts:
        t = threading.Thread(target=worker, args=(h,), daemon=True)
        t.start(); threads.append(t)
    while time.time() < deadline:
        if 'text' in result:
            break
        time.sleep(0.05)
    if 'text' in result:
        return result['host'], result['text']
    _DIAG['msg'] = '域名竞速超时/全挂: ' + ','.join(hosts)
    return '', ''


def _discover_domain(candidates=None, timeout=9):
    """自动挡并行竞速：直接探真实首页，video-item 才算活，入口页不算。"""
    candidates = candidates or _DOMAIN_CANDIDATES
    if _HOST_CACHE['host'] and time.time() - _HOST_CACHE['ts'] < _DOMAIN_CACHE_TTL:
        return _HOST_CACHE['host']
    host, _ = _race_fetch('/index/home.html', candidates, deadline_secs=timeout, validate=_valid_home)
    if host:
        _HOST_CACHE['host'] = host; _HOST_CACHE['ts'] = time.time()
        return host
    return candidates[0] if candidates else 'https://www.v4j0e.cc'


# ============================================================
# Spider
# ============================================================
class Spider(_B):

    # ---------- 初始化 ----------
    def __init__(self):
        super().__init__()
        self.name = 'R3E2O'
        self.host = ''
        self.headers = {'User-Agent': U}
        try:
            self.session = requests.Session() if requests is not None else None
            if self.session is not None:
                self.session.headers.update(self.headers)
        except Exception:
            self.session = None
        self.cache = {}
        self._host_ts = 0

    def _ensure_host(self):
        if self.host and (time.time() - self._host_ts) < _DOMAIN_CACHE_TTL:
            return self.host
        self.host = _discover_domain()
        self._host_ts = time.time()
        return self.host

    def init(self, extend=''):
        # init 不联网（旧版 init 串行探域名+抓首页，移动网超时叠乘被壳杀=没内容）
        if extend and extend.startswith('http'):
            self.host = extend.rstrip('/')
            self._host_ts = time.time()
            _HOST_CACHE['host'] = self.host; _HOST_CACHE['ts'] = self._host_ts
        elif _HOST_CACHE['host']:
            self.host = _HOST_CACHE['host']; self._host_ts = _HOST_CACHE['ts']
        try:
            all_names = list({n for items in ZONE_SUB.values() for n, u in items})
            if all_names:
                dec = _batch_decrypt(all_names)
                for zone in ZONE_SUB:
                    ZONE_SUB[zone] = [(dec.get(n, n), u) for n, u in ZONE_SUB[zone]]
        except Exception:
            pass

    def getName(self):
        return self.name

    def isVideoFormat(self, url):
        if not url: return False
        if url.startswith(('novel://', 'text://', 'pics://')):
            return False
        return '.m3u8' in url or '.mp4' in url or '.ts' in url

    def manualVideoCheck(self):
        return False

    # ---------- 请求辅助 ----------
    def _get(self, u):
        """竞速 GET：已知活域名先试（6秒封顶），失败再全候选并行竞速（9秒封顶）。"""
        if u.startswith(('http://', 'https://')):
            parsed = urlparse(u)
            path = parsed.path + (('?' + parsed.query) if parsed.query else '')
            # 已是当前活域名或外部详情链：先直取
            final_url, code, text = _http_get_final_url(u, timeout=6)
            if code == 200 and text and 'enter-content' not in text:
                if parsed.netloc and self.host and parsed.netloc in self.host:
                    pass
                return text
            if not path.startswith('/cYc') and '/index/' not in path:
                return text if text and 'enter-content' not in text else ''
        else:
            path = u if u.startswith('/') else '/' + u
        hosts = []
        if self.host:
            hosts.append(self.host)
            final_url, code, text = _http_get_final_url(self.host + path, timeout=6)
            if code == 200 and text and 'enter-content' not in text:
                return text
            self.host = ''; self._host_ts = 0
            _HOST_CACHE['host'] = ''; _HOST_CACHE['ts'] = 0
        for c in _DOMAIN_CANDIDATES:
            if c not in hosts:
                hosts.append(c)
        validate = _valid_home if path.startswith('/index/home') else None
        host, text = _race_fetch(path, hosts, deadline_secs=9, validate=validate)
        if host:
            self.host = host; self._host_ts = time.time()
            _HOST_CACHE['host'] = host; _HOST_CACHE['ts'] = self._host_ts
            return text
        return ''

    def _diag_card(self):
        return {'vod_id': 'diag://sise', 'vod_name': '四色域名连不上（移动直连被拦或域名又轮换）',
                'vod_pic': '', 'vod_remarks': _DIAG.get('msg', '')[:120]}

    def _abs(self, u):
        """相对路径转绝对路径。"""
        if not u: return ''
        u = unquote(u).replace('\\/', '/')
        if u.startswith(('http://', 'https://')): return u
        if u.startswith('//'): return 'https:' + u
        return self.host + u if u.startswith('/') else self.host + '/' + u

    def _proxy(self, kind, url):
        try:
            ext = '&f=cover.jpg' if kind == 'img' else ''
            return self.getProxyUrl() + '&kind=' + kind + '&url=' + quote(url, safe='') + ext
        except:
            return url

    def _image(self, path):
        return self._proxy('img', IMG_HOST + path) if path else ''

    def _pic(self, path):
        if not path: return ''
        if path.startswith(('http://', 'https://')):
            return self._proxy('img', path)
        if path.startswith('//'):
            return self._proxy('img', 'https:' + path)
        return self._image(path if path.startswith('/') else '/' + path)

    # ---------- AES 解密辅助 ----------
    @staticmethod
    def _decrypt(text):
        return _py_aes_decrypt(text)

    # ---------- URL 路径处理 ----------
    def _cyc_page_path(self, path, pg):
        """cYc 开头的 base64 路径翻页。"""
        try: pg = int(pg)
        except: pg = 1
        if pg <= 1 or not path.startswith('/cYc') or not path.endswith('.html'):
            return path
        enc = unquote(path[4:-5])
        enc += '=' * ((4 - len(enc) % 4) % 4)
        raw = base64.b64decode(enc).decode('utf-8')
        if raw.endswith('.html'):
            raw = raw[:-5] + '-' + str(pg) + '.html'
        out = base64.b64encode(raw.encode('utf-8')).decode('utf-8')
        return '/cYc' + quote(out, safe='') + '.html'

    def _extract_vod_id(self, href):
        """从链接提取 vod_id。"""
        href = str(href or '').strip()
        m = re.search(r'(/cYc[^\s"\'<>]+\.html)', href)
        if m: return m.group(1)
        m = re.search(r'(/detail/[^/?#]+)', href)
        if m: return m.group(1)
        m = re.search(r'/(\d+)\.html', href)
        if m: return m.group(1)
        return href

    def _probe_m3u8(self, url):
        """Range 只取前 4KB，确认含 #EXTM3U 才算真能播。探活失败（网络问题）时放行，不拦播放。"""
        if not url or '.m3u8' not in url:
            return True
        try:
            headers = {'User-Agent': U, 'Referer': self.host + '/', 'Range': 'bytes=0-4095'}
            if self.session is not None:
                r = self.session.get(url, headers=headers, timeout=5, allow_redirects=True)
                if r.status_code in (200, 206) and '#EXTM3U' in r.text:
                    return True
                if r.status_code in (200, 206):
                    return False
                return True
            import urllib.request
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=5) as rr:
                return '#EXTM3U' in rr.read(4096).decode('utf-8', 'ignore')
        except Exception:
            return True

    # ---------- mp3 提取 ----------
    def _extract_mp3(self, h):
        """从 HTML 提取 mp3 链接。"""
        if not h: return ''
        # 明文 mp3
        m = re.search(r'https?://[^\"\'\s<>]+\.mp3(?:\?[^\"\'\s<>]*)?', h, re.I)
        if m: return unquote(m.group(0).replace('\\/', '/'))
        # src/data-src 中的 mp3
        for p in [r'(?:src|data-src|href)=[\"\']([^\"\']+\.mp3[^\"\']*)',
                  r'playUrl\s*=\s*[\"\']([^\"\']+\.mp3[^\"\']*)']:
            m = re.search(p, h, re.I)
            if m: return self._abs(m.group(1))
        return ''

    # ---------- 小说解析 ----------
    def _novel_result_from_html(self, h, fallback_title='小说阅读'):
        """从章节页提取小说内容，返回 novel:// 格式。"""
        title = fallback_title or '小说阅读'
        for ptn in [r'class="novel-detail-title[^"]*"[^>]*title="([^"]+)"',
                     r'class="novel-nav-bar-title[^"]*"[^>]*title="([^"]+)"',
                     r'class="common-detail-title[^"]*"[^>]*title="([^"]+)"',
                     r'<title>([^<]+)</title>']:
            tm = re.search(ptn, h, re.S)
            if tm:
                title = _py_aes_decrypt(tm.group(1).strip()) or title
                break
        # 优先 novel-detail-content，兜底任意 data-content
        cm = re.search(r'class="novel-detail-content"[^>]*data-content="([^"]+)"', h, re.S)
        if not cm:
            cm = re.search(r'data-content="([^"]+)"', h)
        if not cm:
            return None
        text = _py_aes_decrypt(cm.group(1).strip())
        if not text or text == cm.group(1).strip():
            return None
        text = re.sub(r'<br\s*/?>', '\n', text, flags=re.I)
        text = re.sub(r'</p\s*>', '\n', text, flags=re.I)
        text = re.sub(r'<[^>]+>', '', text)
        lines = [x.strip() for x in text.split('\n') if x.strip()]
        content = '\u3000\u3000' + '\n\n\u3000\u3000'.join(lines) if lines else text.strip()
        if not content.strip():
            return None
        return {'parse': 0, 'url': 'novel://' + json.dumps({'title': title, 'content': content}, ensure_ascii=False), 'header': {}}

    # ---------- 列表解析（通用） ----------
    def _parse_video_items(self, h):
        """视频列表解析。"""
        v, enc = [], {}
        for m in re.finditer(r'<a[^>]*class="video-item"[^>]*href="([^"]+)"[^>]*>', h, re.S):
            href = m.group(1)
            end = h.find('</a>', m.end())
            inner = h[m.end():end] if end > 0 else ''
            tm = re.search(r'class="video-item-title[^"]*"[^>]*title="([^"]*)"', inner)
            raw_title = _py_aes_decrypt(tm.group(1).strip()) if tm else ''
            im = re.search(r'data-base64="([^"]+)"', inner)
            img = self._image(im.group(1)) if im else ''
            dm = re.search(r'class="video-item-date"[^>]*>([^<]+)', inner)
            date = dm.group(1).strip() if dm else ''
            enc[href] = raw_title
            v.append({'vod_id': href, 'vod_name': raw_title, 'vod_pic': img, 'vod_remarks': date})
        if enc:
            dec = _batch_decrypt(list(enc.values()))
            for item in v:
                k = enc[item['vod_id']]
                item['vod_name'] = dec.get(k, k).lstrip('_').strip()
                self.cache[item['vod_id']] = {'name': item['vod_name'], 'pic': item['vod_pic']}
        return v

    def _parse_image_items(self, h):
        """图片列表解析。"""
        v, seen = [], set()
        for m in re.finditer(r'<a[^>]*class="[^"]*video-item[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h, re.S):
            href, inner = m.group(1), m.group(2)
            title = ''
            tm = re.search(r'class="[^"]*video-item-title[^"]*"[^>]*title="([^"]*)"', inner, re.S)
            if tm: title = _py_aes_decrypt(tm.group(1).strip())
            if not title:
                tm = re.search(r'class="[^"]*video-item-title[^"]*"[^>]*>(.*?)</div>', inner, re.S)
                if tm: title = _py_aes_decrypt(re.sub(r'<[^>]+>', '', tm.group(1)).strip())
            pic = ''
            im = re.search(r'data-pic-base64="([^"]+)"', inner, re.S)
            if im: pic = self._pic(im.group(1).strip())
            dm = re.search(r'class="[^"]*video-item-date[^"]*"[^>]*>([^<]+)', inner, re.S)
            date = dm.group(1).strip() if dm else ''
            if href and title:
                key = self._abs(href) if not href.startswith('http') else href
                if key not in seen:
                    seen.add(key)
                    v.append({'vod_id': href, 'vod_name': title, 'vod_pic': pic, 'vod_remarks': date})
                    self.cache[href] = {'name': title, 'pic': pic}
        return v

    def _parse_novel_items(self, h):
        """小说/有声列表解析。"""
        v, seen = [], set()
        for m in re.finditer(r'<a[^>]*class="[^"]*novel-item[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', h, re.S):
            href, inner = m.group(1), m.group(2)
            title = ''
            tm = re.search(r'class="[^"]*novel-item-title[^"]*"[^>]*title="([^"]*)"', inner, re.S)
            if tm: title = _py_aes_decrypt(tm.group(1).strip())
            if not title:
                tm = re.search(r'class="[^"]*novel-item-title[^"]*"[^>]*>(.*?)</div>', inner, re.S)
                if tm: title = _py_aes_decrypt(re.sub(r'<[^>]+>', '', tm.group(1)).strip())
            dm = re.search(r'class="[^"]*novel-item-date[^"]*"[^>]*>([^<]+)', inner, re.S)
            date = dm.group(1).strip() if dm else ''
            if href and title:
                key = self._abs(href) if not href.startswith('http') else href
                if key not in seen:
                    seen.add(key)
                    v.append({'vod_id': href, 'vod_name': title, 'vod_pic': self.host + '/assets/images/cover-default.png', 'vod_remarks': date})
                    self.cache[href] = {'name': title, 'pic': self.host + '/assets/images/cover-default.png'}
        return v

    def _parse_items(self, h, zone_type):
        """按区域类型分派解析器。"""
        if zone_type in ('juqing', 'shipin', 'jingpin'):
            return self._parse_video_items(h)
        elif zone_type in ('image', 'lulu'):
            return self._parse_image_items(h)
        elif zone_type in ('novel', 'yousheng'):
            return self._parse_novel_items(h)
        return self._parse_video_items(h)

    # ========== 标准接口 ==========

    def homeContent(self, filter=False):
        flt = {}
        for c in CLASSES:
            zone = c['type_id']
            items = ZONE_SUB.get(zone, [])
            flt[zone] = [{'key': 'z', 'name': '子分类', 'value': [{'n': n, 'v': u} for n, u in items]}]
        return {'class': CLASSES, 'filters': flt}

    def homeVideoContent(self):
        try:
            h = self._get('/index/home.html')
            if not h or 'enter-content' in h:
                return {'list': [self._diag_card()]}
            cards = self._parse_items(h, 'juqing')
            if not cards:
                cards = self._parse_items(h, 'image')
            return {'list': cards}
        except Exception as e:
            self.log(f'homeVideoContent error: {e}')
            return {'list': []}

    def categoryContent(self, tid, pg=1, filter=False, extend=None):
        try:
            pg = int(str(pg))
        except:
            pg = 1
        try:
            zone = str(tid)
            sub_list = ZONE_SUB.get(zone, [])
            path = sub_list[0][1] if sub_list else ''
            if extend and 'z' in extend:
                for n, u in sub_list:
                    if u == extend['z'] or n.strip() == extend['z']:
                        path = u; break
            if not path:
                return {'list': [], 'page': pg, 'pagecount': 1}

            if zone in ('juqing', 'shipin', 'jingpin'):
                url = path
                if pg > 1:
                    url += ('&page=' if '?' in url else '?page=') + str(pg)
            else:
                url = self._cyc_page_path(path, pg)

            h = self._get(url)
            if not h or 'enter-content' in h:
                return {'list': [self._diag_card()] if pg == 1 else [], 'page': pg, 'pagecount': pg}
            cards = self._parse_items(h, zone)

            if zone in ('juqing', 'shipin', 'jingpin'):
                pagecount = 999 if cards else pg
            else:
                pagecount = pg
                m = re.search(r'(\d+)\s*/\s*(\d+)', h)
                if m:
                    try: pagecount = int(m.group(2))
                    except: pagecount = 999 if cards else pg
                elif cards:
                    pagecount = max(pg + 1, 999)

            return {'list': cards, 'page': pg, 'pagecount': pagecount, 'limit': len(cards), 'total': len(cards)}
        except Exception as e:
            self.log(f'categoryContent error: {e}')
            return {'list': [], 'page': pg, 'pagecount': pg}

    def detailContent(self, ids):
        try:
            play_url = str(ids[0])
            if not play_url.startswith('http') and not play_url.startswith('/'):
                play_url = '/' + play_url

            cached = self.cache.get(play_url, {})
            if not cached and play_url.startswith(self.host):
                cached = self.cache.get(play_url[len(self.host):], {})

            title = cached.get('name', '')
            img = cached.get('pic', '')

            h = self._get(play_url)
            if not h:
                return {'list': []}

            # 标题
            if not title:
                for pattern in [
                    r'<h1[^>]*>(.*?)</h1>',
                    r'<title>([^<]+)</title>',
                    r'class="[^"]*dec-ti[^"]*"[^>]*title="([^"]+)"',
                    r'class="video-item-title[^"]*"[^>]*title="([^"]+)"',
                    r'class="tupian-detail-title"[^>]*>.*?title="([^"]+)"',
                    r'class="common-detail-title[^"]*"[^>]*title="([^"]+)"',
                ]:
                    m = re.search(pattern, h, re.S)
                    if m:
                        raw = re.sub(r'<[^>]+>', '', m.group(1)).strip()
                        title = _py_aes_decrypt(raw)
                        if title: break
                if not title:
                    title = play_url

            # 图片详情页
            if 'tupian-detail-content' in h or 'videopic lazy' in h:
                pics = []
                for m in re.finditer(r'data-pic-base64="([^"]+)"', h):
                    pic = self._pic(m.group(1).strip())
                    if pic and pic not in pics:
                        pics.append(pic)
                if pics:
                    return {'list': [{'vod_id': play_url, 'vod_name': title, 'vod_pic': pics[0],
                        'vod_year': '', 'vod_area': '', 'vod_remarks': '',
                        'vod_actor': '', 'vod_director': '', 'vod_content': '',
                        'vod_play_from': '图片集', 'vod_play_url': '图片集$' + 'pics://' + '&&'.join(pics)}]}

            # 有声详情页优先找 mp3
            mp3 = self._extract_mp3(h)
            if mp3:
                return {'list': [{'vod_id': mp3, 'vod_name': title, 'vod_pic': img,
                    'vod_year': '', 'vod_area': '', 'vod_remarks': '',
                    'vod_actor': '', 'vod_director': '', 'vod_content': '',
                    'vod_play_from': '有声', 'vod_play_url': '有声$' + mp3}]}

            # 小说/有声目录页
            if 'novel-chapter' in h or 'novel-item-wrap' in h or 'common-detail' in h:
                chapter_url = ''
                # 优先匹配 novel-chapter-item 的 href（class 含 chapter，href 是 base64 路径）
                m = re.search(r'class="novel-chapter-item"[^>]*href="([^"]+)"', h)
                if not m:
                    m = re.search(r'href="([^"]*chapter[^"]*)"', h)
                if not m:
                    # "开始收听" 按钮
                    m = re.search(r'href="([^"]+)"[^>]*>.*?开始收听', h, re.S)
                if m:
                    chapter_url = self._abs(m.group(1))
                if chapter_url:
                    return {'list': [{'vod_id': chapter_url, 'vod_name': title, 'vod_pic': img,
                        'vod_year': '', 'vod_area': '', 'vod_remarks': '',
                        'vod_actor': '', 'vod_director': '', 'vod_content': '',
                        'vod_play_from': '阅读', 'vod_play_url': '阅读$' + chapter_url}]}

            # 封面
            if not img:
                for pattern in [
                    r'<meta[^>]*property="og:image"[^>]*content="([^"]+)"',
                    r'<img[^>]*data-base64="([^"]+)"',
                    r'data-original="([^"]+)"',
                ]:
                    m = re.search(pattern, h)
                    if m:
                        img_raw = _py_aes_decrypt(m.group(1))
                        if img_raw: img = self._pic(img_raw)
                        break

            # 视频 m3u8
            vm = re.search(r"var video\s*=\s*decodeString\('([^']+)'\)", h)
            hm = re.search(r"var m3u8_host\s*=\s*decodeString\('([^']+)'\)", h)
            src = ''
            if vm and hm:
                try: vpath = base64.b64decode(vm.group(1)).decode()
                except: vpath = ''
                try: hurl = base64.b64decode(hm.group(1)).decode()
                except: hurl = ''
                if hurl and vpath:
                    src = self._proxy('hls', hurl.rstrip('/') + '/' + vpath.lstrip('/'))

            pf = ['线路1']
            pu = ['线路1$' + src] if src else ['线路1$' + play_url]
            return {'list': [{'vod_id': play_url, 'vod_name': title, 'vod_pic': img,
                'vod_year': '', 'vod_area': '', 'vod_remarks': '',
                'vod_actor': '', 'vod_director': '', 'vod_content': '',
                'vod_play_from': '$$$'.join(pf), 'vod_play_url': '$$$'.join(pu)}]}
        except Exception as e:
            self.log(f'detailContent error: {e}')
            return {'list': []}

    def playerContent(self, flag, id, vipFlags=None):
        try:
            # 图片集
            if id.startswith('pics://'):
                return {'parse': 0, 'url': id, 'header': {'User-Agent': U, 'Referer': self.host + '/'}}

            # 直链视频/音频（m3u8 先 Range 探一下，确认含 #EXTM3U 再给）
            if id and ('.m3u8' in id or '.mp4' in id or id.lower().split('?', 1)[0].endswith('.mp3')):
                if '.m3u8' in id:
                    real = id
                    try:
                        from urllib.parse import parse_qs
                        if 'url=' in id:
                            real = unquote(parse_qs(urlparse(id).query).get('url', [id])[0])
                    except Exception:
                        pass
                    if not self._probe_m3u8(real):
                        return {'url': ''}
                return {'parse': 0, 'url': id, 'header': {'User-Agent': U, 'Referer': self.host + '/'}}

            # 小说/有声章节页
            if id.startswith(('http://', 'https://')):
                try:
                    h = self._get(id)
                    # 有声：优先找 mp3
                    mp3 = self._extract_mp3(h)
                    if mp3:
                        return {'parse': 0, 'url': mp3, 'header': {'User-Agent': U, 'Referer': id}}
                    # 小说：提取正文
                    nr = self._novel_result_from_html(h)
                    if nr:
                        return nr
                except Exception as e:
                    self.log(f'playerContent fetch error: {e}')

            # 兜底：走 detailContent 取第一条线路
            d = self.detailContent([id])
            if d and d.get('list'):
                us = d['list'][0].get('vod_play_url', '').split('$$$')
                if us:
                    f = us[0]
                    url = f.split('$', 1)[1] if '$' in f else f
                    return {'parse': 0, 'url': url, 'header': {'User-Agent': U, 'Referer': self.host + '/'}}
            return {'url': ''}
        except Exception as e:
            self.log(f'playerContent error: {e}')
            return {'url': ''}

    def searchContent(self, key, quick=False, pg=1):
        try:
            # 通用搜索：遍历所有区域
            for zone in ['juqing', 'shipin', 'jingpin']:
                sub_list = ZONE_SUB.get(zone, [])
                if not sub_list: continue
                path = sub_list[0][1]
                # 搜索 URL 模式
                search_url = path
                if '?' in search_url:
                    search_url += '&keyword=' + quote(key)
                else:
                    search_url += '?keyword=' + quote(key)
                h = self._get(search_url)
                if h and 'enter-content' not in h:
                    cards = self._parse_items(h, zone)
                    if cards:
                        return {'list': cards, 'page': int(pg), 'pagecount': 1}
            return {'list': [], 'page': int(pg), 'pagecount': 1}
        except Exception as e:
            self.log(f'searchContent error: {e}')
            return {'list': [], 'page': int(pg)}

    def proxy(self, param):
        return self.localProxy(param)

    def localProxy(self, param):
        try:
            raw = (param or {}).get('url', '')
            kind = (param or {}).get('kind', '')
            url = unquote(raw)
            if not url.startswith(('https://', 'http://')):
                return [404, 'text/plain', b'']
            headers = {'User-Agent': U, 'Referer': (self.host or 'https://www.v4j0e.cc') + '/'}
            # 图床轮换兜底：旧 dt188 链接改新 yidi 试，失败再试另一图床同路径
            urls = [url]
            if kind == 'img':
                for h in _IMG_HOSTS:
                    alt = h + urlparse(url).path
                    if alt not in urls:
                        urls.append(alt)
            r = None
            for u in urls:
                try:
                    if self.session is not None:
                        rr = self.session.get(u, headers=headers, timeout=15)
                        if rr.status_code == 200 and rr.content:
                            r = rr; url = u; break
                    else:
                        import urllib.request
                        req = urllib.request.Request(u, headers=headers)
                        with urllib.request.urlopen(req, timeout=15) as resp:
                            class _R: pass
                            r = _R(); r.status_code = resp.status
                            r.content = resp.read(); r.headers = resp.headers
                            r.text = r.content.decode('utf-8', 'ignore')
                            url = u; break
                except Exception:
                    continue
            if r is None:
                return [502, 'text/plain', b'']
            if kind == 'img':
                text = r.text.strip()
                if text.startswith('data:image/') and ',' in text:
                    meta, payload = text.split(',', 1)
                    return [200, meta[5:meta.index(';')], base64.b64decode(payload)]
                if r.content[:3] == b'\xff\xd8\xff' or r.content[:8].startswith(b'\x89PNG'):
                    return [200, r.headers.get('Content-Type', 'image/jpeg'), r.content]
                return [502, 'text/plain', b'']
            if kind == 'hls':
                # 关键修复：m3u8 里的分片是相对路径（index0.ts），播放器按代理地址解析会取错；
                # 必须把分片和 KEY 全部改成绝对地址并走代理，否则播放器拿不到任何分片 → “没有有效音视频轨道”。
                out = []
                for line in r.text.splitlines():
                    s = line.strip()
                    if s.startswith('#EXT-X-KEY:') or s.startswith('#EXT-X-MAP:'):
                        line = re.sub(r'URI="([^"]+)"', lambda m: 'URI="' + self._proxy('bin', urljoin(url, m.group(1))) + '"', line)
                    elif s and not s.startswith('#'):
                        # 分片地址：相对路径先拼成绝对，再走代理（代理会带 Referer 取）
                        absu = urljoin(url, s)
                        line = self._proxy('bin', absu)
                    out.append(line)
                return [200, 'application/vnd.apple.mpegurl', '\n'.join(out).encode()]
            return [200, r.headers.get('Content-Type', 'application/octet-stream'), r.content]
        except:
            return [500, 'text/plain', b'']
