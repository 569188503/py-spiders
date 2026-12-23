"""pfphkw FongMi TV Python 爬蟲（新版語法）。

接口逆向自 https://m.pfphkw.cn 前端 bundle：
- API 基址 https://mapi.aecjmx.com，POST {ct: AES-CBC 加密的簽名參數}
- 簽名：參數 + client + sjStr 隨機串，規範化 JSON + 密鑰做 MD5
- 響應：AES-CBC 解密後是 base64url 的 gzip，解壓得到 JSON
- 封面：.log 加密圖，經本機代理 AES-CBC 解密後回傳
- 播放：m3u8 密文經本機代理解密（AES-ECB），分片改寫到 ts 域名
分類直接照網站接口原樣，不做二次篩選。
"""

import base64
import gzip
import hashlib
import json
import random
import re
import string
import time
from urllib.parse import urljoin, urlparse

try:
    from base.spider import Spider as BaseSpider
except Exception:
    class BaseSpider(object):
        pass

# ===== TVBox 兼容层(2026-12-23 补): 宿主缺 self.net/proxyUrl 时接管 =====
import time as _ctime
try:
    import requests as _creq
except Exception:
    _creq = None
class _NetCompat(object):
    def __init__(self):
        self._s = _creq.Session() if _creq else None
    def req(self, url, options=None):
        opts = options or {}
        headers = {str(k): str(v) for k, v in (opts.get("headers") or {}).items()}
        method = str(opts.get("method") or "GET").upper()
        timeout = max(1.0, float(opts.get("timeout") or 8000) / 1000.0)
        if self._s is not None:
            kw = {"headers": headers, "timeout": timeout, "verify": False,
                  "allow_redirects": bool(opts.get("redirect", True))}
            if method == "POST":
                data = opts.get("data")
                if str(opts.get("postType") or "").lower() == "json" or isinstance(data, (dict, list)):
                    kw["json"] = data
                elif opts.get("body") is not None:
                    kw["data"] = opts.get("body")
                else:
                    kw["data"] = data
            try:
                r = self._s.request(method, url, **kw)
                return {"code": r.status_code, "content": r.content or b"",
                        "headers": dict(r.headers), "error": ""}
            except Exception as e:
                return {"code": 0, "content": b"", "headers": {}, "error": str(e)}
        # 无 requests 时 urllib 兜底
        try:
            import urllib.request as _ur, json as _json
            body = None
            if method == "POST":
                data = opts.get("data")
                if isinstance(data, (dict, list)):
                    body = _json.dumps(data).encode()
                    headers.setdefault("Content-Type", "application/json")
                elif opts.get("body") is not None:
                    body = opts.get("body")
                    if isinstance(body, str): body = body.encode()
                elif data is not None:
                    body = str(data).encode()
            req = _ur.Request(url, data=body, headers=headers, method=method)
            with _ur.urlopen(req, timeout=timeout) as r:
                return {"code": r.status, "content": r.read(),
                        "headers": dict(r.headers), "error": ""}
        except Exception as e:
            code = getattr(e, "code", 0) or 0
            return {"code": code, "content": b"", "headers": {}, "error": str(e)}
    def sleep(self, ms):
        _ctime.sleep(max(0.0, float(ms or 0) / 1000.0))
def _compat_methods(cls):
    def _install_compat(self):
        if getattr(self, "net", None) is None:
            self.net = _NetCompat()
    def proxyUrl(self, params=None):
        # 宿主基类自带 proxyUrl 时优先用宿主的
        for base in cls.__mro__[1:]:
            m = base.__dict__.get("proxyUrl")
            if m is not None:
                try:
                    got = m(self, params)
                    if got: return got
                except Exception:
                    pass
                break
        base = ""
        try:
            base = self.getProxyUrl() or ""
        except Exception:
            base = ""
        if not base:
            base = "http://127.0.0.1:9978/proxy?do=py"
        if not params:
            return base
        from urllib.parse import urlencode as _ue
        sep = "&" if "?" in base else "?"
        return base + sep + _ue(params)
    def localProxy(self, param):
        try:
            r = self.proxy(dict(param) if isinstance(param, dict) else {})
        except Exception:
            return [500, "text/plain", b"", ""]
        if isinstance(r, (list, tuple)) and len(r) >= 3:
            return [r[0], r[1], r[2], r[3] if len(r) > 3 else ""]
        return [404, "text/plain", b"", ""]
    cls._install_compat = _install_compat
    cls.proxyUrl = proxyUrl
    cls.localProxy = localProxy
    return cls
# ===== 兼容层结束 =====

API_BASE = "https://mapi.aecjmx.com"
CLIENT = "4"
SIGN_SECRET = "KasdasxadanSQPdhhghjtyjttBh"
AES_KEY = b"W$S8PkNEm0zkJKqU"
AES_IV = b"ZV8^Vg!kpYh!uKKh"
M3U8_KEY = b"dvR9K^MZaFA3XQPz"
IMG_KEY = bytes.fromhex("88ce35562a6f085b53a00145444c445f")
IMG_IV = bytes.fromhex("d005d14d7ce6312ae54527a659be2c55")
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/124 Mobile Safari/537.36",
    "Referer": "https://m.pfphkw.cn/",
}

def _gmul(a,b):
    p=0
    for _ in range(8):
        if b&1: p^=a
        hi=a&0x80; a=(a<<1)&0xff
        if hi: a^=0x1b
        b>>=1
    return p
def _gpow(a,e):
    r=1
    while e:
        if e&1: r=_gmul(r,a)
        a=_gmul(a,a); e>>=1
    return r
_SBOX=[]; _INV=[0]*256
for i in range(256):
    inv=0 if i==0 else _gpow(i,254)
    s=inv
    for shift in (1,2,3,4):
        s^=((inv<<shift)|(inv>>(8-shift)))&0xff
    s=(s^0x63)&0xff
    _SBOX.append(s); _INV[s]=i
_RCON=[0x01,0x02,0x04,0x08,0x10,0x20,0x40,0x80,0x1b,0x36]
def _expand(key):
    w=list(key)
    for i in range(4,44):
        t=w[4*(i-1):4*i]
        if i%4==0:
            t=[_SBOX[t[1]]^_RCON[i//4-1],_SBOX[t[2]],_SBOX[t[3]],_SBOX[t[0]]]
        w+=[w[4*(i-4)+j]^t[j] for j in range(4)]
    return [w[16*r:16*r+16] for r in range(11)]
def _add(s,rk): return [s[i]^rk[i] for i in range(16)]
def _shift(s):
    return [s[0],s[5],s[10],s[15],s[4],s[9],s[14],s[3],s[8],s[13],s[2],s[7],s[12],s[1],s[6],s[11]]
def _ishift(s):
    return [s[0],s[13],s[10],s[7],s[4],s[1],s[14],s[11],s[8],s[5],s[2],s[15],s[12],s[9],s[6],s[3]]
def _mix(s):
    o=[0]*16
    for c in range(4):
        a=s[4*c:4*c+4]
        o[4*c]=_gmul(a[0],2)^_gmul(a[1],3)^a[2]^a[3]
        o[4*c+1]=a[0]^_gmul(a[1],2)^_gmul(a[2],3)^a[3]
        o[4*c+2]=a[0]^a[1]^_gmul(a[2],2)^_gmul(a[3],3)
        o[4*c+3]=_gmul(a[0],3)^a[1]^a[2]^_gmul(a[3],2)
    return o
def _imix(s):
    o=[0]*16
    for c in range(4):
        a=s[4*c:4*c+4]
        o[4*c]=_gmul(a[0],14)^_gmul(a[1],11)^_gmul(a[2],13)^_gmul(a[3],9)
        o[4*c+1]=_gmul(a[0],9)^_gmul(a[1],14)^_gmul(a[2],11)^_gmul(a[3],13)
        o[4*c+2]=_gmul(a[0],13)^_gmul(a[1],9)^_gmul(a[2],14)^_gmul(a[3],11)
        o[4*c+3]=_gmul(a[0],11)^_gmul(a[1],13)^_gmul(a[2],9)^_gmul(a[3],14)
    return o
def aes_encrypt_block(key,block):
    rk=_expand(key); s=_add(list(block),rk[0])
    for r in range(1,10):
        s=[_SBOX[b] for b in s]; s=_shift(s); s=_mix(s); s=_add(s,rk[r])
    s=[_SBOX[b] for b in s]; s=_shift(s); s=_add(s,rk[10])
    return bytes(s)
def aes_decrypt_block(key,block):
    rk=_expand(key); s=_add(list(block),rk[10])
    for r in range(9,0,-1):
        s=_ishift(s); s=[_INV[b] for b in s]; s=_add(s,rk[r]); s=_imix(s)
    s=_ishift(s); s=[_INV[b] for b in s]; s=_add(s,rk[0])
    return bytes(s)
def _pad(data):
    n=16-len(data)%16; return data+bytes([n])*n
def _unpad(data):
    n=data[-1]
    return data[:-n] if 1<=n<=16 and data[-n:]==bytes([n])*n else data
def aes_cbc_encrypt(key,iv,data):
    data=_pad(data); out=b''; prev=iv
    for i in range(0,len(data),16):
        blk=bytes(a^b for a,b in zip(data[i:i+16],prev))
        prev=aes_encrypt_block(key,blk); out+=prev
    return out
# ---------- 快速解密: 原生 bridge 优先, T 表纯代码兜底 ----------
# 原纯代码逐块展开密钥只有约 20KB/s, 封面/m3u8 整段解密在手机上超时。
def _word(a,b,c,d): return (a<<24)|(b<<16)|(c<<8)|d
_Td0=[]; _Td1=[]; _Td2=[]; _Td3=[]
for _x in range(256):
    _s=_INV[_x]
    _a,_b,_c,_d=_gmul(_s,14),_gmul(_s,9),_gmul(_s,13),_gmul(_s,11)
    _Td0.append(_word(_a,_b,_c,_d)); _Td1.append(_word(_d,_a,_b,_c))
    _Td2.append(_word(_c,_d,_a,_b)); _Td3.append(_word(_b,_c,_d,_a))
_SRC=[[0,13,10,7],[4,1,14,11],[8,5,2,15],[12,9,6,3]]
_decryptor_cache={}
def _make_decryptor(key):
    rk=_expand(key); rk_im=[None]*11
    for r in range(1,10):
        col=[]
        for c in range(4):
            a=rk[r][4*c:4*c+4]
            col.append(_word(
                _gmul(a[0],14)^_gmul(a[1],11)^_gmul(a[2],13)^_gmul(a[3],9),
                _gmul(a[0],9)^_gmul(a[1],14)^_gmul(a[2],11)^_gmul(a[3],13),
                _gmul(a[0],13)^_gmul(a[1],9)^_gmul(a[2],14)^_gmul(a[3],11),
                _gmul(a[0],11)^_gmul(a[1],13)^_gmul(a[2],9)^_gmul(a[3],14)))
        rk_im[r]=col
    rk10=rk[10]; rk0=rk[0]
    Td0,Td1,Td2,Td3,SRC,INV=_Td0,_Td1,_Td2,_Td3,_SRC,_INV
    def decrypt_ecb_raw(data):
        out=bytearray(len(data))
        for off in range(0,len(data)-15,16):
            s=[data[off+i]^rk10[i] for i in range(16)]
            for r in range(9,0,-1):
                w=[0]*4; rim=rk_im[r]
                for c in range(4):
                    i0,i1,i2,i3=SRC[c]
                    w[c]=Td0[s[i0]]^Td1[s[i1]]^Td2[s[i2]]^Td3[s[i3]]^rim[c]
                s=[(w[c]>>sh)&255 for c in range(4) for sh in (24,16,8,0)]
            sh=_ishift(s)
            for i in range(16):
                out[off+i]=INV[sh[i]]^rk0[i]
        return bytes(out)
    return decrypt_ecb_raw
def _fast_ecb_raw(key,data):
    fn=_decryptor_cache.get(key)
    if fn is None:
        fn=_make_decryptor(key); _decryptor_cache[key]=fn
    return fn(data)

_native={"checked":False,"fn":None}
def _native_candidates():
    cands=[]
    try:
        from java import jclass
        Cipher=jclass("javax.crypto.Cipher")
        SKS=jclass("javax.crypto.spec.SecretKeySpec")
        IPS=jclass("javax.crypto.spec.IvParameterSpec")
        def java_decrypt(mode,key,iv,data):
            c=Cipher.getInstance("AES/%s/PKCS5Padding"%mode)
            if mode=="CBC": c.init(2,SKS(key,"AES"),IPS(iv))
            else: c.init(2,SKS(key,"AES"))
            return bytes(c.doFinal(data))
        cands.append(java_decrypt)
        try:
            from java import jarray,jbyte
            def java_decrypt_jarray(mode,key,iv,data):
                c=Cipher.getInstance("AES/%s/PKCS5Padding"%mode)
                if mode=="CBC": c.init(2,SKS(jarray(jbyte)(key),"AES"),IPS(jarray(jbyte)(iv)))
                else: c.init(2,SKS(jarray(jbyte)(key),"AES"))
                return bytes(c.doFinal(jarray(jbyte)(data)))
            cands.append(java_decrypt_jarray)
        except Exception:
            pass
        try:
            crypto=jclass("com.github.catvod.utils.Crypto")
            for fmt in ("%s","AES/%s/PKCS5Padding"):
                def make_crypto(fmt=fmt):
                    def crypto_decrypt(mode,key,iv,data):
                        out=crypto.aes(fmt%mode,False,base64.b64encode(data).decode(),True,key.hex(),iv.hex() if iv else "",True)
                        return base64.b64decode(out)
                    return crypto_decrypt
                cands.append(make_crypto())
        except Exception:
            pass
    except Exception:
        pass
    return cands
def _native_decrypt(mode,key,iv,data):
    # 首次使用时用已知向量自检, 原生 bridge 不可用/签名对不上就自动回退 T 表
    if not _native["checked"]:
        _native["checked"]=True
        tk=bytes(range(16)); tiv=bytes(range(16,32)); plain=b"0123456789abcdef"
        ct_cbc=aes_cbc_encrypt(tk,tiv,plain)
        ct_ecb=aes_encrypt_block(tk,plain)+aes_encrypt_block(tk,bytes([16])*16)
        for fn in _native_candidates():
            try:
                if fn("CBC",tk,tiv,ct_cbc)==plain and fn("ECB",tk,b"",ct_ecb)==plain:
                    _native["fn"]=fn; break
            except Exception:
                continue
    fn=_native["fn"]
    if fn is None:
        return None
    try:
        return fn(mode,key,iv,data)
    except Exception:
        _native["fn"]=None
        return None

def aes_cbc_decrypt(key,iv,data):
    native=_native_decrypt("CBC",key,iv,data)
    if native is not None:
        return native
    dec=_fast_ecb_raw(key,data)
    if not data:
        return b""
    out=(int.from_bytes(dec,"big")^int.from_bytes(iv+data[:-16],"big")).to_bytes(len(data),"big")
    return _unpad(out)
def aes_ecb_decrypt(key,data):
    native=_native_decrypt("ECB",key,b"",data)
    if native is not None:
        return native
    return _unpad(_fast_ecb_raw(key,data))


def _canon(v):
    if isinstance(v, list):
        return "[" + ",".join(_canon(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ",".join(
            json.dumps(k, ensure_ascii=False) + ":" + _canon(v[k] if v[k] is not None else "")
            for k in sorted(v)
        ) + "}"
    return json.dumps(str(v if v is not None else ""), ensure_ascii=False)


_GLOBAL_CACHE={}

# 专栏/网黄/演员/专区分类快照（2026-12-20 从站内接口拉取；列表内容仍走实时接口）
# 嵌入快照是为了 homeContent 不用连打十几个接口（每个接口 1.5~4 秒）
EXTRA = json.loads('{"modules":[["958529071601029120","探花精选"],["856681132306993152","jk精选"],["499787851200331776","严选-丝袜制服"],["855675762130292736","萝莉少女合集"],["495827963407368192","内地国产佳作"],["894743847411650560","自慰喷水福利姬"],["486412511000571904","官方原创自制AV"],["891591424799150080","AI合集"],["924812247504523264","动漫专辑"],["506356587994677248","岛国精选"],["550955837797564416","网曝门事件"],["526344924453011456","三级片精选"],["486413020553981952","台湾SWAG精选"]],"yellowActors":[["570066850021044224","Nana_taipei"],["570066920321773568","桥本香菜"],["570067030397087744","情深叉喔"],["570066968338165760","饼干姐姐"],["570067029885382656","小欣奈"],["570066925635956736","御梦子 "],["570066951711944704","小敏儿"],["570066954111086592","鸡教练"],["570066861047869440","冉冉学姐"],["570066835043184640","糖心锅锅酱"],["570066796694663168","粉色情人"],["570066798628237312","唐伯虎"],["570066833575178240","小水水"]],"areas":["大陆","欧美","日本","台湾"],"labelClasses":[["425140436386672640","剧情类",[["425140436512501760","强奸"],["425140436529278976","乱伦"],["425140436550250496","胁迫"],["425140436567027712","电话"],["425140436592193536","幻想"],["425140436608970752","贩售推销"],["425140436629942272","勾引"],["425140436646719488","求职面试"],["425140436663496704","婚礼"],["425140436676079616","家政"],["425140436697051136","旅行"],["425140436709634048","运动"],["425140436726411264","店内性交"],["425140436743188480","下跪道歉"],["425140436768354304","科幻"],["425140436780937216","丧礼（未亡人）"],["425140436797714432","性奴"],["431264101889175552","官方自制国产AV"],["438915363854053376","搭讪"],["440305510449377280","破处"],["1340301867640422400","三级片"],["1393788919467737088","企划"],["425140436428615680","中文字幕"],["425140436491530240","偷情出轨"]]],["425140436814491648","角色类",[["425140436873211904","秘书"],["425140436889989120","OL职员"],["425140436906766336","女教师"],["425140436923543552","学生妹"],["425140436936126464","女医生"],["425140436952903680","护士"],["425140436969680896","人妻"],["425140436986458112","女仆"],["425140437020012544","模特、赛车女郎"],["425140437032595456","空姐"],["425140437049372672","女检察官"],["425140437066149888","女警察"],["425140437082927104","服务生、店员"],["425140437099704320","女主播、女主持人"],["425140437116481536","新娘"],["425140437129064448","熟女"],["425140437162618880","援交女、妓女"],["429467740457889792","女儿"],["429494200639909888","妹妹"],["429872048856854528","女友"],["430008743635939328","人妖"],["430282945299443712","运动员"],["430883061257433088","姐姐"],["431677005205565440","技师"],["440041090229956608","女老板"],["425140436827074560","母亲"],["425140436839657472","女上司"]]],["425140437191979008","服装类",[["425140437233922048","白丝袜"],["425140437250699264","彩色丝袜"],["425140437267476480","过膝袜"],["425140437296836608","制服"],["425140437309419520","高跟鞋"],["425140437326196736","眼镜"],["425140437338779648","CosPlay"],["425140437355556864","校服"],["425140437368139776","和服"],["425140437384916992","丧服"],["425140437397499904","泳衣"],["425140437414277120","运动服"],["425140437426860032","紧身皮衣"],["425140437443637248","情趣内衣"],["425140437456220160","裸体围裙"],["429877684298543104","网袜"],["429984378169028608","水手服/JK"],["438934551322652672","双马尾"],["443575458185572352","丁字裤"],["425140437204561920","黑丝袜"],["425140437217144832","肉丝袜"]]],["425140437472997376","玩法类",[["425140437569466368","口交吞精、打手枪"],["425140437586243584","颜射"],["425140437598826496","失禁、放尿"],["425140437615603712","内射"],["425140437628186624","自慰、电动按摩器"],["425140437644963840","拳交"],["425140437657546752","肛交"],["425140437674323968","女体盛宴"],["425140437686906880","女同性恋"],["425140437703684096","乳交"],["425140437716267008","足交"],["429877852435607552","潮喷"],["430143213378695168","油推"],["425140437481385984","换妻"],["425140437498163200","多P淫乱"],["425140437510746112","潮吹"],["425140437527523328","SM调教、束缚"],["425140437540106240","灌肠"],["425140437556883456","凌辱"]]],["425140437733044224","场景类",[["425140437774987264","电梯、楼梯"],["425140437787570176","仓库、车库"],["425140437808541696","地铁、公交车"],["425140437821124608","图书馆"],["425140437837901824","办公室"],["425140437850484736","商店"],["425140437867261952","医院"],["425140437879844864","学校、教室"],["425140437896622080","温泉"],["425140437909204992","游泳池"],["425140437925982208","健身房"],["425140437938565120","监狱"],["425140437955342336","车震"],["425140437967925248","美容院"],["425140437984702464","家中"],["425140437997285376","酒店旅馆"],["425140438014062592","摄影棚"],["425140438026645504","更衣室"],["428795781994737664","厨房"],["430142975037370368","风俗店"],["1696780416100335616","恐怖猎奇"],["425140437741432832","户外"],["425140437758210048","厕所"]]],["425140438039228416","体型类",[["425140438051811328","巨乳"],["425140438068588544","美乳"],["425140438085365760","微乳"],["425140438097948672","娇小"],["425140438114725888","高挑"],["425140438127308800","美肌"],["425140438144086016","白虎"],["425140438160863232","丰满"],["425140438177640448","巨臀"],["425140438190223360","美腿"],["425140438207000576","苗条"],["428790805268492288","美臀"],["430942100318285824","美穴"]]],["425140438042228614","写真类",[["1448900550698467328","Weekly Young Jump"],["1448900494910029824","美媛馆"],["1448900552246165504","Weekly Big Comic Spirits"],["1448900491743330304","蜜桃社"],["1448900549092048896","Young Magazine"],["1448900493421051904","尤物馆"],["1448900541634576384","Bomb.tv"],["1448900488371109888","爱蜜社"],["1448900543232606208","Sabra.net"],["1448900489897836544","尤蜜荟"],["1448900540011380736","Young Champion"],["1448900538383990784","DGC套图"],["1448900535141793792","beautyleg"],["1448900536815321088","YS-Web套图"],["1448900533594095616","模范学院"],["1448900530511282176","飞图网"],["1448900532021231616","激萌文化"],["1448900528841949184","顽味生活"],["1448900527105507328","糖果画报"],["1448900525423591424","治愈系"],["1448900522114285568","秀人网"],["1448900523712315392","影私荟"],["1448900517676711936","星乐园"],["1448900520419786752","花の颜"],["1448900512802930688","御女郎"],["1448900514535178240","嗲囡囡"],["1448900516145790976","优星馆"],["1448900511091654656","克拉女神"],["1448900507937538048","魅妍社"],["1448900509518790656","头条女神"],["1448900506276593664","推女神"],["1448900504770838528","青豆客"],["1448900501553807360","爱尤物"],["1448900503164420096","尤果网"],["1448900500056440832","兔几盟"],["1448900555630968832","Weekly Playboy"],["1448900498315804672","推女郎"],["1448900553965830144","@misty"],["1448900496461922304","波萝社"]]],["1822878272040603648","风格类",[["1822878480354770944","少女"],["1822878451057557504","萝莉"],["1822878534188662784","熟 女"],["1822878506753720320","御姐"]]]]}')

_BANNED = ("萝莉", "少女", "学生", "校服", "水手服", "学校", "教室", "校园", "未成年", "幼女", "jk", "JK")
def _banned_name(name):
    n = str(name or "")
    return any(w in n for w in _BANNED)

@_compat_methods
class Spider(BaseSpider):
    def __init__(self):
        try:
            super(Spider, self).__init__()
        except Exception:
            pass
        self.options = {}
        self.api_base = API_BASE
        self._config = _GLOBAL_CACHE.get(("config", self.api_base))
        self._groups = _GLOBAL_CACHE.get(("groups", self.api_base))
        self._install_compat()

    def init(self, extend=""):
        self._install_compat()
        self.options = {}
        if isinstance(extend, dict):
            self.options = extend
        elif extend:
            try:
                self.options = json.loads(extend)
            except Exception:
                self.options = {}
        if not isinstance(self.options, dict):
            self.options = {}
        self.api_base = str(self.options.get("api") or API_BASE).rstrip("/")
        self._config = _GLOBAL_CACHE.get(("config", self.api_base))
        self._groups = _GLOBAL_CACHE.get(("groups", self.api_base))

    def _diag(self, why=""):
        return {"vod_id": "diag@pfphkw", "vod_name": "⚠️ 暂无内容（点开看原因）",
                "vod_pic": "", "vod_remarks": "诊断",
                "vod_content": "pfphkw 接口没返回数据。%s 常见原因：移动网络打不开接口域名、"
                               "站点临时故障。换网络/挂 VPN 后重试。" % why}

    # ---------- 接口 ----------
    def api(self, path, params=None, deadline_s=11):
        last = None
        _deadline = time.time() + deadline_s
        for _try in range(3):
            try:
                body = dict(params or {})
                body["client"] = CLIENT
                body = {k: v for k, v in body.items() if v is not None}
                body["sjStr"] = "".join(
                    random.choice(string.ascii_letters + string.digits) for _ in range(16)
                )
                body["sign"] = hashlib.md5((_canon(body) + SIGN_SECRET).encode()).hexdigest()
                plain = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
                ct = base64.b64encode(aes_cbc_encrypt(AES_KEY, AES_IV, plain)).decode()
                resp = self.net.req(
                    self.api_base + path,
                    {
                        "method": "POST",
                        "postType": "json",
                        "data": {"ct": ct},
                        "headers": {**HEADERS, "Content-Type": "application/json", "client": CLIENT},
                        "timeout": max(1500, min(6000, int((_deadline - time.time()) * 1000))),
                    },
                )
                if resp.get("error") or not 200 <= resp.get("code", 0) < 300:
                    raise RuntimeError("http %s" % resp.get("code"))
                _c = resp.get("content") or ""
                if isinstance(_c, (bytes, bytearray)):
                    _c = _c.decode("utf-8", "ignore")
                text = _c.strip().strip('"')
                dec = aes_cbc_decrypt(AES_KEY, AES_IV, base64.b64decode(text)).decode()
                raw = base64.urlsafe_b64decode(dec + "=" * (-len(dec) % 4))
                return json.loads(gzip.decompress(raw).decode())
            except Exception as e:  # 服務器偶爾截斷響應，重試(总时限内)
                last = e
                if time.time() > _deadline - 1.5:
                    break
                time.sleep(0.3)
        raise last

    def config(self):
        if self._config is None:
            data = self.api("/iosApi/iosOther/getIosPubConfig").get("data") or {}
            self._config = data.get("newMultiChannel") or []
            _GLOBAL_CACHE[("config", self.api_base)] = self._config
        return self._config

    def groups(self):
        if self._groups is None:
            self._groups = self.api("/iosApi/iosChannel/iosMasterChannel", deadline_s=6).get("data") or []
            _GLOBAL_CACHE[("groups", self.api_base)] = self._groups
        return self._groups

    def pic(self, cover):
        if not cover:
            return ""
        path = urlparse(cover).path if cover.startswith("http") else "/" + cover.lstrip("/")
        return self.proxyUrl({"kind": "img", "path": path, "f": "cover.jpg"})

    def card(self, r):
        return {
            "vod_id": "%s|%s|%s" % (r.get("id") or r.get("productId") or "", r.get("channelId") or "", r.get("type") or "2"),
            "vod_name": r.get("title") or "",
            "vod_pic": self.pic(r.get("cover") or ""),
            "vod_remarks": r.get("times") or "",
        }

    def page_result(self, data, pg):
        records = [r for r in ((data or {}).get("records") or [])
                   if isinstance(r, dict) and not _banned_name(r.get("title"))]
        return {
            "list": [self.card(r) for r in records],
            "page": int(pg),
            "pagecount": int((data or {}).get("pages") or 1),
            "limit": 20,
            "total": int((data or {}).get("total") or len(records)),
        }

    # ---------- 入口 ----------
    def homeContent(self, filter):
        self._install_compat()
        classes = []
        filters = {}
        try:
            _groups = self.groups()
        except Exception:
            _groups = []
        for g in _groups:
            for s in g.get("channelResultList") or []:
                if _banned_name(s.get("channelName")) or _banned_name(g.get("channelGroupName")):
                    continue
                tid = str(s.get("channelId") or "")
                classes.append({
                    "type_id": tid,
                    "type_name": "%s·%s" % (g.get("channelGroupName") or "", s.get("channelName") or ""),
                })
                if filter:
                    filters[tid] = [
                        {"key": "sort", "name": "排序", "init": "0", "value": [
                            {"n": "综合", "v": "0"}, {"n": "最新上架", "v": "1"},
                            {"n": "最多人看", "v": "2"}, {"n": "收藏最多", "v": "4"}]},
                        {"key": "flag", "name": "精选", "init": "0", "value": [
                            {"n": "全部影片", "v": "0"}, {"n": "只看精选", "v": "1"}]},
                    ]
        sort_filter = [{"key": "sort", "name": "排序", "init": "1", "value": [
            {"n": "最新", "v": "1"}, {"n": "最热", "v": "2"}]}]
        for mid, mname in EXTRA["modules"]:
            if _banned_name(mname):
                continue
            tid = "module:" + mid
            classes.append({"type_id": tid, "type_name": "专栏·" + mname})
            if filter:
                filters[tid] = sort_filter
        for flag, fname in (("1", "推荐"), ("2", "最新"), ("3", "最热")):
            classes.append({"type_id": "yellow:" + flag, "type_name": "网黄·" + fname})
        for aid, aname in EXTRA["yellowActors"]:
            tid = "actor:" + aid
            classes.append({"type_id": tid, "type_name": "网黄·" + aname})
            if filter:
                filters[tid] = sort_filter
        for area in EXTRA["areas"]:
            classes.append({"type_id": "area:" + area, "type_name": "演员·" + area})
        for cid, cname, labels in EXTRA["labelClasses"]:
            labels = [x for x in labels if not _banned_name(x[1])]
            if not labels:
                continue
            tid = "labelclass:" + cid + ":" + (labels[0][0] if labels else "")
            classes.append({"type_id": tid, "type_name": "专区·" + cname})
            if filter and labels:
                filters[tid] = [
                    {"key": "label", "name": "标签", "init": labels[0][0], "value": [
                        {"n": lname, "v": lid} for lid, lname in labels]},
                    {"key": "sort", "name": "排序", "init": "0", "value": [
                        {"n": "综合", "v": "0"}, {"n": "最新", "v": "1"}, {"n": "最热", "v": "2"}]},
                ]
        result = {"class": classes}
        if filter:
            result["filters"] = filters
        try:
            result["list"] = self.homeVideoContent().get("list") or [self._diag()]
        except Exception as e:
            result["list"] = [self._diag(str(e)[:80])]
        return result

    def homeVideoContent(self):
        self._install_compat()
        hit = _GLOBAL_CACHE.get(("rank", self.api_base))
        if hit and time.time() - hit[0] < 90:
            return {"list": hit[1]}
        try:
            data = self.api("/iosApi/iosRank/iosGetTodaySoarRank", deadline_s=6).get("data") or []
            lst = [self.card(r) for r in data
                   if isinstance(r, dict) and not _banned_name(r.get("title"))]
        except Exception as e:
            return {"list": [self._diag(str(e)[:80])]}
        if lst:
            _GLOBAL_CACHE[("rank", self.api_base)] = (time.time(), lst)
        return {"list": lst or [self._diag("榜单为空")]}

    def _category(self, tid, pg, filter, extend):
        extend = extend or {}
        tid = str(tid)
        if tid.startswith("module:"):
            data = self.api("/iosApi/iosChannel/getIosModuleList", {
                "moduleId": tid[7:],
                "oprationType": int(extend.get("sort") or 1),
                "channelId": "0",
                "pageIndex": int(pg),
                "pageSize": 20,
            }).get("data")
            return self.page_result(data, pg)
        if tid.startswith("yellow:"):
            data = self.api("/iosApi/iosActor/getIosGcActorProductPage", {
                "orderFlag": int(tid[7:] or 1),
                "pageIndex": int(pg),
                "pageSize": 20,
            }).get("data")
            return self.page_result(data, pg)
        if tid.startswith("actor:"):
            data = self.api("/iosApi/iosActor/getIosActorProductList", {
                "actorId": tid[6:],
                "oprationType": int(extend.get("sort") or 1),
                "pageIndex": int(pg),
                "pageSize": 20,
            }).get("data")
            return self.page_result(data, pg)
        if tid.startswith("area:"):
            data = self.api("/iosApi/iosActor/iosFilterActorPage", {
                "areaName": tid[5:],
                "contentNumSort": 0,
                "firstLetterSort": 0,
                "pageIndex": int(pg),
                "pageSize": 20,
            }).get("data") or {}
            records = data.get("records") or []
            return {
                "list": [{
                    "vod_id": "actorcard:" + str(r.get("actorId") or ""),
                    "vod_name": r.get("actorName") or "",
                    "vod_pic": self.pic(r.get("actorUrl") or ""),
                    "vod_remarks": "%s部作品" % r.get("contentNum") if r.get("contentNum") else "",
                } for r in records],
                "page": int(pg),
                "pagecount": int(data.get("pages") or 1),
                "limit": 20,
                "total": int(data.get("total") or len(records)),
            }
        if tid.startswith("labelclass:"):
            label_id = extend.get("label") or tid.rsplit(":", 1)[-1]
            data = self.api("/iosApi/iosRecommend/getIosProductListByLabelId", {
                "lableId": label_id,
                "isFlag": 0,
                "oprationType": int(extend.get("sort") or 0),
                "pageIndex": int(pg),
                "pageSize": 20,
            }).get("data")
            return self.page_result(data, pg)
        data = self.api("/iosApi/iosChannel/getIosProductListByChannelId", {
            "channelId": tid,
            "isFlag": int(extend.get("flag") or 0),
            "oprationType": int(extend.get("sort") or 0),
            "pageIndex": int(pg),
            "pageSize": 20,
        }).get("data")
        return self.page_result(data, pg)

    def _search(self, key, quick, pg="1"):
        data = self.api("/iosApi/iosDetail/iosSearchLongVideoPage", {
            "channelGroupId": "",
            "keyWord": key,
            "orderFlag": 1,
            "pageIndex": int(pg),
            "pageSize": 20,
        }).get("data")
        return self.page_result(data, pg)

    def _detail(self, ids):
        channels = self.config()
        result = []
        for vod_id in ids:
            if str(vod_id).startswith("actorcard:"):
                actor_id = str(vod_id)[10:]
                info = self.api("/iosApi/iosActor/getIosActorDetail", {
                    "actorId": actor_id,
                }).get("data") or {}
                data = self.api("/iosApi/iosActor/getIosActorProductList", {
                    "actorId": actor_id,
                    "oprationType": 1,
                    "pageIndex": 1,
                    "pageSize": 50,
                }).get("data") or {}
                records = data.get("records") or []
                play_from = []
                play_url = []
                for i in range(max(len(channels), 1)):
                    eps = []
                    for n, r in enumerate(records):
                        title = (r.get("title") or "视频").replace("$", " ").replace("#", " ")[:40]
                        eps.append("%02d %s$%s|%s|%s|%d" % (
                            n + 1, title, r.get("id") or r.get("productId") or "",
                            r.get("channelId") or "", r.get("type") or "2", i))
                    play_from.append("pfphkw专线" if i == 0 else "pfphkw专线%d" % (i + 1))
                    play_url.append("#".join(eps))
                result.append({
                    "vod_id": vod_id,
                    "vod_name": info.get("actorName") or "",
                    "vod_pic": self.pic(info.get("actorUrl") or ""),
                    "vod_remarks": "%s部作品" % info.get("contentNum") if info.get("contentNum") else "",
                    "vod_year": "",
                    "vod_actor": info.get("actorName") or "",
                    "vod_director": "",
                    "vod_content": info.get("introduction") or "",
                    "type_name": info.get("area") or "",
                    "vod_tag": "",
                    "vod_play_from": "$$$".join(play_from),
                    "vod_play_url": "$$$".join(play_url),
                })
                continue
            parts = str(vod_id).split("|")
            vid = parts[0]
            channel_id = parts[1] if len(parts) > 1 else ""
            vtype = parts[2] if len(parts) > 2 else "2"
            d = self.api("/iosApi/iosDetail/getIosVideoDetail", {
                "id": vid, "channelId": channel_id, "type": vtype,
            }).get("data") or {}
            url_path = urlparse(d.get("url") or "").path
            labels = [x.get("lableName") or x.get("labelName") or "" for x in (d.get("lableList") or []) if isinstance(x, dict)]
            actors = [x.get("actorName") or x.get("name") or "" for x in (d.get("actorList") or []) if isinstance(x, dict)]
            play_from = []
            play_url = []
            for i in range(max(len(channels), 1)):
                play_from.append("pfphkw专线" if i == 0 else "pfphkw专线%d" % (i + 1))
                play_url.append("正片$%s|%d" % (url_path, i))
            result.append({
                "vod_id": vod_id,
                "vod_name": d.get("title") or "",
                "vod_pic": self.pic(d.get("cover") or ""),
                "vod_remarks": d.get("times") or "",
                "vod_year": (d.get("createTime") or "")[:4],
                "vod_actor": ",".join(a for a in actors if a),
                "vod_director": "",
                "vod_content": " · ".join(x for x in [d.get("channelName") or "", "%s次播放" % d.get("visits") if d.get("visits") else ""] if x),
                "type_name": d.get("channelName") or "",
                "vod_tag": ",".join(x for x in labels if x),
                "vod_play_from": "$$$".join(play_from),
                "vod_play_url": "$$$".join(play_url),
            })
        return {"list": result}


    def categoryContent(self, tid, pg, filter, extend):
        self._install_compat()
        try:
            page = int(pg)
        except Exception:
            page = 1
        if str(tid).startswith("diag"):
            return {"list": [self._diag()], "page": page, "pagecount": page, "limit": 20, "total": 1}
        try:
            r = self._category(tid, pg, filter, extend)
        except Exception as e:
            if page > 1:
                return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
            return {"list": [self._diag(str(e)[:80])], "page": 1, "pagecount": 1, "limit": 20, "total": 1}
        if page == 1 and not (r.get("list") or []):
            r["list"] = [self._diag("分类为空")]
        return r

    def searchContent(self, key, quick, pg="1"):
        self._install_compat()
        try:
            page = int(pg)
        except Exception:
            page = 1
        if _banned_name(key):
            return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
        try:
            return self._search(key, quick, pg)
        except Exception as e:
            if page > 1:
                return {"list": [], "page": page, "pagecount": page, "limit": 20, "total": 0}
            return {"list": [self._diag(str(e)[:80])], "page": 1, "pagecount": 1, "limit": 20, "total": 1}

    def detailContent(self, ids):
        self._install_compat()
        if ids and str(ids[0]).startswith("diag"):
            return {"list": [dict(self._diag(), vod_play_from="pfphkw专线",
                                  vod_play_url="诊断$diag")]}
        try:
            r = self._detail(ids)
        except Exception as e:
            return {"list": [dict(self._diag(str(e)[:80]), vod_play_from="pfphkw专线",
                                  vod_play_url="诊断$diag")]}
        if not (r.get("list") or []):
            return {"list": [dict(self._diag("详情为空"), vod_play_from="pfphkw专线",
                                  vod_play_url="诊断$diag")]}
        return r

    def playerContent(self, flag, id, vipFlags=None):
        self._install_compat()
        if not id or str(id) == "diag":
            return {"parse": 0, "url": "", "header": dict(HEADERS), "msg": "暂无播放地址"}
        parts = str(id).split("|")
        if len(parts) >= 4 and "/" not in parts[0]:
            d = self.api("/iosApi/iosDetail/getIosVideoDetail", {
                "id": parts[0], "channelId": parts[1], "type": parts[2] or "2",
            }).get("data") or {}
            path = urlparse(d.get("url") or "").path
            idx = parts[3] or "0"
            return {
                "parse": 0,
                "url": self.proxyUrl({"kind": "m3u8", "path": path, "channel": idx, "f": "index.m3u8"}),
                "header": dict(HEADERS),
                "format": "application/x-mpegURL",
            }
        path, _, idx = str(id).rpartition("|")
        if not path:
            path, idx = str(id), "0"
        return {
            "parse": 0,
            "url": self.proxyUrl({"kind": "m3u8", "path": path, "channel": idx or "0", "f": "index.m3u8"}),
            "header": dict(HEADERS),
            "format": "application/x-mpegURL",
        }

    def proxy(self, params):
        self._install_compat()
        ptype = params.get("kind") or params.get("type")
        path = params.get("path") or ""
        channels = self.config()
        if not channels:
            return [502, "text/plain", "no channel config"]
        idx = int(params.get("channel") or 0) % len(channels)
        chan = channels[idx]
        if ptype == "img":
            base = (chan.get("urlPicture") or "https://mvimg.bkwlu.com").rstrip("/")
            url = base + path + ("" if path.endswith(".log") else ".log")
            resp = self.net.req(url, {"headers": HEADERS, "buffer": 3, "timeout": 8000})
            if resp.get("error") or not 200 <= resp.get("code", 0) < 300:
                return [502, "text/plain", "image fetch failed"]
            data = resp.get("content") or b""
            if isinstance(data, str):
                data = data.encode("latin1")
            try:
                plain = aes_cbc_decrypt(IMG_KEY, IMG_IV, bytes(data))
            except Exception:
                return [502, "text/plain", "image decrypt failed"]
            mime = "image/png" if plain[:4] == b"\x89PNG" else "image/jpeg"
            return [200, mime, plain, {"Cache-Control": "public, max-age=86400"}]
        if ptype == "m3u8":
            base = (chan.get("urlM3u8") or "").rstrip("/")
            ts_base = (chan.get("urlTs") or "").rstrip("/")
            resp = self.net.req(base + path, {"headers": HEADERS, "timeout": 8000})
            if resp.get("error") or not 200 <= resp.get("code", 0) < 300:
                return [502, "text/plain", "m3u8 fetch failed"]
            cipher = (resp.get("content") or "").strip()
            try:
                text = aes_ecb_decrypt(M3U8_KEY, base64.b64decode(cipher)).decode()
            except Exception:
                return [502, "text/plain", "m3u8 decrypt failed"]
            out = []
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("#EXT-X-KEY"):
                    line = re.sub(r'URI="([^"]+)"',
                                  lambda m: 'URI="%s%s"' % (ts_base, m.group(1) if m.group(1).startswith("/") else "/" + m.group(1)),
                                  line)
                    out.append(line)
                elif s and not s.startswith("#"):
                    # 分片是相對 m3u8 目錄的裸文件名，要拼回目錄路徑再換 ts 域名
                    resolved = urlparse(urljoin("https://placeholder" + path, s)).path
                    out.append(ts_base + resolved)
                else:
                    out.append(line)
            return [200, "application/vnd.apple.mpegurl", "\n".join(out),
                    {"Cache-Control": "no-cache"}]
        return [404, "text/plain", "unknown proxy type"]

    def destroy(self):
        pass
