# coding=utf-8
"""本地自测用统一 BaseSpider —— 同时兼容 影视仓(ysc) 与 OK影视(okys) 两壳框架约定。

兼容要点(均来自两壳 app.imy 内 chaquopy pyc 反编译结果):
- regStr: 影视仓为 (src, reg), OK影视为 (reg, src); 本实现自动识别正则与目标串, 两种顺序皆可。
- fetch/post: 吸收两壳全部可选参数(params/data/json/verify/stream/allow_redirects/cookies/headers/timeout)。
- 补齐两壳基类差异方法(getProxyUrl/getCache/setCache/delCache/log/json2str/removeHtmlTags/
  liveContent/action/destroy/loadModule/loadSpider/searchContentPage 等), 使依赖壳基类的模板本地也能跑。
- 子类应重写 homeContent/categoryContent/detailContent/searchContent/playerContent 等;
  基类只提供兜底空实现, 避免 AttributeError。
"""
import re
import os
import json
import time
import types
import requests
from lxml import etree
from importlib.machinery import SourceFileLoader

# 表情/特殊符号清洗正则
_EMOJI = re.compile(
    '[\U0001F000-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\U0001F900-\U0001F9FF]',
    flags=re.UNICODE,
)


class Spider:
    def __init__(self):
        self.extend = ''
        self._cache = {}

    # ---------- 网络 ----------
    def fetch(self, url, params=None, cookies=None, headers=None, timeout=20,
              verify=False, stream=False, allow_redirects=True):
        s = requests.Session()
        s.trust_env = False
        r = s.get(url, params=params, cookies=cookies, headers=headers,
                  timeout=timeout, verify=verify, stream=stream, allow_redirects=allow_redirects)
        try:
            r.encoding = 'utf-8'
        except Exception:
            pass
        return r

    def post(self, url, params=None, data=None, json=None, cookies=None, headers=None,
             timeout=20, verify=False, stream=False, allow_redirects=True):
        s = requests.Session()
        s.trust_env = False
        r = s.post(url, params=params, data=data, json=json, cookies=cookies, headers=headers,
                   timeout=timeout, verify=verify, stream=stream, allow_redirects=allow_redirects)
        try:
            r.encoding = 'utf-8'
        except Exception:
            pass
        return r

    def postJson(self, url, json=None, cookies=None, headers=None, timeout=20,
                 verify=False, stream=False, allow_redirects=True):
        return self.post(url, json=json, cookies=cookies, headers=headers,
                         timeout=timeout, verify=verify, stream=stream, allow_redirects=allow_redirects)

    def html(self, content):
        return etree.HTML(content)

    def xpText(self, root, expr):
        ele = root.xpath(expr)
        if len(ele) == 0:
            return ''
        return ele[0]

    # ---------- 正则/文本 ----------
    def regStr(self, a, b, group=1):
        """兼容两壳参数序: (src, reg) 与 (reg, src) 皆可。
        自动识别: 依次尝试 (a=源, b=正则) 与 (b=源, a=正则), 返回首个能命中且正则串更像
        正则表达式的结果; 都命中时优先 (a=源, b=正则); 都失败返回空串。"""
        cands = [(a, b), (b, a)]
        for src, reg in cands:
            try:
                m = re.search(reg, src, re.S)
            except (re.error, TypeError):
                continue
            if m:
                try:
                    return m.group(group)
                except (IndexError, re.error):
                    try:
                        return m.group(0)
                    except Exception:
                        return ''
        return ''

    def str2json(self, s):
        if isinstance(s, (dict, list)):
            return s
        if isinstance(s, (bytes, bytearray)):
            s = s.decode('utf-8', 'ignore')
        return json.loads(s)

    def json2str(self, obj):
        return json.dumps(obj, ensure_ascii=False)

    def cleanText(self, src):
        if not isinstance(src, str):
            return src
        return _EMOJI.sub('', src)

    def removeHtmlTags(self, src):
        if not isinstance(src, str):
            return src
        clean = re.compile('<.*?>')
        return re.sub(clean, '', src)

    # ---------- 代理/缓存 (OK影视壳) ----------
    def getProxyUrl(self, local=True):
        # 本地无真代理服务, 返回空串; 依赖它的模板在本地测试时视为无代理
        # (playcheck 会跳过非 http 地址, 不会误判)
        return ''

    def log(self, msg):
        try:
            if isinstance(msg, (dict, list)):
                text = json.dumps(msg, ensure_ascii=False)
            else:
                text = msg
        except Exception:
            text = msg
        try:
            print('[spider]', text)
        except Exception:
            pass

    def getCache(self, key, default=None):
        return self._cache.get(key, default)

    def setCache(self, key, value):
        try:
            self._cache[key] = value
            return 'succeed'
        except Exception:
            return 'failed'

    def delCache(self, key):
        self._cache.pop(key, None)
        return 'succeed'

    # ---------- 壳生命周期/接口 (两壳差异方法统一兜底) ----------
    def init(self, extend=''):
        self.extend = extend or ''
        return ''

    def homeContent(self, filter):
        return ''

    def homeVideoContent(self):
        return ''

    def categoryContent(self, tid, pg, filter, extend):
        return ''

    def detailContent(self, ids):
        return ''

    def searchContent(self, key, quick, pg='1'):
        # 兼容 影视仓2参 / OK影视3参; 子类应重写
        return ''

    def searchContentPage(self, key, quick, pg):
        # 影视仓基类自带; OK影视用 3 参 searchContent 代替。
        # 若子类实现了 3 参 searchContent, 直接复用; 否则返回空。
        try:
            return self.searchContent(key, quick, pg)
        except TypeError:
            return ''

    def playerContent(self, flag, id, vipFlags):
        return ''

    def liveContent(self, url):
        return ''

    def localProxy(self, param):
        return {}

    def isVideoFormat(self, url):
        u = (url or '').lower()
        for ext in ('.m3u8', '.m3u', '.mp4', '.ts', '.mkv', '.flv', '.mov', '.webm', '.avi'):
            if ext in u:
                return True
        return False

    def manualVideoCheck(self):
        return True

    def action(self, action):
        return ''

    def destroy(self):
        return ''

    def getName(self):
        return type(self).__name__

    def getDependence(self):
        return []

    def loadModule(self, name, path=None):
        if path:
            return SourceFileLoader(name, path).load_module()
        # OK影视风格单参数: 从 (cache_dir)/py/name.py 加载, 本地无该目录
        raise NotImplementedError('loadModule 需要 path 参数(本地环境无壳 cache 目录)')

    def loadSpider(self, name):
        return self.loadModule(name).Spider()


def _install_com_shims():
    """注册 com.github.catvod / com.chaquo.python 桩模块。
    部分 OK影视模板直接 from com.github.catvod import Proxy, 本地无真环境,
    注册假模块避免 import 崩溃(运行时调用 Proxy.getUrl/getPort 仅用于构造代理地址,
    本地测试返回空串即可)。"""
    import sys as _sys
    mods = {
        'com.github.catvod': {
            'Proxy': type('Proxy', (), {
                'getUrl': staticmethod(lambda local=True: ''),
                'getPort': staticmethod(lambda: 9977),
            }),
        },
        'com.chaquo.python': {
            'Python': type('Python', (), {
                'getPlatform': staticmethod(lambda: type('P', (), {
                    'getApplication': staticmethod(lambda: type('A', (), {
                        'getCacheDir': staticmethod(lambda: type('C', (), {
                            'getAbsolutePath': staticmethod(lambda: os.getcwd()),
                        })())
                    })())
                })()),
            }),
        },
    }
    for dotted, attrs in mods.items():
        parts = dotted.split('.')
        cur = ''
        for i, p in enumerate(parts):
            cur = p if i == 0 else cur + '.' + p
            if cur not in _sys.modules:
                _sys.modules[cur] = types.ModuleType(cur)
        target = _sys.modules[dotted]
        for k, v in attrs.items():
            setattr(target, k, v)


_install_com_shims()
