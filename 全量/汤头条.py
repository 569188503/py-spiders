#!/usr/bin/python
# -*- coding: utf-8 -*-
"""
汤头条 TVBox py源 v20261224ab (接口版, 完整分类)
2026-12-24 追到底: 网页版 m.tangttiao.cc 在 Cloudflare 后按客户端指纹拦
python 栈, 手机 HTTP 466 空响应 (https/http 都拦, VPN 开也拦), 蝴蝶插件
原生 OkHttp 不拦所以有内容, TVBox 壳 fetch 也是 python 救不了。
改走汤头条 App 接口 (流苏 csdown 模板同款协议): 主机 dpi4/dpi3.tbrapi.org
/pwa.php/api/*, 请求体 AES-256-CFB 加密 hex + md5(sha256) 签名,
响应 data 同法解密。http 主机实测完整 (https 高频 IncompleteRead 截断,
只作兜底)。接口不走 CF 指纹, urllib 直通。
2026-12-24 VM实测: recommend 10条/页, featuredzpc 制片厂30条,
featured tabId 今日头条11/最新10/日韩1/欧美2/动漫CG12/经典三级5/国产4
(旧版tab4/tab5标反已纠正; list_original只回1条不用), 精选推荐list_feature,
精选板块element/list_more, 合集compilation, 每日topic, 小视频smallVideoByTag。
分类完整: getStyle 6大组654子分类全量平铺 (国产·原创式前缀防重名),
剔未成年词分类后634个, 加顶部板块共660+分类。MvSearch/search真搜索。
列表免费完整排前, 金币片排后并标金币N·试看; style/search一页30条。
播放: 免费片 source_240 等为正片 m3u8 (bustvg.cn CDN, auth_key 签名,
现取不缓存); 金币片接口只给 preview 试看清单 (实测3段约16秒),
如实标试看(金币N)不冒充正片。封面 xafakw 图床 AES-128-CBC 加密字节,
localProxy 解密出真 JPEG。纯 Python AES 兜底 (140KB 响应约1.5秒),
Crypto/javax 存在时自动用快的。
约束: init零网络, 不调init不崩, home静态分类+list, 诊断卡带aa版+失败原因,
header dict, 线路名汤头条专线, 未成年词过滤分类/标题/搜索, 封面不内嵌。
域名轮换 ext 传 {"host":"http://新主机"}。旧网页版19位收藏 id 不通用。
移动关VPN直连待手机验 (接口主机境外, VM验不出移动拦不拦)。
"""
import sys, re, json, ssl, time, html, hashlib
import urllib.request, urllib.parse
from urllib.parse import quote, quote_plus, unquote
sys.path.append('..')
try:
    _SSL = ssl.create_default_context(); _SSL.check_hostname = False; _SSL.verify_mode = ssl.CERT_NONE
except Exception:
    _SSL = None
try:
    from base.spider import Spider as _Base
except Exception:
    class _Base: pass

UA = 'Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36'
HOSTS = ['http://dpi4.tbrapi.org', 'http://dpi3.tbrapi.org',
         'https://dpi4.tbrapi.org', 'https://dpi3.tbrapi.org']
API_KEY = b'7205a6c3883caf95b52db5b534e12ec3'
API_IV = b'81d7beac44a86f43'
PIC_KEY = b'f5d965df75336270'
PIC_IV = b'97b60394abc2fbe1'
BASE_PAYLOAD = {"system_oauth_type": "pwa",
                "system_oauth_id": "DJ1iNBf5HiuIjSs7_1715823105441",
                "system_oauth_new_id": "", "system_version": "3.0.1",
                "system_app_type": "", "system_build": "", "system_build_id": ""}
BAN = ['萝莉', '未成年', '学生', '校园', '校服', '校花', '少女', '嫩妹',
       '幼女', '儿童', '小学生', '初中', '高中', 'jk', 'loli', 'underage', 'teen', '正太']
TOP_CATS = [('rec', '推荐'), ('zpc', '制片厂'), ('feature', '精选推荐'),
        ('heji', '合集'), ('everyday', '每日'), ('tab11', '今日头条'),
        ('tab10', '最新'), ('tab4', '国产'), ('tab1', '日韩'), ('tab2', '欧美'),
        ('tab5', '经典三级'), ('tab12', '动漫CG'),
        ('small_recommend', '小视频·推荐'), ('small_newest', '小视频·最新'),
        ('small_hottest', '小视频·最热'), ('small_原创', '小视频·原创'),
        ('small_自拍', '小视频·自拍'), ('small_诱惑女神', '小视频·诱惑女神'),
        ('elem4', '精选·热门精品好片'), ('elem8', '精选·大神硬核抄底偷拍'),
        ('elem7', '精选·真实家庭乱伦'), ('elem13', '精选·丰臀巨乳'),
        ('elem2', '精选·绝美网黄福利'), ('elem3', '精选·次元女神'),
        ('elem12', '精选·反差女神流出'), ('elem9', '精选·高颜值极品主播秀'),
        ('elem10', '精选·户外激情野战'), ('elem11', '精选·极品母狗调教')]
# getStyle完整分类树 (2026-12-24实测6大组654子分类, 剔未成年后634)
STYLE_DATA = "国产:1=原创,2=后入,3=白浆,4=美腿,5=爆乳,6=双同,7=爆菊,8=颜射,9=三级,10=中出,11=官方精选,12=口爆,13=深喉,14=SM,15=巨乳,16=口交,17=翘臀,18=巨吊,20=潮吹,21=处女,22=自慰,23=内射,24=玩具,25=指交,28=菊射,29=素人,30=口技,31=吞精,72=有码,73=无码,74=女上位,75=按摩,76=舔阴,77=69,78=淫语,79=乳交,80=肛内中出,82=运动,83=性感的,84=宿醉,85=妄想,86=惡作劇,87=通奸偷情,88=劲舞,89=性騷擾,90=深喉口交,91=双龙入洞,92=乱伦,93=野外露出,94=约炮,95=3p,96=群p,97=换妻,98=打手枪,99=熟女,100=车震,101=中文字幕,102=制服,103=丝袜,104=空姐,105=护士,107=日语中字,189=处男,195=偷窥,232=自拍,235=清纯,238=模特,240=约拍,241=母狗,242=无套,243=内射,244=原创,245=野战,246=露出,247=主播,248=性奴,249=大奶,250=蕾丝,251=空姐,252=御姐,253=女仆,254=cosplay,255=白虎,330=台湾AV,331=国产AV,332=抖音,333=快手,334=JVID,337=火辣写真,338=asmr,339=耳骚,340=抖奶,341=美腿,343=约炮,344=修车,345=外围,346=招嫖,347=高潮,348=潮吹,351=人妖,352=潮喷,353=蕾丝,354=粉穴,355=变装,356=肛爆,357=卡瓦伊,358=毒龙,359=野外,360=颜射,361=约炮,362=兄贵,363=三人行,364=群交,365=狂欢,366=俱乐部,367=会所,369=道具,370=痴女,371=废男,372=淫妇,373=荡妇,374=美胴,375=直播,458=恋足癖,459=高潮,460=淫荡,461=人兽,463=猎奇,466=妓女,467=按摩女,469=户外,470=闺蜜,471=吞精,472=对白,473=网红,474=网友,475=挑逗,476=破处,477=狂插,478=同事,479=叫床,480=上司,482=黑人系列,483=多p,484=熟妇,485=轮奸,486=大屌,487=强迫,488=巨乳,489=乱伦系列,490=母子,491=父女,492=兄妹,493=姐弟,494=通奸,495=流出,496=网曝,497=泄露,498=破处系列,500=粉穴,501=处女,502=开苞,503=初夜,504=哭泣,505=处男,506=强迫,507=处女膜,508=情侣,509=扫街系列,510=暗访,511=小巷,512=城中村,514=妓女,515=嫖娼,516=寻花,517=红灯区,518=美容院,519=发廊,520=搭讪,521=会所系列,522=莞式,523=飞机场,524=口吹场,525=按摩,526=大保健,527=服务,528=洗浴,529=足疗,530=推油,531=全套,532=选妃,533=技师,534=挑逗,536=马尾,538=可爱,539=长筒袜,540=无毛,541=馒头穴,542=女神,543=萌白酱,544=萌汁,545=粉穴,546=清纯,547=嘟嘟脸,548=粉嫩,549=白虎,550=一线天,551=白浆,552=coser系列,553=角色扮演,554=动漫角色,555=游戏角色,556=童颜,557=巨乳,558=粉穴,559=漫展,560=二次元,561=援交,562=派对,563=剧情,564=夜场系列,565=ktv,566=酒吧,567=搭讪,568=艳舞,569=捡尸,570=厕所,571=灌酒,572=夜总会,573=抓奸系列,574=殴打,575=扒衣,576=耳光,577=酒店,578=居家,579=街头,580=宿舍,581=人妻出轨,582=丈夫出轨,583=欺凌,584=群殴,585=裸露,586=热门事件,587=泄露,588=娱乐圈,589=潜规则,590=吃瓜,591=富人圈,592=热门主播,593=热点事件,594=知名明星,595=黑料福利,596=制服系列,597=女仆装,598=护士装,599=ol制服,600=空姐装,601=旗袍,602=情趣,603=齐臀裙,604=调教系列,605=捆绑,606=女奴,607=男奴,608=抽打,609=鞭打,610=淫语,611=口塞,612=跳蛋,613=肉便器,614=打屁股,615=女王,616=直播系列,617=勾引,618=扣穴,619=做爱,620=喷水,621=道具自慰,622=淫语,624=少妇,625=户外系列,626=车震,627=搭讪,628=野战,629=诱惑,630=街射,631=剧情,632=抖音系列,633=热舞,634=变装,635=巨乳,636=抖奶,637=裸舞,638=漏点,639=性感,640=合集,641=翘臀,642=翘臀系列,643=包臀裙,644=后入,645=大屁股,646=健身,647=瑜伽,648=紧身裤,649=蜜桃臀,650=丁字裤,651=霸凌系列,652=殴打,654=耳光,655=欺凌,656=街头,657=宿舍,658=群殴,659=足控系列,660=丝足,661=玉足,662=舔脚,663=长腿,664=美脚,665=美腿,666=足交,667=人妖系列,668=妖艳,669=大屌,670=伪娘,671=自慰,672=肛交,673=3p,674=调教,675=网红,676=swag,19=肛交,234=辣妹,236=诱惑女神,368=强攻;日韩:32=SM,33=口交,34=肛交,35=吞精,36=素人,37=巨乳,38=翘臀,39=巨吊,40=处女,41=口技,42=素人,44=射颜,109=无码,110=女上位,111=按摩,112=舔阴,115=69,116=淫语,117=乳交,118=肛内中出,120=处男,121=运动,122=性感,123=宿醉,124=妄想,125=恶作剧,126=通奸偷情,127=跳舞,128=性骚扰,131=深喉口交,132=雙龍入洞,133=乱伦,134=野外露出,135=換妻,136=3p,137=群p,138=打手枪,139=车震,140=中文字幕,141=熟女,142=丝袜,143=护士,146=日語中字,190=自慰,191=菊射,192=有码,193=约炮,194=偷窥,198=空姐,199=颜射,201=制服,202=内射,205=玩具,213=狗奴,214=调教,215=情趣,216=潮喷,225=巨乳舔,226=通奸偷情,228=乱伦内射,314=三级片,350=BJ,376=呕吐,377=樱桃女孩,378=女同,379=按摩室,380=恶作剧,381=粗暴性爱,382=姐姐,383=痴汉,384=恋足癖,385=男同,386=科幻,387=温泉,388=家访,389=后宫,390=苗条,391=手淫,392=69,393=指法,394=脏话,395=女牛仔,396=足交,397=吹箫,398=早泄,399=寡妇,400=老师,401=教练,402=义母,403=健身服,405=侍应生,406=熟妇,407=角色扮演,408=内裤射击,409=兔女郎,410=女佣,411=迷你裙,413=高挑,414=荡妇,415=吞精,416=束缚,417=继母,418=性奴,449=感谢祭,450=可爱,451=中出,453=强插,454=强迫,455=秘书,456=家政妇,457=OL,464=猎奇,239=模特,349=主播;欧美:422=金发,431=双性恋,430=颜射,429=拳交,428=潮喷,427=胖女,426=女同,425=辣妈,424=拉丁裔,423=红发,432=中出,421=巨屌,420=乱伦,419=成熟,256=肥臀,224=偷窥,223=黑人,222=舔逼,221=勾引,441=继母,465=猎奇,462=人兽,448=服侍,447=派对,446=按摩,445=办公室,444=制服,443=战斗肌,442=姨母,220=打飞机,440=妹妹,439=姐姐,438=老师,437=教练,436=上司,435=健身房,434=性奴,433=保姆,149=偷情,158=乱伦,157=爆菊后入,156=乳交,155=淫语,154=脚交,153=拳交,152=指交,151=玩具,150=内射,159=野外露出,148=自慰,147=丰满,51=肛交,50=潮吹,49=深喉,48=吞精,47=老黑,46=印度裔,168=车震,219=偷情,218=捆绑,217=巨吊,211=后入,209=无码,208=无套,206=口交,170=中文字幕,169=假阳具,45=巨乳,167=虚拟现实,166=熟女,165=打手枪,164=雙龍入洞,163=角色扮演,162=換妻,161=群p,160=3p;经典三级:320=三级剧情,184=任达华,185=吴彦祖,186=成龙,187=黄秋生,188=粤语中字,229=小泽圆,230=王书麟,231=麦家琪,183=徐锦江,321=内地三级,322=日本三级,323=美国三级,324=泰国三级,325=韩国三级,326=台湾三级,327=香港三级,175=钟淑慧,53=叶玉卿,54=陈宝莲,55=李丽珍,56=邱淑贞,57=杨思敏,172=徐若瑄,173=叶子媚,174=陈雅伦,52=舒淇,176=吴雪雯,177=陈颖芝,178=钟甄,179=周宏,180=梁思敏,181=郑艳丽,182=邱月清;动漫CG:267=无码,277=动画,301=丝袜,288=貂蝉,289=SM,290=女帝,291=cosplay,292=插入,293=口交,294=足交,295=真人,296=国创,297=国产,299=女仆,300=人妻,286=巨乳,302=足控,303=OL,305=教师,306=绝对领域,307=傲娇,308=御姐,309=妹,310=百合,311=后宫,312=痴汉,335=人兽,336=触手怪,272=都市,258=韩漫,259=里番,260=H漫,261=H动画,262=hentai,263=制服,264=调教,265=恶堕,266=强奸,268=剧情,269=催眠,270=同人,271=奇幻,287=王者荣耀,273=3D,274=fate,275=fgo,276=日漫,278=日本,279=多P,280=美女,284=火影,285=雏田,257=动漫;其他:69=兽交,342=重口味,329=性知识,328=性教育科普,319=修车日记,318=把妹绝学,317=深夜综艺,316=AV解说,313=奸尸,71=呕吐,70=喝尿,58=性奴,68=（吃）排便,67=老少欢,66=尿澡,65=脚交,64=拳交,63=恋足,62=绿奴,61=恋物癖,60=女同,59=男同"
def _style_cats():
    cats = []
    for group in STYLE_DATA.split(';'):
        gname, _, rest = group.partition(':')
        for item in rest.split(','):
            sid, _, name = item.partition('=')
            if sid and name:
                cats.append(('style' + sid, gname + '·' + name))
    return cats
CATS = TOP_CATS + _style_cats()

def _aes_build_sbox():
    sbox = [0] * 256
    isbox = [0] * 256
    # GF(2^8) 求逆
    def _xt(a):
        return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF
    inv = [0] * 256
    a = 1
    for _ in range(255):
        inv[a] = 1
        a = _xt(a)
    # 构造 exp/log 求完整逆元
    exp = [0] * 512
    log = [0] * 256
    x = 1
    for i in range(255):
        exp[i] = x
        log[x] = i
        x = _xt(x) ^ x
    for i in range(255, 512):
        exp[i] = exp[i - 255]
    full_inv = [0] * 256
    for i in range(1, 256):
        full_inv[i] = exp[255 - log[i]]
    for i in range(256):
        v = full_inv[i]
        s = v
        for r in (1, 2, 3, 4):
            s ^= ((v << r) | (v >> (8 - r))) & 0xFF
        s = (s ^ 0x63) & 0xFF
        sbox[i] = s
        isbox[s] = i
    return sbox, isbox


_AES_SBOX, _AES_ISBOX = _aes_build_sbox()
_AES_RK = {}


def _aes_xtime(a):
    return ((a << 1) ^ 0x1B) & 0xFF if (a & 0x80) else (a << 1) & 0xFF


def _aes_gmul(a, b):
    p = 0
    while b:
        if b & 1:
            p ^= a
        a = _aes_xtime(a)
        b >>= 1
    return p & 0xFF


def _aes_expand_key(key):
    key = bytes(key)
    ck = _AES_RK.get(key)
    if ck:
        return ck
    nk = len(key) // 4
    nr = {4: 10, 6: 12, 8: 14}[nk]
    rcon = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36)
    w = [list(key[i:i + 4]) for i in range(0, len(key), 4)]
    for i in range(nk, 4 * (nr + 1)):
        t = w[i - 1][:]
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_AES_SBOX[b] for b in t]
            t[0] ^= rcon[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_AES_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    rk = [b for word in w for b in word]
    _AES_RK[key] = (rk, nr)
    return rk, nr


def _aes_add_rk(s, rk, off):
    return [s[i] ^ rk[off + i] for i in range(16)]


def _aes_shift_rows(s, inv=False):
    o = [0] * 16
    for r in range(4):
        for c in range(4):
            o[r + 4 * c] = s[r + 4 * ((c - r) % 4 if inv else (c + r) % 4)]
    return o


def _aes_mix_col(s, inv=False):
    o = [0] * 16
    for c in range(4):
        a0, a1, a2, a3 = s[4 * c], s[4 * c + 1], s[4 * c + 2], s[4 * c + 3]
        if inv:
            o[4 * c] = (_aes_gmul(a0, 14) ^ _aes_gmul(a1, 11) ^
                        _aes_gmul(a2, 13) ^ _aes_gmul(a3, 9))
            o[4 * c + 1] = (_aes_gmul(a0, 9) ^ _aes_gmul(a1, 14) ^
                            _aes_gmul(a2, 11) ^ _aes_gmul(a3, 13))
            o[4 * c + 2] = (_aes_gmul(a0, 13) ^ _aes_gmul(a1, 9) ^
                            _aes_gmul(a2, 14) ^ _aes_gmul(a3, 11))
            o[4 * c + 3] = (_aes_gmul(a0, 11) ^ _aes_gmul(a1, 13) ^
                            _aes_gmul(a2, 9) ^ _aes_gmul(a3, 14))
        else:
            o[4 * c] = (_aes_gmul(a0, 2) ^ _aes_gmul(a1, 3) ^ a2 ^ a3)
            o[4 * c + 1] = (a0 ^ _aes_gmul(a1, 2) ^ _aes_gmul(a2, 3) ^ a3)
            o[4 * c + 2] = (a0 ^ a1 ^ _aes_gmul(a2, 2) ^ _aes_gmul(a3, 3))
            o[4 * c + 3] = (_aes_gmul(a0, 3) ^ a1 ^ a2 ^ _aes_gmul(a3, 2))
    return o


def _aes_enc_block_py(blk, rk, nr):
    s = _aes_add_rk(list(blk), rk, 0)
    for rnd in range(1, nr):
        s = [_AES_SBOX[b] for b in s]
        s = _aes_shift_rows(s)
        s = _aes_mix_col(s)
        s = _aes_add_rk(s, rk, 16 * rnd)
    s = [_AES_SBOX[b] for b in s]
    s = _aes_shift_rows(s)
    s = _aes_add_rk(s, rk, 16 * nr)
    return bytes(s)


def _aes_dec_block_py(blk, rk, nr):
    s = _aes_add_rk(list(blk), rk, 16 * nr)
    for rnd in range(nr - 1, 0, -1):
        s = _aes_shift_rows(s, inv=True)
        s = [_AES_ISBOX[b] for b in s]
        s = _aes_add_rk(s, rk, 16 * rnd)
        s = _aes_mix_col(s, inv=True)
    s = _aes_shift_rows(s, inv=True)
    s = [_AES_ISBOX[b] for b in s]
    s = _aes_add_rk(s, rk, 0)
    return bytes(s)



# ---- AES CFB/CBC (Crypto/javax 优先, 纯 Python 兜底) ----
def _aes_cfb(data, key, iv, encrypt):
    data, key, iv = bytes(data), bytes(key), bytes(iv)
    try:
        from Crypto.Cipher import AES
        c = AES.new(key, AES.MODE_CFB, iv=iv, segment_size=128)
        return c.encrypt(data) if encrypt else c.decrypt(data)
    except Exception:
        pass
    try:
        from java import jclass
        Cipher = jclass("javax.crypto.Cipher")
        SecretKeySpec = jclass("javax.crypto.spec.SecretKeySpec")
        IvParameterSpec = jclass("javax.crypto.spec.IvParameterSpec")
        c = Cipher.getInstance("AES/CFB/NoPadding")
        c.init(1 if encrypt else 2, SecretKeySpec(key, "AES"), IvParameterSpec(iv))
        return bytes(c.doFinal(data))
    except Exception:
        pass
    rk, nr = _aes_expand_key(key)
    out = bytearray(); prev = iv
    for off in range(0, len(data), 16):
        ks = _aes_enc_block_py(prev, rk, nr)
        blk = data[off:off + 16]
        res = bytes(blk[i] ^ ks[i] for i in range(len(blk)))
        out.extend(res)
        if len(blk) == 16:
            prev = res if encrypt else blk
    return bytes(out)

def _aes_cbc_dec_nopad(data, key, iv):
    data, key, iv = bytes(data), bytes(key), bytes(iv)
    n = len(data) // 16 * 16
    data = data[:n]
    if not data:
        return b''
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
    for off in range(0, len(data), 16):
        blk = data[off:off + 16]
        d = _aes_dec_block_py(blk, rk, nr)
        out.extend(bytes(d[i] ^ prev[i] for i in range(16)))
        prev = blk
    return bytes(out)


class Spider(_Base):
    def __init__(self):
        self._host = ''; self._err = ''; self._cache = {}
    def getName(self): return '汤头条'
    def init(self, extend=''):
        if not hasattr(self, '_cache'): self._cache = {}
        self._err = ''
        try:
            if extend:
                e = json.loads(extend) if isinstance(extend, str) else extend
                if isinstance(e, dict) and e.get('host'):
                    self._host = str(e['host']).rstrip('/')
        except Exception: pass
        return {}
    def destroy(self): return {}
    # ---- API ----
    def _post_raw(self, url, body, deadline):
        left = deadline - time.time()
        if left <= 1: raise TimeoutError('timeout')
        req = urllib.request.Request(url, data=body, method='POST', headers={
            'User-Agent': UA, 'Content-Type': 'application/x-www-form-urlencoded',
            'Accept': 'application/json, text/plain, */*'})
        chunks = []
        with urllib.request.urlopen(req, timeout=min(15, left), context=_SSL) as r:
            if r.status >= 400:
                raise RuntimeError('http %d' % r.status)
            while True:
                try: c = r.read(65536)
                except Exception as e:
                    part = getattr(e, 'partial', b'') or b''
                    if part: chunks.append(part)
                    break
                if not c: break
                chunks.append(c)
        raw = b''.join(chunks)
        if not raw: raise RuntimeError('empty response')
        return raw.decode('utf-8', 'ignore')
    def _api(self, path, payload, deadline=None):
        deadline = deadline or (time.time() + 20)
        key = path + json.dumps(payload, sort_keys=True, ensure_ascii=False)
        cache = getattr(self, '_cache', None)
        if cache is None: cache = self._cache = {}
        hit = cache.get(key)
        if hit and time.time() - hit[0] < 90:
            return hit[1]
        data0 = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
        enc = _aes_cfb(data0.encode(), API_KEY, API_IV, True).hex().upper()
        hosts = ([self._host] if getattr(self, '_host', '') else []) + \
                [h for h in HOSTS if h != getattr(self, '_host', '')]
        errs = []
        for host in hosts:
            if time.time() > deadline - 1: break
            t = int(time.time())
            sign_src = 'client=pwa&data=%s&timestamp=%d%s' % (enc, t, API_KEY.decode())
            sign = hashlib.md5(hashlib.sha256(sign_src.encode()).hexdigest().encode()).hexdigest()
            body = urllib.parse.urlencode(
                {'client': 'pwa', 'timestamp': t, 'data': enc, 'sign': sign}).encode()
            try:
                txt = self._post_raw(host + path, body, deadline)
                j = json.loads(txt)
                if j.get('errcode') not in (0, '0', None):
                    raise RuntimeError('errcode %s' % j.get('errcode'))
                plain = _aes_cfb(bytes.fromhex(j['data']), API_KEY, API_IV, False)
                out = json.loads(plain.decode('utf-8', 'ignore'))
            except Exception as e:
                errs.append('%s:%s:%s' % (host.replace('://', ':'), type(e).__name__, str(e)[:60]))
                continue
            self._host = host
            cache[key] = (time.time(), out)
            return out
        raise RuntimeError('汤头条接口暂不可用 (%s)' % '; '.join(errs[:6]))
    def _payload(self, **kw):
        d = dict(BASE_PAYLOAD); d.update(kw); return d
    # ---- helpers ----
    def _banned(self, s):
        s = (s or '').lower()
        return any(b in s for b in BAN)
    def _diag(self, msg):
        self._err = msg
        return [{'vod_id': 'diag:' + quote(msg, safe=''),
                 'vod_name': '⚠[ab版] ' + msg, 'vod_pic': '',
                 'vod_remarks': '点开看失败原因', 'vod_content': msg}]
    def _pic_url(self, it):
        pic = ''
        raw = it.get('thumb_cover_str') or it.get('thumb_cover') or ''
        if isinstance(raw, dict):
            pic = raw.get('360') or raw.get('ori') or raw.get('720') or ''
        elif isinstance(raw, str) and raw:
            try:
                o = json.loads(raw)
                pic = o.get('360') or o.get('ori') or o.get('720') or raw
            except Exception:
                pic = raw
        pic = html.unescape(str(pic or '')).replace('\\/', '/').strip()
        if not pic.startswith('http'):
            return ''
        try: proxy = self.getProxyUrl()
        except Exception: proxy = ''
        if proxy:
            return proxy + '&action=pic&url=' + quote_plus(pic) + '&f=cover.jpg'
        return pic
    def _remark(self, it):
        parts = []
        if it.get('duration_str'): parts.append(str(it['duration_str']))
        try: coins = int(it.get('coins') or 0)
        except Exception: coins = 0
        if it.get('isfree') in (1, '1', True):
            parts.append('免费完整')
        elif coins:
            parts.append('金币%d·试看' % coins)
        elif it.get('isfree') in (0, '0', False):
            parts.append('试看')
        return ' '.join(parts)
    def _cards(self, lst):
        items, seen = [], set()
        for it in lst or []:
            if not isinstance(it, dict): continue
            vid = str(it.get('id') or '')
            title = re.sub(r'\s+', ' ', html.unescape(str(it.get('title') or ''))).strip()
            if not vid or not title or vid in seen or self._banned(title):
                continue
            seen.add(vid)
            items.append({'vod_id': vid, 'vod_name': title,
                          'vod_pic': self._pic_url(it),
                          'vod_remarks': self._remark(it), 'vod_content': '',
                          '_free': 0 if (it.get('isfree') in (1, '1', True)
                                         or not it.get('coins')) else 1})
        # 免费完整优先, 金币试看排后 (同组保持站上顺序)
        items.sort(key=lambda x: x.pop('_free'))
        return items
    def _list_api(self, path, payload, pg, expect):
        try:
            out = self._api(path, payload)
        except Exception as e:
            if pg > 1: return [], pg
            return self._diag(str(e)), 1
        data = out.get('data')
        lst = data.get('list') if isinstance(data, dict) else data
        items = self._cards(lst)
        if not items:
            if pg > 1: return [], pg
            return self._diag('汤头条本页无内容'), 1
        pages = 999 if len(lst or []) >= expect else pg
        return items, pages
    # ---- TVBox ----
    def homeContent(self, filter=False):
        classes = [{'type_id': k, 'type_name': n} for k, n in CATS]
        lst, _ = self._list_api('/pwa.php/api/MvList/recommend',
                                self._payload(page='1', _t='1'), 1, 10)
        return {'class': classes, 'list': lst}
    def homeVideoContent(self):
        lst, _ = self._list_api('/pwa.php/api/MvList/recommend',
                                self._payload(page='1', _t='1'), 1, 10)
        return {'list': lst}
    def _compilation_cards(self, pg):
        try:
            out = self._api('/pwa.php/api/compilation/list',
                            self._payload(page=str(pg), sort='new'))
        except Exception as e:
            return (self._diag(str(e)), 1) if pg <= 1 else ([], pg)
        lst = out.get('data') if isinstance(out.get('data'), list) else []
        items = []
        for it in lst:
            if not isinstance(it, dict): continue
            title = re.sub(r'\s+', ' ', html.unescape(str(it.get('title') or ''))).strip()
            if not it.get('id') or not title or self._banned(title): continue
            pic = str(it.get('image_url') or it.get('image') or '')
            card = {'vod_id': 'comp:%s' % it['id'], 'vod_name': title,
                    'vod_pic': self._pic_url({'thumb_cover_str': pic}),
                    'vod_remarks': '合集·%s条' % (it.get('count') or '?'),
                    'vod_content': str(it.get('date') or '')}
            items.append(card)
        if not items:
            return (self._diag('汤头条合集本页无内容'), 1) if pg <= 1 else ([], pg)
        return items, (999 if len(lst) >= 10 else pg)
    def categoryContent(self, tid, pg, filter, extend):
        pg = int(pg or 1); tid = str(tid or 'rec')
        if tid == 'rec':
            lst, pages = self._list_api('/pwa.php/api/MvList/recommend',
                                        self._payload(page=str(pg), _t='1'), pg, 10)
        elif tid == 'zpc':
            lst, pages = self._list_api('/pwa.php/api/MvList/featuredzpc',
                                        self._payload(page=str(pg), _t='1'), pg, 30)
        elif tid == 'feature':
            lst, pages = self._list_api('/pwa.php/api/MvList/list_feature',
                                        self._payload(page=pg, _t=1, system_token=None), pg, 30)
        elif tid == 'heji':
            lst, pages = self._compilation_cards(pg)
        elif tid == 'everyday':
            lst, pages = self._list_api('/pwa.php/api/topic/feature',
                                        self._payload(page=str(pg)), pg, 3)
        elif tid.startswith('small_'):
            lst, pages = self._list_api('/pwa.php/api/MvList/smallVideoByTag',
                                        self._payload(page=pg, size=10, limit=10,
                                                      tag=tid[6:], system_token=''), pg, 10)
        elif tid.startswith('elem') and tid[4:].isdigit():
            lst, pages = self._list_api('/pwa.php/api/element/list_more',
                                        self._payload(id=tid[4:], sort='new',
                                                      page=str(pg)), pg, 30)
        elif tid.startswith('tab') and tid[3:].isdigit():
            lst, pages = self._list_api('/pwa.php/api/MvList/featured',
                                        self._payload(page=str(pg), tabId=tid[3:]), pg, 10)
        elif tid.startswith('style') and tid[5:].isdigit():
            lst, pages = self._list_api('/pwa.php/api/MvList/style',
                                        self._payload(page=str(pg), size='30',
                                                      id=tid[5:], orderBy='id'), pg, 30)
        else:
            lst = self._diag('汤头条无此分类: %s' % tid) if pg <= 1 else []
            pages = pg
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': 30, 'total': pages * 30}
    def searchContent(self, key, quick, pg='1'):
        pg = int(pg or 1)
        key = re.sub(r'\s+', ' ', str(key or '')).strip()
        if not key or self._banned(key):
            return {'list': [], 'page': pg, 'pagecount': 1, 'limit': 10, 'total': 0}
        payload = self._payload(page=pg, size=30, limit=30, keyword=key,
                                type='long', system_token='')
        lst, pages = self._list_api('/pwa.php/api/MvSearch/search', payload, pg, 30)
        return {'list': lst, 'page': pg, 'pagecount': pages,
                'limit': 30, 'total': pages * 30}
    def _detail(self, vid):
        out = self._api('/pwa.php/api/MvDetail/detail', self._payload(id=str(vid)),
                        time.time() + 20)
        det = (out.get('data') or {}).get('detail') if isinstance(out.get('data'), dict) else None
        if not isinstance(det, dict) or not det.get('title'):
            raise RuntimeError('站点上找不到这部片了')
        return det
    def _compilation_detail(self, cid):
        try:
            out = self._api('/pwa.php/api/compilation/mvlist',
                            self._payload(limit='50', id=str(cid), page='1',
                                          system_token=''), time.time() + 20)
        except Exception as e:
            return {'list': [{'vod_id': 'comp:' + cid, 'vod_name': '⚠ %s' % e,
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        lst = out.get('data') if isinstance(out.get('data'), list) else []
        rows = []
        for it in lst:
            if not isinstance(it, dict) or not it.get('id'): continue
            title = re.sub(r'[\s$#]+', ' ', html.unescape(str(it.get('title') or ''))).strip()
            if not title or self._banned(title): continue
            free = it.get('isfree') in (1, '1', True) or not it.get('coins')
            try: coins = int(it.get('coins') or 0)
            except Exception: coins = 0
            label = ('免费完整·' if free else '试看金币%d·' % coins) + title[:24]
            rows.append((0 if free else 1, '%s$%s' % (label, it['id'])))
        rows.sort(key=lambda x: x[0])
        eps = [r[1] for r in rows] or ['暂无播放地址$diag']
        pic = self._pic_url(lst[0]) if lst else ''
        return {'list': [{'vod_id': 'comp:' + cid, 'vod_name': '汤头条合集',
                'vod_pic': pic, 'vod_remarks': '共%d条·免费完整排前' % len(rows),
                'vod_content': '免费完整排前, 金币片为试看并已标注',
                'vod_play_from': '汤头条专线', 'vod_play_url': '#'.join(eps)}]}
    def detailContent(self, ids):
        vid = str(ids[0] if ids else '')
        if vid.startswith('diag'):
            msg = unquote(vid[5:]) if vid.startswith('diag:') else (getattr(self, '_err', '') or '列表取不到')
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠[ab版] 汤头条列表取不到',
                    'vod_pic': '', 'vod_remarks': '诊断详情', 'vod_content': msg,
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        if vid.startswith('comp:') and vid[5:].isdigit():
            return self._compilation_detail(vid[5:])
        if not vid.isdigit() or len(vid) > 12:
            return {'list': [{'vod_id': 'diag', 'vod_name': '⚠ 汤头条旧收藏已失效',
                    'vod_pic': '', 'vod_remarks': '诊断',
                    'vod_content': '旧版收藏 id 与新接口不通用, 返回列表重新点一次',
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        try:
            det = self._detail(vid)
        except Exception as e:
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ %s' % e, 'vod_pic': '',
                    'vod_remarks': '诊断', 'vod_content': str(e),
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        title = re.sub(r'\s+', ' ', html.unescape(str(det.get('title') or ''))).strip()
        if self._banned(title):
            return {'list': [{'vod_id': vid, 'vod_name': '⚠ 汤头条本片已过滤',
                    'vod_pic': '', 'vod_remarks': '诊断', 'vod_content': '',
                    'vod_play_from': '汤头条专线', 'vod_play_url': '暂无播放地址$diag'}]}
        try: coins = int(det.get('coins') or 0)
        except Exception: coins = 0
        free = det.get('isfree') in (1, '1', True)
        eps = []
        if free:
            for label, field in (('正片240p', 'source_240'), ('正片480p', 'source_480'),
                                 ('正片720p', 'source_720'), ('正片1080p', 'source_1080')):
                if det.get(field):
                    eps.append('%s$%s:%s' % (label, vid, field))
            if not eps and det.get('preview_video'):
                eps.append('正片$%s:preview_video' % vid)
        else:
            # 金币片接口只给试看清单 (实测3段约16秒), 如实标注不冒充正片
            if det.get('preview_video'):
                eps.append('试看(金币%d)$%s:preview_video' % (coins, vid))
        if not eps:
            eps.append('暂无播放地址$diag')
        tags = str(det.get('tags') or '')
        content = ' '.join(x for x in [self._remark(det),
                                       ('标签: ' + tags) if tags else '',
                                       str(det.get('desc') or '')[:200]] if x)
        return {'list': [{'vod_id': vid, 'vod_name': title,
                'vod_pic': self._pic_url(det), 'vod_remarks': self._remark(det),
                'vod_content': content, 'vod_play_from': '汤头条专线',
                'vod_play_url': '#'.join(eps)}]}
    def playerContent(self, flag, id, vipFlags):
        raw = str(id or '').strip()
        m = re.match(r'^(\d+):(source_\d+|preview_video)$', raw)
        if m:
            vid, field = m.group(1), m.group(2)
        elif raw.isdigit():
            vid, field = raw, ''
        else:
            return {'parse': 0, 'url': '', 'header': {}}
        try:
            det = self._detail(vid)  # 现取 auth_key 签名, 不缓存旧地址
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}
        url = ''
        if field and det.get(field):
            url = str(det[field])
        else:
            for f in ('source_720', 'source_480', 'source_1080', 'source_240', 'preview_video'):
                if det.get(f):
                    url = str(det[f]); break
        url = html.unescape(url).replace('\\/', '/').replace('&seconds=30', '')
        if '.m3u8' not in url:
            return {'parse': 0, 'url': '', 'header': {}}
        return {'parse': 0, 'url': url,
                'header': {'User-Agent': UA, 'Referer': 'https://m.tangttiao.cc/'}}
    # ---- localProxy: 封面 AES-CBC 解密 ----
    def _fetch_bytes(self, url, timeout=10, tries=3):
        last = None; content = b''
        for _ in range(max(1, tries)):
            try:
                req = urllib.request.Request(url, headers={'User-Agent': UA})
                with urllib.request.urlopen(req, timeout=timeout, context=_SSL) as r:
                    chunks = []
                    while True:
                        try: c = r.read(65536)
                        except Exception as e:
                            part = getattr(e, 'partial', b'') or b''
                            if part: chunks.append(part)
                            break
                        if not c: break
                        chunks.append(c)
                    content = b''.join(chunks)
                if content: return content
            except Exception as e:
                last = e
                part = getattr(e, 'partial', b'') or b''
                if len(part) > len(content): content = part
                if content: return content
        if content: return content
        raise RuntimeError(str(last))
    def localProxy(self, param):
        param = param or {}; action = str(param.get('action') or '')
        url = unquote(str(param.get('url') or ''))
        if action != 'pic' or not re.match(r'^https?://', url):
            return [404, 'text/plain; charset=utf-8', b'bad action']
        try:
            content = self._fetch_bytes(url, timeout=7, tries=3)
        except Exception as e:
            return [502, 'text/plain; charset=utf-8', ('fetch error: %s' % e).encode()]
        if content[:2] == b'\xff\xd8' or content[:4] == b'\x89PNG':
            return [200, 'image/jpeg', content]
        try:
            dec = _aes_cbc_dec_nopad(content, PIC_KEY, PIC_IV)
        except Exception:
            dec = b''
        if dec[:2] == b'\xff\xd8' or dec[:4] == b'\x89PNG':
            # 去掉尾部 PKCS7 填充字节 (JPEG 以 FFD9 结尾, 多余字节播放器可容忍, 尽量截)
            end = dec.rfind(b'\xff\xd9')
            if end > 0: dec = dec[:end + 2]
            return [200, 'image/jpeg', dec]
        return [502, 'text/plain; charset=utf-8', b'bad pic']
    def proxy(self, param):
        return self.localProxy(param)
    def isVideoFormat(self, url):
        u = str(url or '').lower()
        return '.m3u8' in u or '.mp4' in u
    def manualVideoCheck(self):
        return False
