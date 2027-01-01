#!/usr/bin/env python3
# 通用冒烟检测：子进程隔离加载单个蜘蛛，stub 壳依赖，依次调 home/category/detail/search/player。
# 输出一行 JSON。判定：home list/category 至少一步有真实数据才 pass（静态 class
# 不算数据，爱撸高清 2026-12-22: WAF 拦时仅静态分类曾被冒烟误判 pass）；全空 needs_live_review；
# 网络类错误 network_blocked；语法/导入/逻辑错 real_fail。
import argparse, contextlib, importlib.util, io, json, re, signal, sys, time, traceback, types
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent / "vendor"
if _VENDOR.is_dir() and str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

NETWORK_RE = re.compile(
    r"timed?\s*out|timeout|connection|connecterror|proxyerror|urlerror|urlopen error|"
    r"name or service not known|temporary failure in name resolution|dns|ssl|eof occurred|"
    r"tunnel connection failed|network is unreachable|connection refused|connection reset|"
    r"\b403\b|\b429\b|\b502\b|\b503\b|\b504\b|forbidden|bad gateway|service unavailable",
    re.I)


class _Resp:
    def __init__(self, status_code=0, text="", content=b"", url="", headers=None):
        self.status_code = status_code
        self.text = text
        self.content = content
        self.url = url
        self.headers = headers or {}
        self.encoding = "utf-8"

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code} {self.url}")


def _real_fetch(url, headers=None, timeout=10, **kw):
    """壳 fetch 的中性实现：真发请求（冒烟要测真站），失败抛错由上层分类。"""
    try:
        import requests
        r = requests.get(url, headers=headers or {}, timeout=timeout, **{
            k: v for k, v in kw.items() if k in ("params", "cookies", "verify", "allow_redirects")})
        return _Resp(r.status_code, r.text, r.content, str(r.url), dict(r.headers))
    except ImportError:
        import urllib.request
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            return _Resp(r.status, body.decode("utf-8", "ignore"), body, r.geturl(), dict(r.headers))


class _BaseSpider:
    """base.spider.Spider 的中性 stub：提供壳常见方法，不做站点逻辑。"""
    def __init__(self, *a, **kw):
        pass

    def init(self, extend=""):
        return None

    def getName(self):
        return self.__class__.__name__

    def log(self, *a, **kw):
        pass

    def fetch(self, url, headers=None, timeout=10, **kw):
        return _real_fetch(url, headers=headers, timeout=timeout, **kw)

    def post(self, url, data=None, headers=None, timeout=10, **kw):
        try:
            import requests
            r = requests.post(url, data=data, headers=headers or {}, timeout=timeout)
            return _Resp(r.status_code, r.text, r.content, str(r.url), dict(r.headers))
        except ImportError:
            raise RuntimeError("post 需要 requests")

    def html(self, text, *a, **kw):
        from lxml import etree
        return etree.HTML(text)

    def getProxyUrl(self, local=False, *a, **kw):
        return ""

    def proxy(self, *a, **kw):
        return None

    def homeContent(self, filter=False):
        return {}

    def homeVideoContent(self):
        return {}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        return {}

    def detailContent(self, ids):
        return {}

    def searchContent(self, key, quick=False, pg="1"):
        return {}

    def playerContent(self, flag, id, vipFlags=None):
        return {}


class _Dummy:
    def __init__(self, *a, **kw):
        pass

    def __call__(self, *a, **kw):
        return _Dummy()

    def __getattr__(self, name):
        return _Dummy()


class _StubModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Dummy


def install_stubs():
    base = _StubModule("base")
    spider_mod = _StubModule("base.spider")
    spider_mod.Spider = _BaseSpider
    local_mod = _StubModule("base.local")
    local_mod.local = _Dummy()
    base.spider = spider_mod
    base.local = local_mod
    for name, mod in (("base", base), ("base.spider", spider_mod), ("base.local", local_mod)):
        sys.modules.setdefault(name, mod)
    try:
        import Crypto
        sys.modules.setdefault("Cryptodome", Crypto)
    except ImportError:
        pass


def _as_list(v):
    if isinstance(v, list):
        return v
    if isinstance(v, dict):
        for k in ("list", "class", "classes", "data"):
            if isinstance(v.get(k), list):
                return v[k]
    return []


def _has_data(step, result):
    if not isinstance(result, dict):
        return bool(result)
    if step == "home":
        return bool(_as_list(result.get("list")))
    if step == "player":
        return bool(str(result.get("url") or "").strip())
    return bool(_as_list(result.get("list")))


def _call(fn, variants):
    """参数签名容错：依次试调用方式，只对 TypeError 换下一种。"""
    last = None
    for args in variants:
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                return fn(*args)
        except TypeError as e:
            last = e
            continue
    raise last


def run_smoke(path, timeout=20, keyword="测试"):
    started = time.time()
    steps = {}
    fatal = None

    def record(step, status, t0, detail=""):
        steps[step] = {"status": status, "duration": round(time.time() - t0, 2),
                       "detail": str(detail)[:300]}

    def verdict(v, detail):
        return {"verdict": v, "path": str(path), "steps": steps, "detail": detail,
                "duration": round(time.time() - started, 2)}

    if timeout and hasattr(signal, "setitimer"):
        def _alarm(sig, frm):
            raise TimeoutError(f"smoke timeout {timeout}s")
        signal.signal(signal.SIGALRM, _alarm)
        signal.setitimer(signal.ITIMER_REAL, timeout)
    try:
        install_stubs()
        p = Path(path)
        sys.path.insert(0, str(p.parent))
        t0 = time.time()
        try:
            spec = importlib.util.spec_from_file_location("smoke_target", str(p))
            mod = importlib.util.module_from_spec(spec)
            with contextlib.redirect_stdout(io.StringIO()):
                spec.loader.exec_module(mod)
        except BaseException as e:  # 语法/导入错
            record("load", "error", t0, f"{type(e).__name__}: {e}")
            if NETWORK_RE.search(f"{type(e).__name__} {e}"):
                return verdict("network_blocked", f"加载期网络错: {e}"[:300])
            return verdict("real_fail", f"加载失败 {type(e).__name__}: {e}"[:300])
        record("load", "ok", t0)

        cls = getattr(mod, "Spider", None)
        if not (isinstance(cls, type) and hasattr(cls, "homeContent")):
            cls = None
            for obj in vars(mod).values():
                if isinstance(obj, type) and obj.__module__ == mod.__name__ \
                        and hasattr(obj, "homeContent"):
                    cls = obj
                    break
        if cls is None:
            record("load", "error", t0, "未找到 Spider/homeContent 类")
            return verdict("real_fail", "未找到 Spider 类或含 homeContent 的类")

        t0 = time.time()
        try:
            try:
                spider = cls()
            except TypeError:
                spider = cls({})
            if hasattr(spider, "init"):
                try:
                    _call(spider.init, [("",), ({},), ()])
                except Exception:
                    pass  # init 失败不致命，home 步会暴露真问题
        except BaseException as e:
            record("init", "error", t0, f"{type(e).__name__}: {e}")
            if NETWORK_RE.search(f"{type(e).__name__} {e}"):
                return verdict("network_blocked", f"实例化网络错: {e}"[:300])
            return verdict("real_fail", f"实例化失败 {type(e).__name__}: {e}"[:300])

        results = {}

        def do(step, fn, variants):
            t = time.time()
            try:
                r = _call(fn, variants)
                results[step] = r
                record(step, "ok" if _has_data(step, r) else "empty", t,
                       "" if _has_data(step, r) else "返回无数据")
            except BaseException as e:
                record(step, "error", t, f"{type(e).__name__}: {e}")
                results[step] = None

        def method(name):
            fn = getattr(spider, name, None)
            return fn if callable(fn) else (lambda *a, **k: {})
        do("home", method("homeContent"), [({},), (False,), ()])
        home = results.get("home") if isinstance(results.get("home"), dict) else {}
        classes = _as_list(home.get("class"))
        tid = None
        if classes and isinstance(classes[0], dict):
            tid = classes[0].get("type_id")
        if tid is None:
            record("category", "skip", time.time(), "home 无 class")
        else:
            do("category", method("categoryContent"),
               [(tid, "1", False, {}), (tid, 1, False, {}), (tid, "1", True, {}),
                (tid, "1"), (tid,)])
        cat_list = _as_list((results.get("category") or {}).get("list")) \
            if isinstance(results.get("category"), dict) else []
        home_list = _as_list(home.get("list"))
        vod_id = None
        for item in cat_list + home_list:
            if isinstance(item, dict) and item.get("vod_id") is not None:
                vod_id = item["vod_id"]
                break
        # search 先于 detail 跑，好给 detail 兜底 vod_id
        do("search", method("searchContent"),
           [(keyword, False), (keyword, False, "1"), (keyword,)])
        if vod_id is None:
            s_list = _as_list((results.get("search") or {}).get("list")) \
                if isinstance(results.get("search"), dict) else []
            for item in s_list:
                if isinstance(item, dict) and item.get("vod_id") is not None:
                    vod_id = item["vod_id"]
                    break
        if vod_id is None:
            record("detail", "skip", time.time(), "无 vod_id")
        else:
            do("detail", method("detailContent"), [([vod_id],), (vod_id,)])
        # player：detail 首条播放地址
        play_flag, play_id = "", None
        d_list = _as_list((results.get("detail") or {}).get("list")) \
            if isinstance(results.get("detail"), dict) else []
        if d_list and isinstance(d_list[0], dict):
            play_flag = str(d_list[0].get("vod_play_from") or "").split("$$$")[0]
            urls = str(d_list[0].get("vod_play_url") or "").split("$$$")[0]
            first = urls.split("#")[0] if urls else ""
            play_id = first.split("$", 1)[1] if "$" in first else (first or None)
        if not play_id:
            record("player", "skip", time.time(), "detail 无播放地址")
        else:
            do("player", method("playerContent"),
               [(play_flag, play_id, []), (play_flag, play_id), ("", play_id, [])])

        ok_steps = [s for s in ("home", "category") if steps.get(s, {}).get("status") == "ok"]
        errors = {s: v["detail"] for s, v in steps.items() if v["status"] == "error"}
        net_errors = {s: d for s, d in errors.items() if NETWORK_RE.search(d)}
        summary = " ".join(f"{s}={steps[s]['status']}" for s in
                           ("home", "category", "detail", "search", "player") if s in steps)
        if ok_steps:
            return verdict("pass", f"冒烟通过（{summary}）")
        if net_errors:
            return verdict("network_blocked", f"网络类错误（{summary}）: {list(net_errors.values())[0]}"[:300])
        if errors:
            return verdict("real_fail", f"逻辑错误（{summary}）: {list(errors.values())[0]}"[:300])
        return verdict("needs_live_review", f"全部为空/跳过，待定性（{summary}）")
    finally:
        if timeout and hasattr(signal, "setitimer"):
            signal.setitimer(signal.ITIMER_REAL, 0)


def main(argv=None):
    ap = argparse.ArgumentParser(description="蜘蛛通用冒烟检测")
    ap.add_argument("path")
    ap.add_argument("--timeout", type=float, default=20)
    ap.add_argument("--keyword", default="测试")
    args = ap.parse_args(argv)
    try:
        out = run_smoke(args.path, timeout=args.timeout, keyword=args.keyword)
    except BaseException as e:
        out = {"verdict": "network_blocked" if NETWORK_RE.search(str(e)) else "real_fail",
               "path": args.path, "steps": {}, "detail": f"{type(e).__name__}: {e}"[:300],
               "duration": 0}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["verdict"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
