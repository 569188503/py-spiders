#!/usr/bin/env python3
"""PY 删减/增加时同步回写纯净 KY.json / 全量 x.json。

规矩（用户 2026-12-21）：纯净的站放纯净配置，全量的站放全量配置。
以平台 DB（source_category 纯净/全量）为准比对两配置 sites 的 py 条目：
  新增 py   -> 按分类生成 site 条目（api 用 source_url 原样；无 source_url 的
               合并文件用相对路径 ./py/<文件名> 或 ./X/py/<文件名>，文件须先传网盘）
  删除 py   -> 从对应配置删条目（配置里有、平台没有）
  失效 py   -> verdict=abnormal 或 last_category=known_down 且在 config.json
               expired_confirmed（用户确认失效名单，文件名或平台名）内的，
               配置条目同步删且不再新增；待观察（observe/network_blocked/
               needs_live_review）未确认失效的不删
  分类变更  -> 在两配置间迁移条目
非 py 条目（csp_/js/采集接口/直播/parses 等）原样保留不动。

默认 dry-run 只输出增删清单；--apply 才写本地 incoming/configs 副本（改前备份、
JSON 校验）。覆盖网盘不在本工具内，由巡查流程浏览器上传原路径完成。
正式回写开关：config.json 的 config_writeback_enabled，默认 false；
--apply 时若开关未开需加 --force（人工确认口径后使用）。
"""
import argparse, json, pathlib, shutil, sqlite3, sys, urllib.parse
from datetime import datetime, timezone, timedelta

BASE = pathlib.Path(__file__).resolve().parent
CONFIGS = {
    "纯净": {"file": BASE / "incoming/configs/KY.json",
             "url": "https://your-pan.example/raw/tvbox/KY.json",
             "rel_prefix": "./py/"},
    "全量": {"file": BASE / "incoming/configs/x.json",
             "url": "https://your-pan.example/raw/tvbox/x.json",
             "rel_prefix": "./X/py/"},
}


def now_iso():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds")


def is_py_api(api):
    return str(api or "").strip().lower().split("?")[0].endswith(".py")


def resolve(config_url, api):
    return urllib.parse.unquote(urllib.parse.urljoin(config_url, str(api).strip()))


def api_filename(api):
    return pathlib.PurePosixPath(urllib.parse.urlparse(str(api).strip()).path).name


def load_platform():
    cat = json.loads((BASE / "data/catalog.json").read_text(encoding="utf-8"))["items"]
    urlmap = {}
    for x in cat:
        urlmap.setdefault((x["source_category"], x["filename"]), x.get("source_url"))
    conn = sqlite3.connect(BASE / "data/monitor.db")
    conn.row_factory = sqlite3.Row
    plat = []
    for r in conn.execute(
            "SELECT name,path,source_category,content_category,site_name,display_name,verdict,last_category "
            "FROM files WHERE source_category IN ('纯净','全量')"):
        d = dict(r)
        d["filename"] = pathlib.Path(d["path"]).name
        d["source_url"] = urlmap.get((d["source_category"], d["filename"]))
        plat.append(d)
    return plat


def load_config(src, fetch=False):
    cfg = CONFIGS[src]
    if fetch:
        import requests
        r = requests.get(cfg["url"], timeout=60, headers={"User-Agent": "Mozilla/5.0"})
        r.raise_for_status()
        return json.loads(r.content.decode("utf-8-sig"))
    return json.loads(cfg["file"].read_text(encoding="utf-8-sig"))


def new_site_entry(src, p):
    api = p["source_url"] or (CONFIGS[src]["rel_prefix"] + p["filename"])
    stem = pathlib.Path(p["filename"]).stem
    return {"key": stem, "name": p.get("site_name") or stem, "type": 3, "api": api,
            "searchable": 1, "quickSearch": 1, "filterable": 0,
            "changeable": 1, "playerType": 2}


# 同站别名：配置文件名 -> 平台文件名（红果配置只留 ./py/红果.py 一条，
# 平台红果短剧/红果※短剧视为已在配置，不再新增）
ALIASES = {"红果.py": ["红果短剧.py", "红果※短剧.py"]}


def expired_confirmed():
    cfg_file = BASE / "config.json"
    if cfg_file.exists():
        return set(json.loads(cfg_file.read_text(encoding="utf-8"))
                   .get("expired_confirmed") or [])
    return set()


def is_expired(p, confirmed):
    if p.get("verdict") != "abnormal" and p.get("last_category") != "known_down":
        return False
    return p["filename"] in confirmed or p["name"] in confirmed


def plan(fetch=False):
    plat = load_platform()
    confirmed = expired_confirmed()
    expired = [p for p in plat if is_expired(p, confirmed)]
    expired_ids = {id(p) for p in expired}
    by_url, by_name = {}, {}
    for p in plat:
        if p["source_url"]:
            by_url.setdefault(p["source_url"], []).append(p)
        by_name.setdefault((p["source_category"], p["filename"]), []).append(p)
    configs = {src: load_config(src, fetch) for src in CONFIGS}
    matched = set()          # id(p) 已在某配置出现
    adds, deletes, migrates = [], [], []
    for src, data in configs.items():
        for site in data.get("sites", []):
            if not is_py_api(site.get("api")):
                continue
            url = resolve(CONFIGS[src]["url"], site["api"])
            fname = api_filename(site["api"])
            cands = by_url.get(url) or by_name.get((src, fname)) or \
                [p for (s, f), ps in by_name.items() if f == fname for p in ps]
            if fname in ALIASES:
                alias_cands = [p for af in ALIASES[fname]
                               for p in by_name.get((src, af), [])]
                if alias_cands:
                    for p in alias_cands:
                        matched.add(id(p))
                    continue
            if not cands:
                deletes.append({"config": src, "key": site.get("key"),
                                "name": site.get("name"), "api": site.get("api"),
                                "reason": "配置有、平台无（已删减或未接入）"})
                continue
            p = cands[0]
            if id(p) in expired_ids:
                deletes.append({"config": src, "key": site.get("key"),
                                "name": site.get("name"), "api": site.get("api"),
                                "reason": "失效已确认（abnormal/known_down+用户确认），同步删除"})
                matched.add(id(p))
                continue
            matched.add(id(p))
            if p["source_category"] != src:
                migrates.append({"from": src, "to": p["source_category"],
                                 "filename": p["filename"], "name": p["name"],
                                 "key": site.get("key"), "api": site.get("api")})
    for p in plat:
        if id(p) in expired_ids:
            continue  # 失效已确认：不新增回配置
        if id(p) not in matched:
            adds.append({"config": p["source_category"], "filename": p["filename"],
                         "name": p["name"], "site_name": p.get("site_name"),
                         "source_url": p["source_url"], "verdict": p.get("verdict"),
                         "last_category": p.get("last_category"),
                         "entry": new_site_entry(p["source_category"], p)})
    dupes = []
    for src, data in configs.items():
        seen = set()
        for site in data.get("sites", []):
            if not is_py_api(site.get("api")):
                continue
            key = resolve(CONFIGS[src]["url"], site["api"])
            if key in seen:
                dupes.append({"config": src, "key": site.get("key"),
                              "name": site.get("name"), "api": site.get("api")})
            seen.add(key)
    return {"generated_at": now_iso(), "platform_total": len(plat),
            "adds": adds, "deletes": deletes, "migrates": migrates,
            "dupes": dupes}, configs, plat


def apply_plan(result, configs):
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = BASE / "backups" / f"config-writeback-{stamp}"
    backup_dir.mkdir(parents=True, exist_ok=True)
    for src, cfg in CONFIGS.items():
        if cfg["file"].exists():
            shutil.copy2(cfg["file"], backup_dir / cfg["file"].name)
    del_keys = {(d["config"], d["api"]) for d in result["deletes"]}
    mig_keys = {(m["from"], m["api"]) for m in result["migrates"]}
    moved = {}
    for src, data in configs.items():
        kept = []
        seen_py = set()
        for site in data.get("sites", []):
            if is_py_api(site.get("api")):
                rkey = resolve(CONFIGS[src]["url"], site["api"])
                if rkey in seen_py:
                    continue  # 重复 py 条目去重，保留首条
                seen_py.add(rkey)
            if is_py_api(site.get("api")) and (src, site.get("api")) in del_keys:
                continue
            if is_py_api(site.get("api")) and (src, site.get("api")) in mig_keys:
                moved[(src, site.get("api"))] = site
                continue
            kept.append(site)
        data["sites"] = kept
    for m in result["migrates"]:
        site = moved.get((m["from"], m["api"]))
        if site:
            configs[m["to"]]["sites"].append(site)
    for a in result["adds"]:
        configs[a["config"]]["sites"].append(a["entry"])
    for src, cfg in CONFIGS.items():
        text = json.dumps(configs[src], ensure_ascii=False, indent=2)
        json.loads(text)  # 合法性校验，失败不落盘
        cfg["file"].write_text(text + "\n", encoding="utf-8")
    return str(backup_dir)


def main():
    ap = argparse.ArgumentParser(description="PY增删同步回写 KY.json/x.json（默认 dry-run）")
    ap.add_argument("--apply", action="store_true", help="写本地配置副本（改前备份）")
    ap.add_argument("--force", action="store_true", help="开关未开时人工确认后强制 apply")
    ap.add_argument("--fetch", action="store_true", help="拉网盘现行配置比对（默认用本地副本）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 清单")
    args = ap.parse_args()

    result, configs, _ = plan(fetch=args.fetch)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"平台 {result['platform_total']} 个 py；新增 {len(result['adds'])}、"
              f"删除 {len(result['deletes'])}、迁移 {len(result['migrates'])}、"
              f"去重 {len(result.get('dupes', []))}")
        for a in result["adds"]:
            print(f"  + [{a['config']}] {a['filename']} api={a['entry']['api']} "
                  f"verdict={a['verdict']} last={a['last_category']}")
        for d in result["deletes"]:
            print(f"  - [{d['config']}] {d['key']} api={d['api']}（{d['reason']}）")
        for d in result.get("dupes", []):
            print(f"  = [{d['config']}] 重复 {d['key']} api={d['api']}")
        for m in result["migrates"]:
            print(f"  > {m['filename']} {m['from']}->{m['to']} api={m['api']}")
    if args.apply:
        enabled = False
        cfg_file = BASE / "config.json"
        if cfg_file.exists():
            enabled = bool(json.loads(cfg_file.read_text(encoding="utf-8"))
                           .get("config_writeback_enabled", False))
        if not enabled and not args.force:
            print("config_writeback_enabled 未开，拒绝 apply（确认口径后开开关或加 --force）",
                  file=sys.stderr)
            return 2
        backup = apply_plan(result, configs)
        print(f"已写本地副本，备份 {backup}；覆盖网盘需巡查流程浏览器上传原路径")
    return 0


if __name__ == "__main__":
    sys.exit(main())
