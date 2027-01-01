# -*- coding: utf-8 -*-
"""
单文件爬虫测试执行器(子进程)。用法: python test_runner.py <文件名>
每完成一个阶段就把结果整体写回 .test_results/<md5>.json (增量落盘,被杀也有部分结果)
只往 stdout 输出 ASCII,避免 GBK 解码乱码问题。
"""
import os, sys, json, time, hashlib, threading, traceback, io, contextlib, importlib.util

# PyInstaller 打包后: 资源在 _MEIPASS, 工作目录=exe 所在目录
if getattr(sys, 'frozen', False):
    sys.path.insert(0, sys._MEIPASS)
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RESULT_DIR = os.path.join(BASE_DIR, '.test_results')
STAGE_TIMEOUT = 30
os.chdir(BASE_DIR)
sys.path.insert(0, BASE_DIR)
_vendor = os.path.join(BASE_DIR, 'vendor')  # pycryptodome等可选依赖装这里(Crypto缺失曾误杀热播APP)
if os.path.isdir(_vendor):
    sys.path.insert(0, _vendor)
os.makedirs(RESULT_DIR, exist_ok=True)


def trunc(obj, limit=3000):
    try:
        s = json.dumps(obj, ensure_ascii=False, default=str)
    except Exception:
        s = str(obj)
    return s if len(s) <= limit else s[:limit] + ' ...[截断]'


def sanitize(data):
    """把任意返回值转成可 JSON 序列化的安全结构"""
    if data is None or isinstance(data, (bool, int, float, str)):
        return data
    try:
        return json.loads(json.dumps(data, ensure_ascii=False, default=str))
    except Exception:
        return str(data)


class StageSkip(Exception):
    """阶段跳过: 上游失败/数据不足导致无法验证, 不算爬虫错误"""


def run_stage(name, fn, timeout=STAGE_TIMEOUT):
    """带超时地执行一个阶段,捕获异常与日志"""
    out = {"stage": name, "status": "fail", "ms": 0, "error": "", "log": "", "data": None}
    buf = io.StringIO()
    box = {}

    def target():
        try:
            t0 = time.time()
            with contextlib.redirect_stdout(buf):
                r = fn()
            box['data'] = r
            box['ms'] = int((time.time() - t0) * 1000)
        except StageSkip as e:
            box['skip'] = str(e)
            box['ms'] = int((time.time() - t0) * 1000)
        except Exception as e:
            box['err'] = f'{type(e).__name__}: {e}'
            box['tb'] = traceback.format_exc(limit=6)
            box['ms'] = 0

    th = threading.Thread(target=target, daemon=True)
    t0 = time.time()
    th.start()
    th.join(timeout)
    out['log'] = buf.getvalue()[:2000]
    if th.is_alive():
        out['status'] = 'timeout'
        out['error'] = f'超过 {timeout}s 未返回'
        return out
    out['ms'] = box.get('ms', int((time.time() - t0) * 1000))
    if 'skip' in box:
        out['status'] = 'skip'
        out['error'] = box['skip']
        return out
    if 'err' in box:
        out['error'] = box['err'] + '\n' + box.get('tb', '')
        return out
    out['status'] = 'ok'
    out['data'] = sanitize(box.get('data'))
    out['preview'] = trunc(box.get('data'))
    return out


def _install_proxy_prefix():
    """代理辅助测试: env SPIDER_PROXY_PREFIX=https://your-proxy.example/ 时,
    把蜘蛛的 requests/urllib 请求改写为 前缀+原URL。仅测试注入,不改蜘蛛代码。"""
    prefix = os.environ.get('SPIDER_PROXY_PREFIX', '').strip()
    if not prefix:
        return ''
    if not prefix.endswith('/'):
        prefix += '/'
    def wrap(u):
        if isinstance(u, str) and (u.startswith('http://') or u.startswith('https://')) \
                and not u.startswith(prefix) and '127.0.0.1' not in u and 'localhost' not in u:
            return prefix + u
        return u
    try:
        import requests as _rq
        _orig_req = _rq.Session.request
        def _req(self, method, url, **kw):
            return _orig_req(self, method, wrap(url), **kw)
        _rq.Session.request = _req
    except Exception:
        pass
    try:
        import urllib.request as _ur
        _orig_open = _ur.urlopen
        def _open(url, *a, **kw):
            if isinstance(url, str):
                url = wrap(url)
            elif hasattr(url, 'full_url'):
                url.full_url = wrap(url.full_url)
            return _orig_open(url, *a, **kw)
        _ur.urlopen = _open
        _orig_opener_open = _ur.OpenerDirector.open
        def _opener_open(self, fullurl, *a, **kw):
            if isinstance(fullurl, str):
                fullurl = wrap(fullurl)
            elif hasattr(fullurl, 'full_url'):
                fullurl.full_url = wrap(fullurl.full_url)
            return _orig_opener_open(self, fullurl, *a, **kw)
        _ur.OpenerDirector.open = _opener_open
    except Exception:
        pass
    return prefix



# ===== 灵风测试器 Ultimate: 双壳精确模拟/真机故障模式/健康分 =====
SHELL_BLOCKED_MODULES = {"curl_cffi", "brotli"}  # 双壳 Chaquopy 无此库, 硬依赖=壳内ImportError; brotli缺失时声明br的站回压缩乱码整站无数据(真机实证)
class _ShellBlocker:
    def find_spec(self, name, path=None, target=None):
        # find_module 在 Python 3.12 已失效, 必须用 find_spec 拦截才真生效
        if name.split(".")[0] in SHELL_BLOCKED_MODULES:
            raise ImportError(f"壳内无此库(双壳模拟拦截): {name}")
        return None
def _install_shell_blocker():
    if os.environ.get("TESTER_ALLOW_CURL_CFFI") == "1":
        return
    for m in list(sys.modules):
        if m.split(".")[0] in SHELL_BLOCKED_MODULES:
            del sys.modules[m]
    sys.meta_path.insert(0, _ShellBlocker())

def _strict_json_ok(data):
    try:
        json.dumps(data, ensure_ascii=False)
        return True, ""
    except Exception as e:
        return False, f"返回JSON不可序列化(壳json.dumps会崩): {type(e).__name__}: {e}"

def _validate_vod_list(lst, stage):
    issues=[]
    if not isinstance(lst, list):
        return [f"{stage}.list非list({type(lst).__name__})"]
    for i,it in enumerate(lst[:5]):
        if not isinstance(it, dict):
            issues.append(f"{stage}.list[{i}]非dict"); continue
        if not str(it.get("vod_id") or ""):
            issues.append(f"{stage}.list[{i}]缺vod_id")
        elif not isinstance(it.get("vod_id"), str):
            issues.append(f"{stage}.list[{i}].vod_id非字符串({type(it.get('vod_id')).__name__},壳可能丢数据)")
        if not str(it.get("vod_name") or ""):
            issues.append(f"{stage}.list[{i}]缺vod_name")
        pic=str(it.get("vod_pic") or "")
        if pic and not pic.startswith(("http://","https://","localImg://","data:")):
            issues.append(f"{stage}.list[{i}].vod_pic非绝对URL({pic[:60]})")
    return issues

def validate_return(stage, data):
    """真机故障模式校验: 返回issues列表。空=合格。"""
    issues=[]
    ok,msg=_strict_json_ok(data)
    if not ok: issues.append(msg)
    if stage in ("home","category","page2","detail","search","homeVideo"):
        if not isinstance(data, dict):
            return issues+[f"{stage}返回非dict({type(data).__name__})"]
        if stage=="home":
            cls=data.get("class") or []
            if not isinstance(cls,list): issues.append("home.class非list")
            else:
                for i,c in enumerate(cls[:5]):
                    if isinstance(c,dict) and (not str(c.get("type_id") or "") or not str(c.get("type_name") or "")):
                        issues.append(f"home.class[{i}]缺type_id/type_name")
            if cls and not (data.get("list") or []):
                issues.append("home有分类无list(真机只有分类没数据模式,靠homeVideo兜底则降级)")
            if not cls and not (data.get("list") or []):
                issues.append("home空分类空list(出口重置/拦截或解析全空)")
        if stage in ("category","page2","search","homeVideo","detail"):
            lst=data.get("list")
            if lst is not None:
                issues+=_validate_vod_list(lst,stage)
            if stage in ("category","page2"):
                for k in ("page","pagecount","total"):
                    if k in data and not isinstance(data[k], int):
                        try: int(data[k])
                        except Exception: issues.append(f"{stage}.{k}非数字({data[k]!r})")
            if stage=="detail" and lst:
                v=lst[0] if isinstance(lst[0],dict) else {}
                if not str(v.get("vod_play_from") or ""): issues.append("detail缺vod_play_from")
                pu=str(v.get("vod_play_url") or "")
                if not pu: issues.append("detail缺vod_play_url(播放地址空)")
                elif "$" not in pu: issues.append("detail.vod_play_url缺$分隔(集名$地址格式错)")
    if stage=="play":
        if not isinstance(data, dict):
            return issues+[f"play返回非dict({type(data).__name__})"]
        if not str(data.get("url") or ""): issues.append("play缺url")
        if str(data.get("parse") or "0") not in ("0","1"): issues.append(f"play.parse异常值{data.get('parse')!r}")
        hd=data.get("header") or data.get("headers")
        if hd is not None and not isinstance(hd,(dict,str)): issues.append("play.header非dict/str(壳透传失败)")
    return issues

def _apply_validation(st, stage):
    if st.get("status")!="ok": return st
    issues=validate_return(stage, st.get("data"))
    # home有分类无list单独处理: 不直接fail, 等homeVideo结果在汇总时定性
    hard=[i for i in issues if "不可序列化" in i or "非dict" in i or "缺vod_play_url" in i or "play缺url" in i]
    if hard:
        st["status"]="fail"; st["error"]="; ".join(issues)
    elif issues:
        st["status"]="warn"; st["error"]="; ".join(issues)
    if issues: st["issues"]=issues
    return st

def _static_audit(path, cls=None):
    """静态壳兼容审计: 3.8语法/硬依赖/签名/超时叠加启发式。"""
    import ast, inspect, re as _re
    src=open(path,encoding="utf-8",errors="replace").read()
    findings=[]
    try:
        tree=ast.parse(src, feature_version=(3,8))
    except SyntaxError as e:
        return [{"level":"fail","msg":f"Python3.8语法错误(壳内SyntaxError): {e}"}]
    # 硬依赖 curl_cffi (不在try内)
    try_nodes=set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Try):
            for sub in ast.walk(n): try_nodes.add(id(sub))
    for n in ast.walk(tree):
        if isinstance(n,(ast.Import,ast.ImportFrom)):
            mods=[a.name for a in n.names] if isinstance(n,ast.Import) else [n.module or ""]
            for m in mods:
                if m.split(".")[0] in SHELL_BLOCKED_MODULES and id(n) not in try_nodes:
                    findings.append({"level":"fail","msg":f"硬依赖{m}: 双壳无此库,壳内ImportError整站无数据"})
    if cls is not None:
        sigs={"init":2,"homeContent":2,"categoryContent":5,"detailContent":2,"playerContent":4}
        for m,need in sigs.items():
            fn=getattr(cls,m,None)
            if fn is None: continue
            try:
                params=[p for p in inspect.signature(fn).parameters.values()
                        if p.kind in (p.POSITIONAL_ONLY,p.POSITIONAL_OR_KEYWORD)]
                required=[p for p in params if p.default is p.empty]
                if len(required)>need:
                    findings.append({"level":"fail","msg":f"{m}必填参数{len(required)}>壳传参{need-1},壳调用TypeError"})
            except Exception: pass
        fn=getattr(cls,"searchContent",None)
        if fn is not None:
            try:
                params=[p for p in inspect.signature(fn).parameters.values()
                        if p.kind in (p.POSITIONAL_ONLY,p.POSITIONAL_OR_KEYWORD)]
                required=[p for p in params if p.default is p.empty]
                if len(required)>3:
                    findings.append({"level":"fail","msg":"searchContent必填>2参,多仓壳2参调用TypeError(应pg='1'默认值)"})
            except Exception: pass
        if "getProxyUrl" in src and "hasattr" not in src:
            findings.append({"level":"warn","msg":"依赖getProxyUrl无hasattr兜底: 多仓壳无此方法会AttributeError"})
        if "regStr" in src:
            findings.append({"level":"warn","msg":"依赖regStr: 两壳参数序相反,建议自用re.search"})
    # 超时叠加启发式
    for m in _re.finditer(r"timeout\s*=\s*(\d+)", src):
        if int(m.group(1))>=20:
            findings.append({"level":"warn","msg":f"单请求timeout={m.group(1)}s偏大,串行重试易叠加超壳等待判空"})
            break
    if _re.search(r"Accept-Encoding[^\n]*\bbr\b", src):
        findings.append({"level":"fail","msg":"Accept-Encoding声明br: 双壳无brotli,源站回Brotli压缩壳内解不开乱码整站无数据(VM有brotli测试器会假PASS),改gzip, deflate"})
    if _re.search(r"requests\.(get|post)\([^)]*\)", src) and "timeout" not in src:
        findings.append({"level":"warn","msg":"requests调用无timeout,慢站挂死壳判空"})
    return findings

def _diagnose(stages, audit):
    """健康分+根因建议。"""
    score=100; advice=[]
    weights={"load":40,"shellcompat":30,"init":15,"home":15,"homeVideo":5,"category":20,"page2":5,
             "detail":15,"play":15,"playcheck":20,"search":10,"cover":5,"localproxy":5}
    for st in stages:
        w=weights.get(st.get("stage"),5)
        if st.get("status") in ("fail","timeout"): score-=w
        elif st.get("status")=="warn": score-=w//2
        elif st.get("status")=="skip": score-=2
    for f in audit or []:
        if f["level"]=="fail": score-=15; advice.append(f["msg"])
    by={x.get("stage"):x for x in stages}
    def err(s): return str((by.get(s) or {}).get("error") or "")
    if "空分类空list" in err("home") or "返回空分类" in err("home"):
        advice.append("home全空: 先查VM出口重置/UA拦截(环境拦) vs 解析改版, 用代理/指纹多路证据区分")
    if "有分类无list" in err("home"):
        advice.append("home有分类无list: 真机只有分类没数据, home须带list或homeVideo兜底")
    if (by.get("category") or {}).get("status")=="warn" and "空列表" in err("category"):
        advice.append("category空列表: 查站点改版URL/代理改写链接解析正则/UA拦截")
    if (by.get("playcheck") or {}).get("status") in ("fail","timeout"):
        if "HTTP 403" in err("playcheck") or "HTTP 451" in err("playcheck"):
            advice.append("playcheck CDN 403/451: 多为CDN按出口IP/地区白名单拦截(VM/代理出口常中), "
                          "核心链通时以用户真机为准, 不直接判蜘蛛故障")
        else:
            advice.append("playcheck失败: 查CDN UA/Referer白名单、parse标记、header透传、m3u8分片字节")
    return max(0,min(100,score)), advice

def main():
    name = sys.argv[1]
    rp = os.path.join(RESULT_DIR, hashlib.md5(name.encode('utf-8')).hexdigest() + '.json')
    # argv[2] 为可选完整路径 (远程接口文件); 兼容旧调用只传名称
    if len(sys.argv) > 2:
        path = sys.argv[2]
    else:
        path = name if os.path.isabs(name) else os.path.join(BASE_DIR, name)
    # 工作目录/导入路径切到爬虫所在目录, 保证 from base.spider import ... 可用
    sp_dir = os.path.dirname(os.path.abspath(path))
    if os.path.isdir(sp_dir):
        os.chdir(sp_dir)
        if sp_dir not in sys.path:
            sys.path.insert(0, sp_dir)
    # 注册 com.github.catvod / com.chaquo.python 桩(部分 OK影视模板直接 import, 本地无真环境)
    try:
        import types as _types, sys as _sys
        _mods = {
            'com.github.catvod': {'Proxy': type('Proxy', (), {
                'getUrl': staticmethod(lambda local=True: ''),
                'getPort': staticmethod(lambda: 9977),
            })},
            'com.chaquo.python': {'Python': type('Python', (), {
                'getPlatform': staticmethod(lambda: type('P', (), {
                    'getApplication': staticmethod(lambda: type('A', (), {
                        'getCacheDir': staticmethod(lambda: type('C', (), {
                            'getAbsolutePath': staticmethod(lambda: os.getcwd()),
                        })())
                    })())
                })()),
            })},
        }
        for _dotted, _attrs in _mods.items():
            _parts = _dotted.split('.')
            _cur = ''
            for _i, _p in enumerate(_parts):
                _cur = _p if _i == 0 else _cur + '.' + _p
                if _cur not in _sys.modules:
                    _sys.modules[_cur] = _types.ModuleType(_cur)
            _target = _sys.modules[_dotted]
            for _k, _v in _attrs.items():
                setattr(_target, _k, _v)
    except Exception:
        pass
    _proxy_prefix = _install_proxy_prefix()
    _install_shell_blocker()
    result = {"file": name, "stages": [], "done": False, "proxy_prefix": _proxy_prefix}

    def save():
        with open(rp, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False)

    # ---- 1. 模块加载 ----
    mname = 'test_spider_' + hashlib.md5(name.encode()).hexdigest()[:8]
    loaded = {}

    def _load():
        # 酷鱼两壳 Chaquopy Python 3.8: 3.9+ 语法(match/X|Y等)壳内直接 SyntaxError
        import ast as _ast
        with open(path, encoding='utf-8', errors='replace') as _f:
            _ast.parse(_f.read(), feature_version=(3, 8))
        spec = importlib.util.spec_from_file_location(mname, path)
        mod = importlib.util.module_from_spec(spec)
        sys.modules[mname] = mod
        spec.loader.exec_module(mod)
        loaded['mod'] = mod
        return {'module': mname, 'spider_class': 'Spider'}

    st = run_stage('load', _load, timeout=60)  # 顶层网络型蜘蛛加载慢(妲己)
    result['stages'].append(st)
    save()
    if st['status'] != 'ok':
        result['done'] = True
        save()
        print('LOAD_FAIL')
        return
    mod = loaded.get('mod')

    # ---- 实例化 ----
    try:
        cls = getattr(mod, 'Spider')
        # 多仓版基类核心方法全 @abstractmethod: 未重写则壳内实例化直接失败, 测试器stub非抽象会漏检
        _req = ('init', 'homeContent', 'homeVideoContent', 'categoryContent',
                'detailContent', 'searchContent', 'playerContent')
        _missing = [m for m in _req
                    if not any(m in vars(c) for c in cls.__mro__[:-1])]
        if _missing:
            raise TypeError('未重写壳抽象方法: ' + ','.join(_missing))
        sp = cls()
    except Exception as e:
        st = {"stage": "init", "status": "fail", "ms": 0,
              "error": f'实例化失败 {type(e).__name__}: {e}\n{traceback.format_exc(limit=4)}',
              "log": "", "data": None}
        result['stages'].append(st)
        result['done'] = True
        save()
        print('INIT_FAIL')
        return

    # ---- 1.5 shellcompat 静态双壳审计 ----
    _audit = _static_audit(path, cls)
    _afail = [f for f in _audit if f['level']=='fail']
    _awarn = [f for f in _audit if f['level']=='warn']
    result['shell_audit'] = _audit
    result['stages'].append({"stage":"shellcompat",
        "status":"fail" if _afail else ("warn" if _awarn else "ok"), "ms":0,
        "error":"; ".join(f['msg'] for f in _audit), "log":"", "data":{"findings":_audit}})
    save()
    # ---- 2. init ----
    st = run_stage('init', lambda: sp.init(os.environ.get('SPIDER_EXT','')) or {'ok': True}, timeout=60)  # init慢站(蜜桃FC2等)30s误杀
    result['stages'].append(st)
    save()

    # ---- 3. homeContent ----
    st = run_stage('home', lambda: sp.homeContent(True), timeout=60)  # 慢站 home 可达40s+(人妖影视实测40.6s),30s误杀
    if st['status'] == 'timeout':  # 超时再给一次机会,区分真卡死与慢
        st = run_stage('home', lambda: sp.homeContent(True), timeout=60)
        if st['status'] == 'ok':
            st['error'] = 'home 首次60s超时,重试成功(站点慢)'
    def _home_empty(s):
        d = s.get('data') or {}
        return s['status'] == 'ok' and not (d.get('class') or []) and not (d.get('list') or [])
    if _home_empty(st):
        st2 = run_stage('home', lambda: sp.homeContent(True), timeout=60)
        if not _home_empty(st2) and st2['status'] == 'ok':
            st = st2
            st['error'] = 'home 首次返回空分类/空列表,重试成功(疑出口重置/抖动)'
        else:
            st['status'] = 'warn'
            st['error'] = 'homeContent 返回空分类/空列表(疑出口重置/拦截,非真故障证据)'
    st = _apply_validation(st, 'home') if st['status']=='ok' else st
    result['stages'].append(st)
    save()
    # ---- 3.5 homeVideoContent (壳首页推荐, home无list时兜底证据) ----
    st_hv = run_stage('homeVideo', lambda: sp.homeVideoContent(), timeout=45)
    if st_hv['status']=='ok':
        st_hv = _apply_validation(st_hv, 'homeVideo')
        if st_hv['status']=='ok' and not ((st_hv.get('data') or {}).get('list') or []):
            st_hv['status']='warn'; st_hv['error']='homeVideoContent 返回空列表'
    result['stages'].append(st_hv)
    save()

    # ---- 4. categoryContent ----
    tid = ''
    try:
        home_data = st['data'] or {}
        classes = home_data.get('class') or []
        if classes:
            tid = str(classes[0].get('type_id', ''))
    except Exception:
        pass

    def _cat_call(pg):
        """酷鱼两壳 app.py 均 str2json(extend) 后传 dict; 先 dict(壳真实行为), 失败再 '' 兜底"""
        try:
            r = sp.categoryContent(tid, str(pg), True, {})
        except Exception:
            r = sp.categoryContent(tid, str(pg), True, '')
        if isinstance(r, str):
            r = json.loads(r)
        return r

    def _cat():
        if not tid:
            raise RuntimeError('homeContent 未返回可用分类, 无法测试分类接口')
        return _cat_call(1)

    st_cat = run_stage('category', _cat, timeout=45)
    if st_cat['status'] == 'ok' and not ((st_cat.get('data') or {}).get('list') or []):
        st_cat['status'] = 'warn'; st_cat['error'] = 'categoryContent 返回空列表'
    if st_cat['status']=='ok': st_cat=_apply_validation(st_cat,'category') if st_cat.get('status')=='ok' else st_cat
    result['stages'].append(st_cat)
    save()

    # ---- 4.5 page2: 分页翻页真伪校验 (抓「假分页」站: 每页返回相同数据) ----
    def _cat2():
        if not tid:
            raise StageSkip('homeContent 未返回可用分类, 无法测试分页接口')
        return _cat_call(2)

    st_cat2 = run_stage('page2', _cat2, timeout=45)
    try:
        if st_cat2['status'] == 'ok':
            def _ids(d):
                out = []
                for it in ((d or {}).get('list') or []):
                    try:
                        out.append(str(it.get('vod_id', '')))
                    except Exception:
                        pass
                return out
            ids1 = _ids(st_cat.get('data'))
            ids2 = _ids(st_cat2.get('data'))
            ov = 0
            if ids1 and ids2:
                ov = len(set(ids1) & set(ids2)) / max(1, min(len(ids1), len(ids2)))
                if ov > 0.8:
                    st_cat2['status'] = 'warn'
                    st_cat2['error'] = (f'疑似假分页: 第2页与第1页 vod_id 重合 {int(ov * 100)}% '
                                        f'(第1页{len(ids1)}条 / 第2页{len(ids2)}条), 翻页可能永远出相同内容')
            if not ids2 and st_cat2['status'] == 'ok':
                st_cat2['status'] = 'warn'; st_cat2['error'] = '第2页返回空列表'
            st_cat2['data'] = {'page1_count': len(ids1), 'page2_count': len(ids2),
                               'overlap_pct': int(ov * 100)}
    except Exception:
        pass
    result['stages'].append(st_cat2)
    save()

    # ---- 5. detailContent ----
    first_id = ''
    try:
        # 分类为空时依次用首页推荐/第2页列表兜底详情样本(慢站/CF拦分类页时不误杀)
        for _src in (st_cat.get('data'), st_hv.get('data')):
            lst = ((_src or {}).get('list') or (_src or {}).get('data') or []) if isinstance(_src, dict) else []
            if lst and isinstance(lst, list) and lst[0].get('vod_id'):
                first_id = str(lst[0].get('vod_id', ''))
                break
    except Exception:
        pass

    def _detail():
        if not first_id:
            raise RuntimeError('分类列表为空, 无法测试详情接口')
        r = sp.detailContent([first_id])
        if isinstance(r, str):
            r = json.loads(r)
        return r

    st_det = run_stage('detail', _detail, timeout=45)
    if st_det['status']=='ok': st_det=_apply_validation(st_det,'detail')
    result['stages'].append(st_det)
    save()

    # ---- 6. playerContent ----
    flag, play_id = '', ''
    try:
        det = st_det.get('data') or {}
        lst = det.get('list') or []
        if lst:
            v = lst[0]
            flags = (v.get('vod_play_from') or '').split('$$$')
            urls = (v.get('vod_play_url') or '').split('$$$')
            if flags and urls:
                flag = flags[0].strip()
                ep = urls[0].split('#')[0]
                play_id = ep.split('$', 1)[1] if '$' in ep else ep
    except Exception:
        pass

    def _play():
        if not play_id:
            raise RuntimeError('详情未解析出播放地址, 无法测试播放接口')
        r = sp.playerContent(flag, play_id, [''])
        if isinstance(r, str):
            r = json.loads(r)
        return r

    st_play = run_stage('play', _play, timeout=45)
    if st_play['status']=='ok': st_play=_apply_validation(st_play,'play')
    result['stages'].append(st_play)
    save()

    # ---- 6.5 playcheck: 播放线路真实可达性验证 ----
    def parse_play_lines():
        """从详情解析所有播放线路: [{flag, eps:[(name,url)]}]"""
        lines = []
        det = (st_det.get('data') or {})
        lst = det.get('list') or []
        if not lst:
            return lines
        v = lst[0]
        flags = (v.get('vod_play_from') or '').split('$$$')
        urls = (v.get('vod_play_url') or '').split('$$$')
        for i, f in enumerate(flags):
            eps = []
            if i < len(urls) and urls[i]:
                for ep in urls[i].split('#'):
                    if '$' in ep:
                        n, u = ep.split('$', 1)
                    else:
                        n, u = ep, ep
                    n, u = n.strip(), u.strip()
                    if u:
                        eps.append((n, u))
            lines.append({'flag': f.strip(), 'eps': eps})
        return lines

    def detect_media(url, resp):
        """识别响应内容类型"""
        ct = (resp.headers.get('Content-Type') or '').lower()
        body = resp.content[:512]
        try:
            text = body.decode('utf-8', 'ignore')
        except Exception:
            text = ''
        if 'mpegurl' in ct or text.lstrip().startswith('#EXTM3U'):
            return 'm3u8'
        if 'mp4' in ct or (b'ftyp' in body[:64]):
            return 'mp4'
        if ct.startswith('video/') or ct.startswith('audio/'):
            return 'video'
        if ct.startswith('text/html'):
            return 'html'
        return 'other:' + (ct or 'unknown')

    def _wrap_resp(v):
        """部分爬虫 fetch 返回 str/bytes 而非 Response — 包装成鸭子类型响应, 避免 AttributeError"""
        if v is None or hasattr(v, 'status_code'):
            return v
        if isinstance(v, (str, bytes)):
            body = v.encode('utf-8', 'ignore') if isinstance(v, str) else v
            txt = v if isinstance(v, str) else body.decode('utf-8', 'ignore')
            class _R:
                pass
            r = _R()
            r.status_code, r.headers, r.content, r.text = 200, {}, body, txt
            return r
        return v

    def _bounded(fn, timeout):
        """限时执行: 爬虫自带的 fetch 无超时控制时会挂死整个阶段(站点慢/代理挂起),
        用守护线程限时, 超时放弃该尝试(线程泄漏为 daemon, 子进程结束时自动回收)"""
        box = {}

        def _t():
            try:
                box['r'] = fn()
            except BaseException as e:
                box['e'] = e

        th = threading.Thread(target=_t, daemon=True)
        th.start()
        th.join(timeout)
        if th.is_alive():
            raise TimeoutError(f'调用卡住超过 {timeout}s')
        if 'e' in box:
            raise box['e']
        return box.get('r')

    def fetch_check(url, hdrs=None, timeout=10):
        """返回 (resp or None, note)。fetch 签名自适应:
        部分爬虫重载了窄签名 fetch (如 def fetch(self, url, timeout=12)), 不收 headers/verify —
        按全参数 → 去verify/headers → 仅url 三级降级; 每次尝试限时守护;
        仍失败再走直连兜底(绕系统代理), 桌面端系统代理常导致直连可达的站超时/502"""
        attempts = (
            lambda: _wrap_resp(sp.fetch(url, headers=hdrs, timeout=timeout, verify=False)),
            lambda: _wrap_resp(sp.fetch(url, timeout=timeout)),
            lambda: _wrap_resp(sp.fetch(url)),
        )
        last = ''
        for fn in attempts:
            try:
                r = _bounded(fn, timeout + 5)
                if r is not None and hasattr(r, 'status_code'):
                    return r, ''
                last = 'sp.fetch 返回非响应对象'
            except TypeError as e:
                last = f'{type(e).__name__}: {e}'
                continue
            except Exception as e:
                last = f'{type(e).__name__}: {e}'
                break  # 网络/证书等错误 → 走直连兜底重试
        # 直连兜底: 绕过系统代理
        try:
            import requests as _rq
            s = _rq.Session()
            s.trust_env = False
            r = s.get(url, headers=hdrs, timeout=timeout, verify=False, allow_redirects=True)
            return r, ''
        except Exception as e:
            return None, (last + ' / 直连兜底也失败 ' + f'{type(e).__name__}: {e}').strip(' /')

    def media_bytes_ok(b):
        """媒体分片字节级校验: TS 同步字节 0x47 / fMP4(ftyp/styp) / FLV 魔数"""
        if len(b) < 8:
            return False, '内容过短'
        if b[0] == 0x47 or (len(b) > 188 and b[188] == 0x47):
            return True, 'TS'
        if b[4:8] in (b'ftyp', b'styp', b'moov') or b[:4] in (b'ftyp', b'styp'):
            return True, 'MP4'
        if b[:3] == b'FLV':
            return True, 'FLV'
        head_txt = b[:256].decode('utf-8', 'ignore').lstrip().lower()
        if head_txt.startswith('<') or head_txt.startswith('{') or 'html' in head_txt[:100] or 'error' in head_txt[:100]:
            return False, '返回HTML/JSON而非视频'
        return False, '非TS/MP4媒体字节'

    def _check_once(url, hdrs, _depth=0):
        """单次验证播放地址。m3u8 支持 master→子清单递归下钻(最多3层)"""
        if url.lower().startswith('proxy://'):
            # spider 本地代理：调用 spider.localProxy 回源，验证其可达性。
            # 适用场景：iOS 等播放器不透传自定义 header 时，spider 在设备侧注入
            # Referer 回源，播放地址形如 proxy://...；测试器需经 localProxy 才能真正校验。
            try:
                resp = sp.localProxy(url)
            except Exception as e:
                return {'url': url[:120], 'status': 'fail',
                        'note': 'localProxy 异常 %s: %s' % (type(e).__name__, e)}
            if isinstance(resp, (list, tuple)) and len(resp) >= 3:
                code, ctype, body = resp[0], str(resp[1] or ''), resp[2]
            else:
                code, ctype, body = None, '', b''
            if code in (200, 206):
                if isinstance(body, (bytes, bytearray)) and body[:7].lstrip().lower().startswith(b'#extm3u'):
                    return {'url': url[:120], 'http': code, 'ctype': 'm3u8', 'note': 'proxy:// 代理回源 m3u8 可达', 'status': 'ok'}
                if any(k in ctype for k in ('mpegurl', 'mp4', 'video', 'octet')):
                    return {'url': url[:120], 'http': code, 'ctype': ctype, 'note': 'proxy:// 代理回源可达(%s)' % ctype, 'status': 'ok'}
                return {'url': url[:120], 'http': code, 'ctype': ctype, 'note': 'proxy:// 回源 %s 但响应非媒体' % code, 'status': 'fail'}
            return {'url': url[:120], 'http': code, 'ctype': ctype, 'note': 'proxy:// 回源状态 %s' % code, 'status': 'fail'}
        if not url.lower().startswith(('http://', 'https://')):
            return {'url': url[:120], 'status': 'skip', 'note': '非 http 直链(可能是手动解析/本地地址)'}
        r, note = fetch_check(url, hdrs, timeout=10)
        if r is None:
            return {'url': url[:120], 'status': 'fail', 'note': '请求失败 ' + note}
        kind = detect_media(url, r)
        code = r.status_code
        out = {'url': url[:120], 'http': code, 'ctype': kind, 'note': ''}
        if code in (200, 206):
            if kind == 'm3u8':
                try:
                    text = r.text
                    # master 清单: 首个非#行是子清单(.m3u8), 递归下钻到真正的 media 清单
                    if '#EXT-X-STREAM-INF' in text and _depth < 3:
                        sub = ''
                        for ln in text.splitlines():
                            ln = ln.strip()
                            if ln and not ln.startswith('#'):
                                sub = ln
                                break
                        if sub:
                            from urllib.parse import urljoin as _uj
                            sub_out = _check_once(_uj(url, sub), hdrs, _depth + 1)
                            sub_out['url'] = url[:120]
                            sub_out['note'] = ('master清单→' + sub_out.get('note', ''))[:160]
                            return sub_out
                    # media 清单: 加密分片跳过字节校验, 普通分片做字节级校验
                    seg = ''
                    for ln in text.splitlines():
                        ln = ln.strip()
                        if ln and not ln.startswith('#'):
                            seg = ln
                            break
                    if seg:
                        from urllib.parse import urljoin as _uj
                        seg_url = _uj(url, seg)
                        sr, snote = fetch_check(seg_url, hdrs, timeout=8)
                        if sr is not None and sr.status_code in (200, 206) and len(sr.content) > 64:
                            # 分片行本身还是 m3u8(嵌套清单), 继续下钻
                            st = sr.content[:16].lstrip()
                            if st.startswith(b'#EXTM3U') and _depth < 3:
                                return _check_once(seg_url, hdrs, _depth + 1)
                            if '#EXT-X-KEY' in text:
                                out['note'] = 'm3u8+分片OK(加密分片, 跳过字节校验)'
                            else:
                                mok, mkind = media_bytes_ok(sr.content[:512])
                                if mok:
                                    out['note'] = f'm3u8+分片OK({mkind}字节校验通过)'
                                else:
                                    out['status'] = 'fail'
                                    out['note'] = f'分片内容非媒体数据({mkind}), 疑似假直链'
                                    return out
                        else:
                            out['status'] = 'fail'
                            out['note'] = 'm3u8 可达但分片不可用 ' + snote
                            return out
                    else:
                        out['note'] = 'm3u8 可达(未找到分片行)'
                except Exception as e:
                    out['status'] = 'fail'
                    out['note'] = '分片校验异常: ' + str(e)
                    return out
            elif kind == 'html':
                out['status'] = 'warn'
                out['note'] = '网页(可能是解析页/盗链跳转), 建议人工确认'
                return out
            else:
                out['note'] = '直链可访问'
            if 'status' not in out:
                out['status'] = 'ok'
            return out
        out['status'] = 'fail'
        out['note'] = f'HTTP {code}'
        return out

    def check_play_url(url, hdrs, _depth=0):
        """验证播放地址: 首次用爬虫自带头, 被服务器拒绝(HTTP 4xx/5xx)时自动换
        okhttp UA(真机壳同款, 不少视频 CDN 白名单该 UA / 校验 Referer)重试一次;
        网络级失败(超时/DNS)不重试 — fetch_check 已有直连兜底, 避免请求翻倍拖超时"""
        res = _check_once(url, hdrs, _depth)
        if res['status'] == 'fail' and _depth == 0 and str(res.get('note', '')).startswith('HTTP '):
            # okhttp 重试只换 UA, 保留蜘蛛给的 Referer 等头 (旧版全丢,
            # Referer 白名单 CDN 会二次误判; 真机排查实证)
            retry_hdrs = {k: v for k, v in (hdrs or {}).items()
                          if k.lower() != 'user-agent'}
            retry_hdrs['User-Agent'] = 'okhttp/3.15'
            res2 = _check_once(url, retry_hdrs, _depth)
            if res2['status'] != 'fail':
                res2['name'] = res.get('name', '')
                res2['note'] = ('okhttp UA 重试成功: ' + res2.get('note', ''))
                return res2
            res['note'] += ' (okhttp UA 重试同样失败)'
        return res

    play_lines = []
    try:
        play_lines = parse_play_lines()
    except Exception:
        pass

    def _playcheck():
        if not play_lines:
            # 上游分类/详情失败导致解析不出线路 → 跳过(不是播放验证的问题)
            if st_det.get('status') != 'ok':
                raise StageSkip('详情阶段未通过(分类/详情无数据), 无法抽样播放地址')
            raise RuntimeError('详情未解析出任何播放线路')
        MAX_LINES, MAX_EPS = 3, 2
        BUDGET = 80  # 总预算(秒), 阶段超时120s — 慢站每个调用都可能卡满30s, 用尽预算即收工
        t_start = time.time()
        budget_out = False
        report = []
        ok_cnt = 0
        confirmed = False
        for line in play_lines[:MAX_LINES]:
            if confirmed or budget_out:
                break
            line_out = {'flag': line['flag'] or '(默认)', 'episodes': len(line['eps']), 'checks': []}
            for n, u in line['eps'][:MAX_EPS]:
                if time.time() - t_start > BUDGET:
                    budget_out = True
                    break
                # 完整链路: playerContent → 返回的真实播放地址 → HTTP 可达性
                try:
                    pr = _bounded(lambda: sp.playerContent(line['flag'], u, ['']), 30)
                    if isinstance(pr, str):
                        pr = json.loads(pr)
                except TimeoutError:
                    line_out['checks'].append({'name': n[:40], 'url': u[:120],
                                               'status': 'fail', 'note': 'playerContent 卡住超过 30s(站点响应慢)'})
                    continue
                except Exception as e:
                    line_out['checks'].append({'name': n[:40], 'url': u[:120],
                                               'status': 'fail', 'note': f'playerContent 异常 {type(e).__name__}: {e}'})
                    continue
                url = str(pr.get('url') or '')
                parse_mode = str(pr.get('parse') or '0')
                hdrs = pr.get('header') or pr.get('headers') or {}
                if isinstance(hdrs, str):
                    try:
                        hdrs = json.loads(hdrs)
                    except Exception:
                        hdrs = {}
                if not isinstance(hdrs, dict):
                    hdrs = {}
                # 兜底: 默认浏览器 UA + 站点 Referer, 减少防盗链误判
                if url.lower().startswith('http'):
                    from urllib.parse import urlparse as _up
                    _o = _up(url)
                    if not any(k.lower() == 'user-agent' for k in hdrs):
                        hdrs['User-Agent'] = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
                                              'AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
                    if not any(k.lower() == 'referer' for k in hdrs):
                        hdrs['Referer'] = f'{_o.scheme}://{_o.netloc}/'
                # 单地址验证硬上限: m3u8 主清单+分片多级请求最坏可达 100s+, 限时防拖垮阶段
                try:
                    res = _bounded(lambda: check_play_url(url, hdrs), 45)
                except TimeoutError:
                    res = {'url': url[:120], 'status': 'fail', 'note': '单地址验证超过 45s(站点响应过慢)'}
                except Exception as e:
                    res = {'url': url[:120], 'status': 'fail', 'note': f'验证异常 {type(e).__name__}: {e}'}
                res['name'] = n[:40]
                try:
                    res['hdrs'] = json.dumps(hdrs, ensure_ascii=False)
                except Exception:
                    res['hdrs'] = '{}'
                if parse_mode == '1' and res['status'] == 'ok':
                    res['note'] = '[parse=1] ' + res['note']
                if res['status'] == 'ok':
                    ok_cnt += 1
                    confirmed = True  # 已确认可播, 提前收工(慢站 playerContent 可能每次都要网络请求)
                    break
                line_out['checks'].append(res)
            report.append(line_out)
        summary = {
            'lines_total': len(play_lines),
            'lines_checked': len(report),
            'episodes_checked': sum(len(l['checks']) for l in report),
            'ok_count': ok_cnt,
            'detail': report,
        }
        if confirmed:
            summary['note'] = '已确认至少一条地址可播, 其余抽样提前结束'
        if budget_out:
            summary['note'] = (summary.get('note', '') + ' 验证预算用尽, 其余地址未抽完').strip()
        if ok_cnt == 0:
            raise RuntimeError('所有抽样播放地址均不可用: ' + json.dumps(summary, ensure_ascii=False)[:800])
        return summary

    st_chk = run_stage('playcheck', _playcheck, timeout=120)
    result['stages'].append(st_chk)
    save()

    # ---- 7. searchContent + 相关性校验 (抓「任意关键词回热门充数」站) ----
    search_kw = '爱'
    try:
        for it0 in ((st_cat.get('data') or {}).get('list') or []):
            t0 = (it0.get('vod_name') or '').strip()
            if len(t0) >= 2:
                search_kw = t0
                break
    except Exception:
        pass

    _sig = {'v': None}  # 命中的调用签名: 2参(影视仓) / 3参(OK影视) / 1参(裸)

    def _search():
        # 签名梯子: 2参(影视仓) -> 3参(OK影视) -> 1参(裸关键字)
        r = None
        err = None
        for tag, args in (('2参', (search_kw, True)),
                          ('3参', (search_kw, True, '1')),
                          ('1参', (search_kw,))):
            try:
                r = sp.searchContent(*args)
                _sig['v'] = tag
                err = None
                break
            except TypeError as e:
                err = e
        if _sig['v'] is None:
            raise err if err else RuntimeError('searchContent 调用失败')
        if isinstance(r, str):
            r = json.loads(r)
        return r

    st_s = run_stage('search', _search, timeout=45)
    # 相关性评分: 搜索结果片名命中关键词(token)的占比
    # 很多站搜索只做子串匹配不分词, 长片名整串搜必空 → 对片名做 2 字滑窗 token,
    # 任一 token 命中占比达到阈值即算相关(真充数站热门片名不会含片名片段)
    try:
        if st_s['status'] == 'ok':
            d = st_s.get('data')
            lst = (d.get('list') if isinstance(d, dict) else d) or []
            if isinstance(lst, list) and lst:
                import re as _re
                parts = [t for t in _re.split(r'[\s·:：,，。!！?？/·]+', search_kw) if len(t) >= 2] or [search_kw]
                toks = set(parts)
                for p in parts:
                    if len(p) > 2:
                        toks.update(p[i:i + 2] for i in range(len(p) - 1))
                best_pct = 0
                best_tok = search_kw
                for tk in toks:
                    hit = 0
                    for it in lst:
                        nm = str(it.get('vod_name', '')) if isinstance(it, dict) else str(it)
                        if tk in nm:
                            hit += 1
                    pct = int(hit * 100 / len(lst))
                    if pct > best_pct:
                        best_pct, best_tok = pct, tk
                if isinstance(d, dict):
                    d['_relevance'] = {'kw': search_kw, 'hit_pct': best_pct, 'total': len(lst), 'best_tok': best_tok}
                    st_s['data'] = d
                if best_pct < 20:
                    st_s['status'] = 'warn'
                    st_s['error'] = (f'搜索相关性低: 用片名「{search_kw}」搜索, '
                                     f'{len(lst)} 条结果仅 {best_pct}% 命中, 疑似热门数据充数')
    except Exception:
        pass
    # 签名兼容提示: 若非「影视仓2参」成功, 说明只兼容部分壳, 降级为 warn
    if _sig['v'] not in (None, '2参'):
        _note = (f'searchContent 仅兼容 {_sig["v"]} 调用; '
                 f'影视仓壳按 2 参 key,quick 调用会 TypeError, 建议给 pg 加默认值')
        if st_s['status'] == 'ok':
            st_s['status'] = 'warn'
            st_s['error'] = _note
        else:
            st_s['error'] = ((st_s.get('error') or '') + ' | ' + _note).strip(' |')
    if st_s['status'] == 'ok':
        _lst = ((st_s.get('data') or {}).get('list') if isinstance(st_s.get('data'), dict) else None) or []
        if not _lst:
            st_s['status'] = 'warn'; st_s['error'] = 'searchContent 返回空列表'
    result['stages'].append(st_s)


    # ---- 8. cover 封面真字节 + localproxy 协议 ----
    try:
        _pic = ""
        for _src in (st_cat.get('data'), st_hv.get('data')):
            for _it in ((_src or {}).get('list') or []):
                if isinstance(_it, dict) and _it.get('vod_pic'):
                    _pic = str(_it['vod_pic']); break
            if _pic: break
        def _cover():
            if not _pic: raise StageSkip('无封面样本')
            if _pic.startswith('localImg://') or 'proxy?do=py' in _pic:
                from urllib.parse import urlparse as _up2, parse_qs as _pq
                param = {k: v[0] for k, v in _pq(_up2(_pic).query).items()}
                r = sp.localProxy(param)
                if isinstance(r,(list,tuple)) and len(r)>=3 and r[0] in (200,206):
                    body = r[2] if isinstance(r[2],(bytes,bytearray)) else str(r[2]).encode()
                    magic = bytes(body[:4]).hex()
                    if magic.startswith(('ffd8','89504e47','474946','52494646')):
                        return {'pic':_pic[:100],'magic':magic,'via':'localProxy'}
                    raise RuntimeError(f'localProxy封面非图片字节 magic={magic}')
                raise RuntimeError(f'localProxy封面返回异常 {str(r)[:120]}')
            import requests as _rq2
            s2=_rq2.Session(); s2.trust_env=False
            r=s2.get(_pic, headers={'User-Agent':'okhttp/3.15'}, timeout=10, verify=False)
            magic=r.content[:4].hex()
            if r.status_code in (200,206) and magic.startswith(('ffd8','89504e47','474946','52494646')):
                return {'pic':_pic[:100],'magic':magic,'http':r.status_code}
            raise RuntimeError(f'封面非真图 http={r.status_code} magic={magic} ctype={r.headers.get("Content-Type")}')
        st_cov = run_stage('cover', _cover, timeout=20)
        result['stages'].append(st_cov)
    except Exception:
        pass
    _score, _advice = _diagnose(result['stages'], result.get('shell_audit'))
    result['health_score'] = _score
    result['diagnosis'] = _advice
    result['done'] = True
    save()
    print('DONE')


if __name__ == '__main__':
    main()
