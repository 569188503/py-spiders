#!/usr/bin/env python3
import argparse, ast, hashlib, json, pathlib, re, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, timedelta

BASE = pathlib.Path(__file__).resolve().parent
WORKSPACE = BASE.parent
DEFAULT_CONFIGS = {
    "纯净": "https://your-pan.example/raw/tvbox/KY.json",
    "全量": "https://your-pan.example/raw/tvbox/x.json",
}
ADULT_WORDS = ["色","涩","成人","黄色","小黄","黄站","黄果","麻豆","含羞草","桃花","温柔乡","BB鸡","爱看XX","情欲","无码","黑料","三级片","番号","撸","萝莉","人妖","乱伦","女同","男同","蜜桃","魅惑","涩情","重口味","咪咪","奶头","淫","爱欲","禁片"]
ADULT_RE = re.compile(r"(?<![A-Za-z])(AV|JAV)(?![A-Za-z])|porn|sex|xxx|hentai|hanime|xvideos|xhamster|beeg", re.I)
OTHER_WORDS = ["工具","网盘","云盘","音乐","小说","漫画","听书","电台","广播","壁纸","天气","游戏","广场舞","DJ","有声","相声","评书","新闻","助手","磁力搜索"]

def now_iso():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")

def fetch_bytes(src, timeout=30):
    if src.startswith("file://"):
        return pathlib.Path(urllib.parse.unquote(urllib.parse.urlparse(src).path)).read_bytes()
    p = pathlib.Path(src).expanduser()
    if "://" not in src and p.exists():
        return p.read_bytes()
    last = None
    for _ in range(3):
        try:
            try:
                import requests
                r = requests.get(src, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
                r.raise_for_status()
                return r.content
            except ImportError:
                pass
            req = urllib.request.Request(urllib.parse.quote(src, safe=":/?&=#%"),
                                         headers={"User-Agent": "Mozilla/5.0",
                                                  "Accept-Encoding": "identity"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                data = r.read()
                expect = r.headers.get("Content-Length")
                if expect and len(data) != int(expect):
                    raise IOError(f"truncated {len(data)}/{expect}")
                return data
        except Exception as e:
            last = e
    raise last

def tolerant_json(raw):
    text = raw.decode("utf-8-sig", errors="replace")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"(?m)^\s*//.*$", "", text)
    text = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(text)

def resolve_api(config_src, api):
    api = api.strip()
    if "://" in config_src:
        return urllib.parse.unquote(urllib.parse.urljoin(config_src, api))
    base = pathlib.Path(config_src).expanduser().resolve().parent
    return str((base / api).resolve()) if "://" not in api else api

def extract_py_sites(config_src, data):
    out = {}
    for site in data.get("sites", []) if isinstance(data, dict) else []:
        api = str(site.get("api", "")).strip()
        if not api.lower().split("?")[0].endswith(".py"):
            continue
        url = resolve_api(config_src, api)
        entry = out.setdefault(url, {"source_url": url, "sites": []})
        entry["sites"].append({"key": site.get("key"), "name": site.get("name"),
                                "api": api, "ext": site.get("ext"), "type": site.get("type")})
    return out

def classify(url, site_name, filename):
    hay = f"{site_name or ''} {filename}"
    if "/X/py/" in url:
        return "成人", "URL 路径含 /X/py/"
    if any(w in hay for w in ADULT_WORDS) or ADULT_RE.search(hay):
        return "成人", "名称/文件名含成人关键词"
    if "短剧" in hay or "duanju" in hay.lower():
        return "短剧", "名称/文件名含短剧"
    if "直播" in hay:
        return "直播", "名称/文件名含直播"
    if any(w in hay for w in OTHER_WORDS) and "动漫" not in hay:
        return "其他", "名称/文件名含非影视关键词"
    return "影视", "未命中其他分类"

HIGH_TEXT = [
    ("shell_path", re.compile(r"/bin/sh|/bin/bash|powershell|cmd\.exe")),
    ("credential_path", re.compile(r"\.ssh/|\.aws/|\.gnupg/|Login Data|cookies\.sqlite|keychain|authorized_keys")),
    ("write_etc", re.compile(r"open\s*\(\s*['\"]/etc/")),
]
def security_scan(text):
    hits = []
    def add(pattern, level, sample=""):
        hits.append({"pattern": pattern, "level": level, "count": 1, "sample": sample[:120]})
    for name, rx in HIGH_TEXT:
        m = rx.search(text)
        if m:
            add(name, "high", text[max(0, m.start()-30):m.start()+60].replace("\n", " "))
    big_b64 = bool(re.search(r"[A-Za-z0-9+/=]{1000,}", text))
    if big_b64:
        add("large_base64_blob", "medium", "base64 blob >=1000")
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return hits, True
    has_exec_eval = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        dotted = ""
        if isinstance(fn, ast.Attribute):
            parts = []
            cur = fn
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr); cur = cur.value
            if isinstance(cur, ast.Name):
                parts.append(cur.id)
            dotted = ".".join(reversed(parts))
        elif isinstance(fn, ast.Name):
            dotted = fn.id
        if dotted in ("os.system", "os.popen", "shutil.rmtree", "pty.spawn", "os.dup2"):
            add(dotted, "high", dotted)
        elif dotted.startswith("subprocess.") or dotted == "ctypes.CDLL":
            add(dotted, "high", dotted)
        elif dotted in ("eval", "exec"):
            has_exec_eval = True
            add(dotted, "medium", dotted)
        elif dotted in ("os.remove", "os.unlink", "os.rmdir"):
            arg = ast.unparse(node.args[0]) if node.args else ""
            if any(x in arg for x in ("~", "/etc", "*", "expanduser", "home")):
                add(dotted + "_dangerous", "high", arg)
            else:
                add(dotted, "medium", arg)
        elif dotted in ("pickle.loads", "marshal.loads", "dill.loads"):
            add(dotted, "medium", dotted)
        elif dotted.endswith("socket.connect") or dotted == "socket.socket":
            add(dotted, "medium", dotted)
    if big_b64 and has_exec_eval:
        add("base64+exec/eval", "high", "")
    return hits, any(h["level"] == "high" for h in hits)

def main():
    ap = argparse.ArgumentParser(description="每日拉取纯净/全量配置，发现新 py 自动接入监控")
    ap.add_argument("--apply", action="store_true", help="下载新 py 并入库（默认 dry-run 只报告）")
    ap.add_argument("--catalog", default=str(BASE / "data" / "catalog.json"))
    ap.add_argument("--state", default=str(BASE / "data" / "config_state.json"))
    ap.add_argument("--spiders-dir", default=str(WORKSPACE / "spiders"))
    ap.add_argument("--config", action="append", default=[], metavar="来源=URL或路径",
                    help="覆盖配置源，可重复；默认纯净 KY + 全量 x")
    ap.add_argument("--timeout", type=int, default=30)
    a = ap.parse_args()

    configs = dict(DEFAULT_CONFIGS)
    for c in a.config:
        k, _, v = c.partition("=")
        configs[k] = v

    catalog_path = pathlib.Path(a.catalog)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8")) if catalog_path.exists() else {"items": []}
    items = catalog.get("items", [])
    known = {urllib.parse.unquote(str(it.get("source_url", ""))) for it in items}

    state_path = pathlib.Path(a.state)
    prev_state = {}
    if state_path.exists():
        try:
            prev_state = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            prev_state = {}

    report = {"checked_at": now_iso(), "apply": a.apply, "new": [], "removed": [],
              "changed_config": {}, "counts": {}, "applied": [], "errors": []}
    all_current = {}
    new_state = {}
    for source, src in configs.items():
        try:
            raw = fetch_bytes(src, a.timeout)
            data = tolerant_json(raw)
        except Exception as e:
            report["errors"].append({"source": source, "config": src, "error": str(e)})
            continue
        digest = hashlib.sha256(raw).hexdigest()
        prev = (prev_state.get("configs") or {}).get(source, {})
        report["changed_config"][source] = {
            "config": src, "sha256": digest,
            "changed": prev.get("sha256") != digest,
            "previous_sha256": prev.get("sha256"),
        }
        new_state[source] = {"config": src, "sha256": digest, "checked_at": report["checked_at"]}
        sites = extract_py_sites(src, data)
        report["counts"][source] = {"sites_total": len(data.get("sites", [])) if isinstance(data, dict) else 0,
                                    "unique_py_urls": len(sites)}
        for url, entry in sites.items():
            if url in all_current:
                continue
            entry["source_category"] = source
            all_current[url] = entry
            if url not in known:
                s0 = entry["sites"][0]
                report["new"].append({"source_url": url, "source_category": source,
                                      "site_name": s0.get("name"), "key": s0.get("key"),
                                      "sites": entry["sites"]})
    for it in items:
        url = urllib.parse.unquote(str(it.get("source_url", "")))
        if url and url not in all_current and not report["errors"]:
            report["removed"].append({"source_url": url, "name": it.get("name"),
                                      "source_category": it.get("source_category")})
    report["counts"]["catalog_items"] = len(items)
    report["counts"]["current_unique_py_urls"] = len(all_current)
    report["counts"]["new"] = len(report["new"])
    report["counts"]["removed"] = len(report["removed"])

    if a.apply and report["new"]:
        spiders_dir = pathlib.Path(a.spiders_dir)
        for n in report["new"]:
            url, source = n["source_url"], n["source_category"]
            filename = urllib.parse.unquote(pathlib.PurePosixPath(urllib.parse.urlparse(url).path).name) \
                if "://" in url else pathlib.Path(url).name
            if not filename.endswith(".py"):
                filename += ".py"
            content_cat, reason = classify(url, n["site_name"], filename)
            item = {"name": filename[:-3], "filename": filename, "source_category": source,
                    "content_category": content_cat, "classification_reason": reason,
                    "site_name": n["site_name"], "key": n["key"],
                    "ext": n["sites"][0].get("ext"), "source_url": url, "sites": n["sites"],
                    "attempts": 0, "http_status": None, "content_type": None, "error": None,
                    "size": None, "sha256": None,
                    "same_name_as_existing_root": (WORKSPACE / filename).exists(),
                    "filename_collision_suffix": None, "download_status": "failed",
                    "local_path": None, "risk_level": "low", "risk_hits": [],
                    "quarantine": False, "syntax_ok": None, "syntax_error": None,
                    "added_by": "config_sync", "added_at": report["checked_at"]}
            data = None
            for attempt in (1, 2):
                item["attempts"] = attempt
                try:
                    data = fetch_bytes(url, a.timeout)
                    item["http_status"] = 200
                    break
                except Exception as e:
                    item["error"] = str(e)
            if data:
                text = data.decode("utf-8", errors="replace")
                if text.lstrip().startswith("<") or len(data) == 0:
                    item["download_status"] = "not_python"
                    item["error"] = "empty or HTML content"
                else:
                    hits, quarantine = security_scan(text)
                    item["risk_hits"] = hits
                    item["quarantine"] = quarantine
                    item["risk_level"] = "high" if quarantine else ("medium" if hits else "low")
                    try:
                        compile(text, filename, "exec")
                        item["syntax_ok"] = True
                    except SyntaxError as e:
                        item["syntax_ok"] = False
                        item["syntax_error"] = str(e)
                    dest_dir = spiders_dir / source / content_cat
                    dest_dir.mkdir(parents=True, exist_ok=True)
                    dest = dest_dir / filename
                    if dest.exists() and hashlib.sha256(dest.read_bytes()).hexdigest() != hashlib.sha256(data).hexdigest():
                        import datetime, shutil
                        bak_dir = pathlib.Path(__file__).parent / "backups" / "config-sync" / datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
                        bak_dir.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(dest, bak_dir / filename)
                    dest.write_bytes(data)
                    item["download_status"] = "ok"
                    item["size"] = len(data)
                    item["sha256"] = hashlib.sha256(data).hexdigest()
                    try:
                        item["local_path"] = "spiders/" + dest.relative_to(spiders_dir).as_posix()
                    except ValueError:
                        item["local_path"] = str(dest)
            items.append(item)
            report["applied"].append({"name": item["name"], "source_url": url,
                                      "source_category": source, "content_category": content_cat,
                                      "download_status": item["download_status"],
                                      "quarantine": item["quarantine"],
                                      "syntax_ok": item["syntax_ok"],
                                      "local_path": item["local_path"]})
        catalog["items"] = items
        catalog["generated_at"] = report["checked_at"]
        tmp = catalog_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(catalog_path)

    if not report["errors"]:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps({"configs": new_state}, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["errors"] else 0

if __name__ == "__main__":
    sys.exit(main())
