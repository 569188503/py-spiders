#!/usr/bin/env python3
# py 监控平台核心：串行检测、分类、确定性自动修复、修复队列。零依赖标准库。
import argparse, hashlib, json, math, os, py_compile, random, re, shutil, sqlite3, subprocess, sys, threading, time
from datetime import datetime, timedelta
from pathlib import Path
_vendor = Path(__file__).resolve().parent / "tester" / "vendor"
if _vendor.is_dir() and str(_vendor) not in sys.path:
    sys.path.insert(0, str(_vendor))

BASE = Path(__file__).resolve().parent
LABELS = {
    "pass": "正常", "known_down": "已知挂", "network_blocked": "环境出网拦",
    "needs_live_review": "待定性", "real_fail": "真失败", "syntax_error": "语法错误",
    "timeout": "超时", "no_selftest": "无自测", "unknown": "未检测", "quarantine": "隔离",
}
RANK = {"pass": 0, "no_selftest": 0, "quarantine": 0, "unknown": 1, "known_down": 2,
        "network_blocked": 2, "needs_live_review": 2, "timeout": 3,
        "real_fail": 4, "syntax_error": 5}
NETWORK_PATTERNS = (
    "Tunnel connection failed", "URLError", "urlopen error",
    "Name or service not known", "Temporary failure in name resolution",
    "Connection refused", "Network is unreachable", "Connection reset",
    "timed out", "TimeoutError", "ssl.SSLError", "SSLEOFError",
)
EMPTY_PATTERNS = ("search rows=0", "empty list", "detailContent    FAIL  lines=0")
QUEUE_CATS = {"real_fail", "syntax_error", "timeout"}
OBSERVE_CATS = {"network_blocked", "needs_live_review"}
STATE_LABELS = {
    "normal": "正常", "suspected": "疑似异常", "confirmed_fault": "确认故障",
    "recovery_observe": "恢复观察", "known_down": "已知挂", "quarantine": "隔离",
    "observe": "待定性观察", "no_selftest": "无自测", "unknown": "未检测",
}
STATUS_POINTS = {"pass": 30, "no_selftest": 20, "quarantine": 10, "needs_live_review": 15,
                 "network_blocked": 15, "known_down": 5, "unknown": 10,
                 "real_fail": 0, "syntax_error": 0, "timeout": 0}
NO_HISTORY_SCORE = {"pass": 85, "no_selftest": 70, "quarantine": 50, "needs_live_review": 55,
                    "network_blocked": 55, "known_down": 25, "unknown": 50,
                    "real_fail": 10, "syntax_error": 10, "timeout": 10}
DIAGNOSIS = {
    "pass": ("运行与播放链检测正常", "保持每日巡查即可"),
    "no_selftest": ("只有语法验证，无自测覆盖运行与播放链", "补自测后纳入完整监控"),
    "known_down": ("已知挂：上游域名/接口已失效", "等待新域名或用户提供材料，不重复修复"),
    "network_blocked": ("疑似本机出网受限或网络抖动，未必是蜘蛛故障", "先复测确认，不改代码"),
    "needs_live_review": ("返回为空，可能是样本失效或上游变化，尚待定性", "用新鲜样本复测后再决定是否修"),
    "real_fail": ("播放链或接口真故障", "已入修复队列，自动修复后复检销项"),
    "syntax_error": ("文件语法损坏，无法运行", "优先从 known-good 快照恢复并复检"),
    "timeout": ("检测超时，接口响应过慢或挂起", "自动重试一次，仍超时入队排查"),
    "unknown": ("尚未检测", "先跑一次完整检测"),
    "quarantine": ("隔离文件：纳入列表但不执行检测、不入修复队列", "人工审查后再决定是否解除隔离"),
}

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Asia/Shanghai")
except Exception:
    TZ = None

def now_str():
    return datetime.now(TZ).isoformat(timespec="seconds")

def tail_text(out, lines=30, limit=4000):
    ls = [l for l in (out or "").splitlines() if l.strip()]
    return "\n".join(ls[-lines:])[-limit:]


def _tester_runner():
    here = Path(__file__).resolve().parent
    for cand in (here / "tester" / "test_runner.py",
                 here.parent.parent / "spider-tester" / "scripts" / "test_runner.py"):
        if cand.exists():
            return cand
    return here / "tester" / "test_runner.py"

class Monitor:
    def __init__(self, config_path=None, base_dir=None):
        self.base = Path(base_dir).expanduser() if base_dir else BASE
        cfg_path = Path(config_path).expanduser() if config_path else self.base / "config.json"
        self.config = {}
        if cfg_path.exists():
            self.config = json.loads(cfg_path.read_text(encoding="utf-8"))
        self.host = self.config.get("host", "127.0.0.1")
        self.port = int(self.config.get("port", 8766))
        self.watch_dirs = [Path(p).expanduser() for p in self.config.get("watch_dirs", ["~/workspace"])]
        self.known_down = set(self.config.get("known_down", ["橘汁视频", "SpankBang"]))
        self.only_film_spiders = bool(self.config.get("only_film_spiders", False))
        self.exclude_names = set(self.config.get("exclude_names", []))
        self.include_names = set(self.config.get("include_names", []))
        self.timeout = int(self.config.get("selftest_timeout", 120))
        self.smoke_timeout = float(self.config.get("smoke_timeout", 20))
        self.spiders_dir = Path(self.config.get("spiders_dir", "~/workspace/spiders")).expanduser()
        self.catalog_path = self.config.get("catalog_path", "data/catalog.json")
        self._discover_cache = None
        self._discover_sig = None
        self.data_dir = self._rel(self.config.get("data_dir", "data"))
        self.backups_dir = self._rel(self.config.get("backups_dir", "backups"))
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.backups_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "monitor.db"
        self._db_lock = threading.Lock()
        self._run_lock = threading.Lock()
        self.progress = {"running": False, "mode": None, "current": None,
                         "done": 0, "total": 0, "started_at": None, "last_result": None}
        self._init_db()

    def _rel(self, p):
        p = Path(p).expanduser()
        return p if p.is_absolute() else self.base / p

    def _conn(self):
        c = sqlite3.connect(str(self.db_path), timeout=30)
        c.row_factory = sqlite3.Row
        return c

    def _init_db(self):
        with self._db_lock, self._conn() as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS files(
              name TEXT PRIMARY KEY, path TEXT, selftest_path TEXT, has_selftest INTEGER,
              size INTEGER, brand_present INTEGER, last_category TEXT DEFAULT 'unknown',
              last_checked_at TEXT, last_duration REAL, last_detail TEXT);
            CREATE TABLE IF NOT EXISTS runs(
              id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, started_at TEXT,
              duration REAL, category TEXT, detail TEXT, output_tail TEXT, mode TEXT);
            CREATE TABLE IF NOT EXISTS repairs(
              id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, created_at TEXT,
              action TEXT, result TEXT, backup_path TEXT, detail TEXT);
            CREATE TABLE IF NOT EXISTS queue(
              name TEXT PRIMARY KEY, file_path TEXT, selftest_path TEXT, category TEXT,
              evidence TEXT, first_seen TEXT, last_seen TEXT, status TEXT, note TEXT);
            """)
            cols = {r[1] for r in c.execute("PRAGMA table_info(files)")}
            for col, typ in (("display_name", "TEXT"), ("rel_path", "TEXT"),
                             ("source_category", "TEXT"), ("content_category", "TEXT"),
                             ("site_name", "TEXT"), ("quarantine", "INTEGER DEFAULT 0"),
                             ("risk", "TEXT"), ("verdict", "TEXT"),
                             ("verdict_basis", "TEXT"), ("confidence", "INTEGER"),
                             ("attempts_detail", "TEXT"), ("tester_category", "TEXT"),
                             ("tester_basis", "TEXT"), ("tester_at", "TEXT"),
                             ("tester_stages", "TEXT")):
                if col not in cols:
                    c.execute(f"ALTER TABLE files ADD COLUMN {col} {typ}")

    # ---------- 发现 ----------
    KNOWN_SOURCES = ("纯净", "全量")
    KNOWN_CONTENTS = ("影视", "短剧", "直播", "成人", "其他")
    ADULT_HINTS = ("av", "黄", "黑料", "麻豆", "slutr", "spankbang", "getav", "xvideos",
                   "hanime", "missav", "koreanporn", "rou", "肉", "91", "mjv", "wuye", "成人")

    @classmethod
    def derive_content(cls, name):
        low = name.lower()
        if "短剧" in name:
            return "短剧"
        if "直播" in name:
            return "直播"
        if any(h in low for h in cls.ADULT_HINTS):
            return "成人"
        return "影视"

    def _catalog_file(self):
        cp = Path(str(self.catalog_path)).expanduser()
        if cp.is_absolute():
            return cp
        for cand in (self.spiders_dir / cp, self.base / cp,
                     self.spiders_dir / "catalog.json", self.spiders_dir / "data" / "catalog.json"):
            if cand.exists():
                return cand
        return self.spiders_dir / cp

    def _load_catalog(self):
        """catalog 兼容 list / {items|files|spiders|entries:[...]} / {path: meta} 三种形状。"""
        f = self._catalog_file()
        index = {}
        if not f.exists():
            return index
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            return index
        items = []
        if isinstance(data, list):
            items = data
        elif isinstance(data, dict):
            for k in ("items", "files", "spiders", "entries", "catalog"):
                if isinstance(data.get(k), list):
                    items = data[k]
                    break
            else:
                items = [{"local_path": k, **v} for k, v in data.items() if isinstance(v, dict)]
        for it in items:
            if not isinstance(it, dict):
                continue
            lp = it.get("local_path") or it.get("rel_path") or it.get("path") or it.get("file")
            if not lp:
                continue
            norm = str(lp).replace(chr(92), "/").lstrip("./")
            keys = {norm}
            for prefix in ("spiders/", "workspace/spiders/", "workspace/"):
                if norm.startswith(prefix):
                    keys.add(norm[len(prefix):])
            parts = norm.split("/")
            for i in range(max(0, len(parts) - 1)):  # 后缀至少含一层目录，避免同名误配
                keys.add("/".join(parts[i:]))
            for k in keys:
                index.setdefault(k, it)
        return index

    @staticmethod
    def _catalog_meta(it):
        if not it:
            return {}
        q = it.get("quarantine")
        if isinstance(q, str):
            q = q.strip().lower() in ("1", "true", "yes", "quarantine", "隔离")
        return {
            "source_category": it.get("source_category") or it.get("source"),
            "content_category": it.get("content_category") or it.get("content") or it.get("category"),
            "site_name": it.get("site_name") or it.get("name") or it.get("title"),
            "quarantine": bool(q),
            "risk": it.get("risk"),
        }

    def _discover_signature(self):
        sig = []
        for d in self.watch_dirs:
            if d.is_dir():
                sig += [(str(p), p.stat().st_mtime_ns, p.stat().st_size)
                        for p in sorted(d.glob("*.py"))]
        if self.spiders_dir.is_dir():
            sig += [(str(p), p.stat().st_mtime_ns, p.stat().st_size)
                    for p in sorted(self.spiders_dir.rglob("*.py"))]
        cf = self._catalog_file()
        sig.append(("catalog", cf.stat().st_mtime_ns if cf.exists() else 0))
        return tuple(sig)

    def discover(self):
        sig = self._discover_signature()
        if self._discover_cache is not None and sig == self._discover_sig:
            return {k: dict(v) for k, v in self._discover_cache.items()}
        found = {}
        # 1) 现有根目录（原名不变，source=现有）
        for d in self.watch_dirs:
            if not d.is_dir():
                continue
            for p in sorted(d.glob("*.py")):
                if p.name.endswith("_selftest.py"):
                    continue
                name = p.stem
                if name in found or name in self.exclude_names:
                    continue
                st = d / (name + "_selftest.py")
                if self.only_film_spiders and not st.exists() and name not in self.include_names:
                    continue
                raw = p.read_bytes() if p.exists() else b""
                found[name] = {
                    "name": name, "display_name": name, "path": str(p),
                    "rel_path": p.name,
                    "source_category": "现有",
                    "content_category": self.derive_content(name),
                    "site_name": name, "quarantine": False, "risk": None,
                    "selftest_path": str(st) if st.exists() else None,
                    "has_selftest": bool(st.exists()),
                    "size": len(raw), "brand_present": b"_BRAND_B64" in raw,
                }
        # 2) 分类目录 spiders/<来源>/<内容>/*.py（递归，排除自测）
        if self.spiders_dir.is_dir():
            catalog = self._load_catalog()
            for p in sorted(self.spiders_dir.rglob("*.py")):
                if p.name.endswith("_selftest.py"):
                    continue
                rel_inside = p.relative_to(self.spiders_dir)
                parts = rel_inside.parts  # (来源, 内容, ..., 文件)
                meta = self._catalog_meta(
                    catalog.get(rel_inside.as_posix()) or catalog.get(p.name))
                source = meta.get("source_category")
                content = meta.get("content_category")
                if not source or not content:
                    dirs = list(parts[:-1])
                    if not content:
                        content = next((x for x in dirs if x in self.KNOWN_CONTENTS), None)
                    if not source:
                        source = next((x for x in dirs if x in self.KNOWN_SOURCES), None)
                    if not source and dirs and dirs[0] not in self.KNOWN_CONTENTS:
                        source = dirs[0]
                    if not content and len(dirs) >= 2:
                        content = dirs[1]
                    source = source or "未知来源"
                    content = content or "其他"
                quarantine = bool(meta.get("quarantine")) or any(
                    x in ("quarantine", "隔离") for x in parts[:-1])
                if quarantine:
                    content = content if content in self.KNOWN_CONTENTS else "其他"
                stem = p.stem
                name = f"{source}·{content}·{stem}"
                if name in found:  # 同来源同内容同名：加序号消歧，保证主键唯一
                    n = 2
                    while f"{name}·{n}" in found:
                        n += 1
                    name = f"{name}·{n}"
                site_name = meta.get("site_name") or stem
                st = p.with_name(stem + "_selftest.py")
                raw = p.read_bytes() if p.exists() else b""
                found[name] = {
                    "name": name,
                    "display_name": f"{source}·{content}·{site_name}",
                    "path": str(p),
                    "rel_path": f"{self.spiders_dir.name}/{rel_inside.as_posix()}",
                    "source_category": source, "content_category": content,
                    "site_name": site_name, "quarantine": quarantine,
                    "risk": meta.get("risk"),
                    "selftest_path": str(st) if st.exists() else None,
                    "has_selftest": bool(st.exists()),
                    "size": len(raw), "brand_present": b"_BRAND_B64" in raw,
                }
        with self._db_lock, self._conn() as c:
            for f in found.values():
                c.execute("""INSERT INTO files(name,path,selftest_path,has_selftest,size,brand_present,
                    display_name,rel_path,source_category,content_category,site_name,quarantine,risk)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE SET path=excluded.path,
                    selftest_path=excluded.selftest_path, has_selftest=excluded.has_selftest,
                    size=excluded.size, brand_present=excluded.brand_present,
                    display_name=excluded.display_name, rel_path=excluded.rel_path,
                    source_category=excluded.source_category,
                    content_category=excluded.content_category, site_name=excluded.site_name,
                    quarantine=excluded.quarantine, risk=excluded.risk""",
                    (f["name"], f["path"], f["selftest_path"], int(f["has_selftest"]),
                     f["size"], int(f["brand_present"]), f["display_name"], f["rel_path"],
                     f["source_category"], f["content_category"], f["site_name"],
                     int(f["quarantine"]), f["risk"]))
        self._discover_cache = {k: dict(v) for k, v in found.items()}
        self._discover_sig = sig
        return found

    @staticmethod
    def derive_state(category, queue_status=None, consecutive_failures=0, prev_category=None):
        if category == "quarantine":
            return "quarantine"
        if category == "known_down":
            return "known_down"
        if category == "no_selftest":
            return "no_selftest"
        if category in OBSERVE_CATS:
            return "observe"
        if category in QUEUE_CATS:
            if consecutive_failures >= 2 or queue_status == "pending_agent":
                return "confirmed_fault"
            return "suspected"
        if category == "pass":
            if prev_category in QUEUE_CATS:
                return "recovery_observe"
            return "normal"
        return "unknown"

    @staticmethod
    def compute_health(category, runs):
        """runs 为最近在前的运行记录（最多 20 条）。公式见 README 健康评分。"""
        if not runs:
            return {"health_score": NO_HISTORY_SCORE.get(category, 50),
                    "success_rate": None, "avg_duration": None, "p95_duration": None,
                    "consecutive_failures": 1 if category in QUEUE_CATS else 0,
                    "health_note": "无历史记录，按最新状态给分"}
        ok = sum(1 for r in runs if r["category"] in ("pass", "no_selftest"))
        success_rate = round(ok / len(runs), 3)
        durations = sorted(r["duration"] for r in runs if r.get("duration") is not None)
        avg_duration = round(sum(durations) / len(durations), 2) if durations else None
        p95_duration = None
        if durations:
            idx = max(0, math.ceil(0.95 * len(durations)) - 1)
            p95_duration = round(durations[idx], 2)
        if avg_duration is None:
            duration_points = 10
        elif avg_duration <= 1:
            duration_points = 20
        elif avg_duration <= 3:
            duration_points = 17
        elif avg_duration <= 8:
            duration_points = 14
        elif avg_duration <= 15:
            duration_points = 10
        elif avg_duration <= 30:
            duration_points = 6
        else:
            duration_points = 3
        consecutive = 0
        for r in runs:
            if r["category"] in QUEUE_CATS:
                consecutive += 1
            else:
                break
        score = round(success_rate * 50 + STATUS_POINTS.get(category, 10) + duration_points)
        return {"health_score": max(0, min(100, int(score))),
                "success_rate": success_rate, "avg_duration": avg_duration,
                "p95_duration": p95_duration, "consecutive_failures": consecutive,
                "health_note": f"近 {len(runs)} 次运行：成功率 50 分 + 最新状态 30 分 + 耗时稳定性 20 分"}


    VERDICT_LABELS = {"normal": "正常", "abnormal": "异常确认", "observe": "待观察",
                      "pending_confirm": "待确认"}
    FAIL_CATS = ("real_fail", "network_blocked", "needs_live_review", "timeout")
    NET_CATS = ("network_blocked", "timeout")

    @staticmethod
    def judge_attempts(cats, user_confirmed=False):
        """三段判定：输入每次尝试分类，输出 (verdict, basis, confidence, final_category)。
        user_confirmed=用户真机已确认可播：桃花蕊/爱撸高清这类吞异常返空的写法，
        VM 出口被 WAF/CF 拦时自测/冒烟只剩空数据 needs_live_review，测试器复核
        (含真机确认级联映射)通过后判正常；real_fail 不被压过，不全局放宽。"""
        seq = "/".join(LABELS.get(c, c) for c in cats)
        n = len(cats)
        if cats and cats[-1] == "syntax_error":
            return "abnormal", f"{n}次检测：{seq}→异常确认（语法错误为确定性失败，1次定案）", 95, "syntax_error"
        if cats and all(c == "known_down" for c in cats):
            return "observe", f"{n}次检测：{seq}→待观察（已知挂跳过复测）", 90, "known_down"
        if cats and all(c == "no_selftest" for c in cats):
            return "observe", f"{n}次检测：{seq}→待观察（仅语法通过、未全链实测，不判正常）", 50, "no_selftest"
        passes = sum(1 for c in cats if c == "pass")
        if passes == n and n:
            return "normal", f"{n}次检测：{seq}→正常", 90 if n == 1 else 98, cats[-1]
        fails = [c for c in cats if c != "pass"]
        if passes and all(c in Monitor.NET_CATS for c in fails):
            return "normal", f"{n}次检测：{seq}→正常（有通过且失败均为网络类，恢复观察）", 75, "pass"
        if user_confirmed and passes and all(
                c in Monitor.NET_CATS + ("needs_live_review",) for c in fails):
            return "normal", f"{n}次检测：{seq}→正常（用户真机确认正常；失败均为空数据/网络类环境拦，测试器复核通过）", 80, "pass"
        if passes:
            real = sum(1 for c in cats if c in ("real_fail", "syntax_error"))
            if real >= 2:
                return "abnormal", f"{n}次检测：{seq}→异常确认（真失败占多，抽样通过不掩盖）", 80, "real_fail"
            return "observe", f"{n}次检测：{seq}→待观察（结果混合）", 55, "needs_live_review"
        if all(c == "real_fail" for c in cats):
            return "abnormal", f"{n}次检测：{seq}→异常确认", 95, "real_fail"
        if all(c == "timeout" for c in cats):
            return "abnormal", f"{n}次检测：{seq}→异常确认（连续超时）", 85, "timeout"
        if all(c in Monitor.NET_CATS for c in cats):
            return "observe", f"{n}次检测：{seq}→待观察（网络类占多，疑环境出网）", 80, "network_blocked"
        if all(c == "needs_live_review" for c in cats):
            return "observe", f"{n}次检测：{seq}→待观察（持续为空待定性）", 70, "needs_live_review"
        real = sum(1 for c in cats if c in ("real_fail", "syntax_error"))
        if real >= 2:
            return "abnormal", f"{n}次检测：{seq}→异常确认（真失败占多）", 80, "real_fail"
        return "observe", f"{n}次检测：{seq}→待观察（结果混合）", 60, fails[-1] if fails else cats[-1]

    def _set_verdict(self, name, verdict, basis, confidence, attempts):
        with self._db_lock, self._conn() as c:
            c.execute("UPDATE files SET verdict=?, verdict_basis=?, confidence=?, attempts_detail=? WHERE name=?",
                      (verdict, basis, confidence, json.dumps(attempts, ensure_ascii=False), name))

    def list_files(self, source=None, content=None, category=None):
        found = self.discover()
        with self._db_lock, self._conn() as c:
            rows = {r["name"]: dict(r) for r in c.execute("SELECT * FROM files")}
            qrows = {r["name"]: dict(r) for r in c.execute("SELECT name,status FROM queue")}
            recent = {}
            for r in c.execute("SELECT name,category,duration,started_at,mode FROM runs ORDER BY id DESC"):
                lst = recent.setdefault(r["name"], [])
                if len(lst) < 20:
                    lst.append(dict(r))
        out = []
        for name, f in found.items():
            r = rows.get(name, {})
            cat = "quarantine" if f.get("quarantine") else (r.get("last_category") or "unknown")
            if source and f.get("source_category") != source:
                continue
            if content and f.get("content_category") != content:
                continue
            if category and cat != category:
                continue
            queue_status = (qrows.get(name) or {}).get("status")
            runs = recent.get(name, [])
            health = self.compute_health(cat, runs)
            prev_category = runs[1]["category"] if len(runs) > 1 else None
            state = self.derive_state(cat, queue_status,
                                      health["consecutive_failures"], prev_category)
            verdict = r.get("verdict")
            if not verdict:
                verdict = ("normal" if cat == "pass" else
                           "abnormal" if cat in ("real_fail", "syntax_error", "timeout") and queue_status == "pending_agent" else
                           "observe" if cat in ("network_blocked", "needs_live_review", "known_down") else
                           "pending_confirm" if cat in self.FAIL_CATS else "observe")
            if verdict == "pending_confirm":
                state = "suspected"
            elif verdict == "abnormal" and cat in ("real_fail", "syntax_error", "timeout"):
                state = "confirmed_fault"
            elif verdict == "observe" and cat in ("network_blocked", "needs_live_review"):
                state = "observe"
            diagnosis, suggestion = DIAGNOSIS.get(cat, DIAGNOSIS["unknown"])
            if state == "suspected":
                diagnosis, suggestion = "单次真失败，尚未连续确认，可能是抖动", "安排复测，连续失败再确认故障"
            elif state == "confirmed_fault":
                diagnosis, suggestion = "连续真失败或已入修复队列，确认故障", "自动修复后复检，通过才销项"
            elif state == "recovery_observe":
                diagnosis, suggestion = "故障后首次复检通过，处于恢复观察", "下一次巡查仍通过则回到正常"
            out.append({**f, "category": cat, "category_label": LABELS.get(cat, cat),
                        "last_checked_at": r.get("last_checked_at"),
                        "last_duration": r.get("last_duration"),
                        "detail": r.get("last_detail") or "",
                        "queue_status": queue_status,
                        "verdict": verdict,
                        "verdict_label": self.VERDICT_LABELS.get(verdict, verdict),
                        "verdict_basis": r.get("verdict_basis") or "旧数据未走三段判定，下次检测自动补",
                        "confidence": r.get("confidence"),
                        "attempts_detail": json.loads(r["attempts_detail"]) if r.get("attempts_detail") else [],
                        "tester_category": r.get("tester_category"),
                        "tester_basis": r.get("tester_basis"),
                        "tester_at": r.get("tester_at"),
                        "tester_stages": json.loads(r["tester_stages"]) if r.get("tester_stages") else [],
                        "state": state, "state_label": STATE_LABELS.get(state, state),
                        "diagnosis": diagnosis, "suggestion": suggestion, **health})
        out.sort(key=lambda x: (-RANK.get(x["category"], 1), x["health_score"], x["name"]))
        return out

    def trend(self, days=7):
        days = max(1, min(90, int(days or 7)))
        today = datetime.now(TZ).date() if TZ else datetime.now().date()
        dates = [today - timedelta(days=days - 1 - i) for i in range(days)]
        wanted = {d.isoformat() for d in dates}
        found = self.discover()
        last_by_day = {}
        repair_by_day = {}
        with self._db_lock, self._conn() as c:
            for r in c.execute("SELECT name,category,started_at FROM runs ORDER BY id ASC"):
                if r["name"] not in found:
                    continue
                day = (r["started_at"] or "")[:10]
                if day in wanted:
                    last_by_day[(day, r["name"])] = r["category"]
            for r in c.execute("SELECT created_at,result FROM repairs"):
                day = (r["created_at"] or "")[:10]
                if day in wanted and r["result"] in ("ok", "done", "pending_agent", "needs_live_review", "failed"):
                    tot, ok = repair_by_day.get(day, (0, 0))
                    repair_by_day[day] = (tot + 1, ok + (1 if r["result"] in ("ok", "done") else 0))
        out = []
        for d in dates:
            cats = [cat for (day, _), cat in last_by_day.items() if day == d.isoformat()]
            passed = sum(1 for cat in cats if cat in ("pass", "no_selftest"))
            abnormal = sum(1 for cat in cats if cat in ("real_fail", "syntax_error", "timeout",
                                                         "network_blocked", "needs_live_review"))
            rtot, rok = repair_by_day.get(d.isoformat(), (0, 0))
            out.append({"date": d.isoformat(), "total": len(cats),
                        "pass": passed, "fail": len(cats) - passed,
                        "normal_rate": round(passed / len(cats), 3) if cats else None,
                        "abnormal": abnormal,
                        "repair_total": rtot, "repair_ok": rok,
                        "repair_success_rate": round(rok / rtot, 3) if rtot else None})
        return out

    def summary(self):
        files = self.list_files()
        counts = {}
        for f in files:
            counts[f["category"]] = counts.get(f["category"], 0) + 1
        by_source, by_content = {}, {}
        for f in files:
            by_source[f["source_category"]] = by_source.get(f["source_category"], 0) + 1
            by_content[f["content_category"]] = by_content.get(f["content_category"], 0) + 1
        scored = [f for f in files if f["category"] != "quarantine"]
        avg_health = round(sum(f["health_score"] for f in scored) / len(scored), 1) if scored else 0
        queue = self.list_queue()
        q_pending = len([q for q in queue if q["status"] == "pending_agent"])
        q_observe = len([q for q in queue if q["status"] == "observe"])
        q_active = q_pending + q_observe
        confirmed = sum(1 for f in files if f["state"] == "confirmed_fault")
        th = {"health_min": 70, "queue_active_max": 50, "consecutive_failures_min": 3,
              "confirmed_fault_max": 0}
        th.update(self.config.get("alert_thresholds") or {})
        consec = [f for f in files if f["consecutive_failures"] >= int(th["consecutive_failures_min"])]
        alerts = []
        if avg_health < float(th["health_min"]):
            alerts.append({"level": "warn", "type": "health_low",
                           "message": f"平均健康分 {avg_health} 低于阈值 {th['health_min']}",
                           "value": avg_health, "threshold": th["health_min"]})
        if q_active > int(th["queue_active_max"]):
            alerts.append({"level": "warn", "type": "queue_backlog",
                           "message": f"队列待处理 {q_active}（待修 {q_pending}+观察 {q_observe}）超过阈值 {th['queue_active_max']}",
                           "value": q_active, "threshold": th["queue_active_max"]})
        if consec:
            alerts.append({"level": "bad", "type": "consecutive_failures",
                           "message": f"{len(consec)} 个文件连续失败 ≥{th['consecutive_failures_min']} 次：" +
                                      "、".join(f["name"] for f in consec[:8]),
                           "value": len(consec), "threshold": th["consecutive_failures_min"],
                           "names": [f["name"] for f in consec[:20]]})
        if confirmed > int(th["confirmed_fault_max"]):
            alerts.append({"level": "bad", "type": "confirmed_fault",
                           "message": f"确认故障 {confirmed} 个，超过阈值 {th['confirmed_fault_max']}",
                           "value": confirmed, "threshold": th["confirmed_fault_max"]})
        last_checked = max((f["last_checked_at"] for f in files if f.get("last_checked_at")), default=None)
        snap_path = self.data_dir / "snapshot.json"
        last_sync = None
        if snap_path.exists():
            try:
                last_sync = datetime.fromtimestamp(snap_path.stat().st_mtime, TZ).isoformat(timespec="seconds")
            except Exception:
                last_sync = None
        runtime = {
            "service": "running", "service_label": "服务运行中",
            "collecting": bool(self.progress.get("running")),
            "collecting_label": "检测/修复进行中" if self.progress.get("running") else "采集空闲",
            "auto_repair": "巡查自动修复（每日 09:40）+ 平台确定性自愈",
            "verdict_counts": {v: sum(1 for f in files if f["verdict"] == v)
                               for v in ("normal", "abnormal", "observe", "pending_confirm")},
            "pending_confirm": sum(1 for f in files if f["verdict"] == "pending_confirm"),
            "queue_pending": q_pending, "queue_observe": q_observe, "queue_active": q_active,
            "last_checked_at": last_checked, "last_sync_at": last_sync,
            "patrol_schedule": "每日 09:40 Asia/Shanghai",
            "progress": dict(self.progress),
        }
        return {
            "total": len(files),
            "quarantine": counts.get("quarantine", 0),
            "by_source": by_source,
            "by_content": by_content,
            "pass": counts.get("pass", 0),
            "abnormal": sum(counts.get(k, 0) for k in ("real_fail", "syntax_error", "timeout")),
            "known_down": counts.get("known_down", 0),
            "needs_live_review": counts.get("needs_live_review", 0),
            "network_blocked": counts.get("network_blocked", 0),
            "no_selftest": counts.get("no_selftest", 0),
            "unknown": counts.get("unknown", 0),
            "counts": counts,
            "avg_health": avg_health,
            "suspected": sum(1 for f in files if f["state"] == "suspected"),
            "confirmed_fault": sum(1 for f in files if f["state"] == "confirmed_fault"),
            "recovery_observe": sum(1 for f in files if f["state"] == "recovery_observe"),
            "verdict_counts": {v: sum(1 for f in files if f["verdict"] == v)
                               for v in ("normal", "abnormal", "observe", "pending_confirm")},
            "pending_confirm": sum(1 for f in files if f["verdict"] == "pending_confirm"),
            "queue_pending": q_pending, "queue_observe": q_observe, "queue_active": q_active,
            "runtime": runtime, "alerts": alerts, "alert_thresholds": th,
            "progress": dict(self.progress),
            "server_time": now_str(),
        }

    def _is_known_down(self, name):
        return name in self.known_down or name.rsplit("·", 1)[-1] in self.known_down

    # ---------- 分类 ----------
    def classify(self, name, ok, out, timed_out=False):
        if ok:
            return "pass"
        if self._is_known_down(name):
            return "known_down"
        if timed_out:
            return "timeout"
        if any(p in out for p in NETWORK_PATTERNS) or re.search(r"stream .* 502 ", out):
            return "network_blocked"
        if any(p in out for p in EMPTY_PATTERNS):
            return "needs_live_review"
        return "real_fail"

    # ---------- 记录 / 队列 / 快照 ----------
    def _record(self, name, started, duration, category, detail, out, mode, queue=True):
        with self._db_lock, self._conn() as c:
            c.execute("INSERT INTO runs(name,started_at,duration,category,detail,output_tail,mode) VALUES(?,?,?,?,?,?,?)",
                      (name, started, duration, category, detail, tail_text(out), mode))
            c.execute("""UPDATE files SET last_category=?, last_checked_at=?, last_duration=?, last_detail=? WHERE name=?""",
                      (category, started, duration, detail, name))
        if queue:
            self._queue_update(name, category, tail_text(out, 12, 2000))

    def _queue_update(self, name, category, evidence):
        found = self.discover()
        f = found.get(name)
        if not f or f.get("quarantine"):
            return  # 隔离文件不入修复队列
        ts = now_str()
        with self._db_lock, self._conn() as c:
            row = c.execute("SELECT * FROM queue WHERE name=?", (name,)).fetchone()
            if category in QUEUE_CATS:
                status = "pending_agent"
            elif category in OBSERVE_CATS:
                status = "observe"
            elif category in ("pass", "no_selftest"):
                if row and row["status"] in ("pending_agent", "observe"):
                    c.execute("UPDATE queue SET status='resolved_auto', last_seen=?, note=? WHERE name=?",
                              (ts, "复检通过自动销项", name))
                self._export_queue(c, found)
                return
            else:  # known_down / unknown 不入队
                self._export_queue(c, found)
                return
            if row:
                # 已销项的若再坏，重新打开并刷新 first_seen
                first = ts if row["status"] in ("done", "resolved_auto") else row["first_seen"]
                c.execute("""UPDATE queue SET file_path=?, selftest_path=?, category=?, evidence=?,
                    first_seen=?, last_seen=?, status=? WHERE name=?""",
                    (f["path"], f["selftest_path"], category, evidence, first, ts, status, name))
            else:
                c.execute("INSERT INTO queue VALUES(?,?,?,?,?,?,?,?,?)",
                          (name, f["path"], f["selftest_path"], category, evidence, ts, ts, status, ""))
            self._export_queue(c, found)

    def _export_queue(self, conn=None, found=None):
        if conn is not None:
            rows = [dict(r) for r in conn.execute("SELECT * FROM queue ORDER BY status, name")]
        else:
            with self._db_lock, self._conn() as c:
                rows = [dict(r) for r in c.execute("SELECT * FROM queue ORDER BY status, name")]
        if found is None:
            found = self.discover()
        rows = [r for r in rows if r["name"] in found
                and not found[r["name"]].get("quarantine")]
        try:
            (self.data_dir / "repair_queue.json").write_text(
                json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass
        return rows

    def list_queue(self, q=None, status=None, category=None, sort=None):
        rows = self._export_queue()
        if q:
            kw = q.lower()
            rows = [r for r in rows if kw in (r["name"] + " " + (r.get("evidence") or "")).lower()]
        if status:
            rows = [r for r in rows if r["status"] == status]
        if category:
            rows = [r for r in rows if r["category"] == category]
        if sort == "first_seen":
            rows.sort(key=lambda r: r.get("first_seen") or "")
        elif sort == "last_seen":
            rows.sort(key=lambda r: r.get("last_seen") or "", reverse=True)
        elif sort == "name":
            rows.sort(key=lambda r: r["name"])
        return rows

    def queue_done(self, name, note=""):
        found = self.discover()
        ts = now_str()
        with self._db_lock, self._conn() as c:
            cur = c.execute("UPDATE queue SET status='done', last_seen=?, note=? WHERE name=?",
                            (ts, note, name))
            changed = cur.rowcount
            self._export_queue(c, found)
        return changed > 0

    def history(self, name, limit=50):
        with self._db_lock, self._conn() as c:
            runs = [dict(r) for r in c.execute(
                "SELECT * FROM runs WHERE name=? ORDER BY id DESC LIMIT ?", (name, int(limit)))]
            reps = [dict(r) for r in c.execute(
                "SELECT * FROM repairs WHERE name=? ORDER BY id DESC LIMIT ?", (name, int(limit)))]
        return {"name": name, "runs": runs, "repairs": reps}

    def export_snapshot(self):
        """导出 data/snapshot.json 供空间同步：files 带分类字段，只给 rel_path 不给绝对路径。"""
        files = []
        for f in self.list_files():
            item = {k: v for k, v in f.items() if k not in ("path", "selftest_path")}
            files.append(item)
        queue = [{k: v for k, v in q.items() if k not in ("file_path", "selftest_path")}
                 for q in self.list_queue()]
        snap = {"status": self.summary(), "files": files, "queue": queue,
                "trend": self.trend(7)}
        (self.data_dir / "snapshot.json").write_text(
            json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
        return snap

    def snapshot_known_good(self, name, path):
        d = self.backups_dir / name
        d.mkdir(parents=True, exist_ok=True)
        data = Path(path).read_bytes()
        (d / "known-good.py").write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        (d / "known-good.sha256").write_text(digest + "\n", encoding="utf-8")
        return str(d / "known-good.py"), digest

    def make_backup(self, name, path):
        d = self.backups_dir / name
        d.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        dest = d / (ts + ".py")
        shutil.copy2(path, dest)
        return str(dest)

    def rollback(self, name, backup_path):
        found = self.discover()
        target = Path(found[name]["path"])
        shutil.copy2(backup_path, target)
        return str(target)

    def _log_repair(self, name, action, result, backup_path="", detail=""):
        with self._db_lock, self._conn() as c:
            c.execute("INSERT INTO repairs(name,created_at,action,result,backup_path,detail) VALUES(?,?,?,?,?,?)",
                      (name, now_str(), action, result, backup_path, detail))

    # ---------- 检测 ----------
    def _check_smoke(self, name, f, path, started, t0, hints, mode, record_queue=True):
        smoke = Path(__file__).resolve().parent / "smoke.py"
        if not smoke.exists():
            smoke = self.base / "smoke.py"
        out, verdict, detail = "", "real_fail", ""
        try:
            p = subprocess.run([sys.executable, str(smoke), str(path),
                                "--timeout", str(self.smoke_timeout)],
                               cwd=str(path.parent), capture_output=True, text=True,
                               timeout=self.smoke_timeout + 10)
            out = (p.stdout or "") + (p.stderr or "")
            for line in reversed((p.stdout or "").splitlines()):
                line = line.strip()
                if line.startswith("{"):
                    data = json.loads(line)
                    verdict = data.get("verdict", "real_fail")
                    detail = data.get("detail", "")
                    break
            else:
                detail = "冒烟无 JSON 输出: " + tail_text(out, 3, 200)
        except subprocess.TimeoutExpired:
            verdict, detail = "network_blocked", f"冒烟超时 {self.smoke_timeout}s（网络类）"
            out = detail
        except Exception as e:
            verdict, detail = "real_fail", f"冒烟启动失败: {e}"[:300]
            out = detail
        if verdict not in ("pass", "needs_live_review", "network_blocked", "real_fail"):
            verdict = "real_fail"
        if self._is_known_down(name) and verdict != "pass":
            verdict = "known_down"
        dur = round(time.time() - t0, 2)
        tag = "无自测·冒烟" if f["source_category"] == "现有" else "冒烟"
        full_detail = f"{LABELS.get(verdict, verdict)}（{tag} {dur}s）{detail}"
        if hints:
            full_detail += "；" + "；".join(hints)
        if verdict == "pass":
            self.snapshot_known_good(name, path)
        self._record(name, started, dur, verdict, full_detail, out, mode, queue=record_queue)
        return {"name": name, "category": verdict, "duration": dur,
                "detail": full_detail, "output_tail": tail_text(out),
                "check_method": "smoke"}


    @staticmethod
    def map_tester_stages(stages, user_confirmed=False):
        """灵风测试器Ultimate映射: 正常只给全链实测通过; 环境拦vs真故障多路证据区分。
        user_confirmed=用户真机已确认可播(config user_confirmed_normal):
        仅 playcheck 被 CDN 按 VM 出口 403/451 拦、其余核心全 ok 时判正常
        (胭脂巷 2026-12-21: qrtuv CDN 对 VM/代理/多指纹全 403, 真机正常)。"""
        by = {x.get("stage"): x for x in stages or []}
        summary = "/".join(f"{x.get('stage')}:{x.get('status')}" for x in stages or [])
        def err(stage): return str((by.get(stage) or {}).get("error") or "")
        def st(stage): return (by.get(stage) or {}).get("status")
        net_words = ("timeout","超过","timed out","connection","403","444","blocked","urlerror",
                     "ssl","eof","incompleteread","remote","连接","超时","proxyerror","egress",
                     "max retries","cloudflare","challenge","重置","520","522","502","503")
        # 壳兼容静态审计 fail = 真机必坏, 真故障
        if st("shellcompat") == "fail":
            return "real_fail", f"双壳兼容审计失败(真机必无数据): {err('shellcompat')[:200]}（{summary}）"
        core_ok = all(st(x) in ("ok","warn") for x in ("detail","play"))
        for stage in ("load","init"):
            if st(stage) in ("fail","timeout"):
                if "壳内无此库" in err(stage):
                    return "real_fail", f"硬依赖壳外库({err(stage)[:120]}),真机ImportError（{summary}）"
                if "modulenotfounderror" in err(stage).lower() or "no module named" in err(stage).lower():
                    return "network_blocked", f"测试器环境缺依赖({err(stage)[:120]}),待补依赖复测（{summary}）"
                if stage=="init" and core_ok:
                    if st("playcheck") in ("ok","warn","skip"):
                        return "pass", f"init慢超时但详情/播放/播放验证全过,判正常（{summary}）"
                    return "needs_live_review", f"init慢超时但详情/播放过,仅播放验证未过待定性（{summary}）"
                if stage=="load" and (st(stage)=="timeout" or any(w in err(stage).lower() for w in net_words)):
                    return "network_blocked", f"模块加载网络类失败(顶层请求被出口拦),待观察（{summary}）"
                return "real_fail", f"测试器{stage}失败：{err(stage)[:160]}（{summary}）"
        core = ("category","detail","play","playcheck")
        failed = [x for x in core if st(x) in ("fail","timeout")]
        warns = [x.get("stage") for x in stages or [] if x.get("status")=="warn"]
        # home全空 + 级联 = 环境拦(木兮模式: 出口重置,真机正常)
        home_all_empty = ("空分类" in err("home")) or st("home")=="warn" and not (by.get("home") or {}).get("data")
        cascade = ("未返回可用分类","分类列表为空","未解析出播放地址","homeContent 返回空分类","详情阶段未通过")
        if not failed:
            # 严格: category/detail/play/playcheck 必须ok; warn不给正常
            core_warn = [x for x in core if st(x)=="warn"]
            if core_warn:
                return "needs_live_review", f"核心阶段{','.join(core_warn)}警告未全链通过,不判正常待定性（{summary}）"
            if st("category")=="warn" or "空列表" in err("category"):
                return "needs_live_review", f"分类空列表不判正常（{summary}）"
            note = f"，警告阶段{','.join(warns)}" if warns else ""
            return "pass", f"测试器全链实测通过{note}（{summary}）"
        cat_empty = "空列表" in err("category") or st("category")=="warn"
        search_empty = "空列表" in err("search") or st("search") in ("warn","fail")
        errs = " ".join(err(x).lower() for x in failed+["category","search","home"])
        has_net = any(w in errs for w in net_words)
        # 真机确认 + 环境拦级联(2026-12-22 好剧/木兮/五五/舞鹿/众播/玖玖/桃花蕊/爱撸高清/花火):
        # 花火(yyxbzj.com)对 VM 与代理出口全 403, 蜘蛛 _get 重试4次吞非200返空,
        # home 只剩静态分类、homeVideo/category/page2/search 全空列表 warn。
        # 这类写法在 VM 出口被 CF/地区/API 拦时不抛错而是超时、空列表、空响应
        # JSONDecodeError, 随后 detail/play 级联 fail。用户真机已确认可播且
        # load/init/shellcompat 无硬故障、失败全为级联/超时/网络/空数据时判正常;
        # detail 已通而 play 真失败、分类搜索空但无真机确认仍按真故障,不全局放宽。
        if user_confirmed and set(failed) != {"playcheck"}:
            def _env_fail(x):
                e = err(x).lower()
                return (st(x) == "timeout" or any(c in err(x) for c in cascade)
                        or any(w in e for w in net_words)
                        or "jsondecodeerror" in e or "空列表" in err(x))
            env_evidence = (has_net or home_all_empty or cat_empty or search_empty
                            or "jsondecodeerror" in errs)
            detail_ok_play_bad = st("detail") == "ok" and "play" in failed \
                and not any(c in err("play") for c in cascade)
            if env_evidence and all(_env_fail(x) for x in failed) and not detail_ok_play_bad:
                return "pass", f"用户真机确认正常;VM出口环境拦级联失败(超时/空数据/拦截),非蜘蛛故障判正常（{summary}）"
        if home_all_empty and any(any(c in err(x) for c in cascade) for x in failed):
            return "network_blocked", f"home全空级联失败(VM出口重置/拦截,真机可能正常),环境拦待观察（{summary}）"
        # 有分类但category/search空 + 级联 + 无网络证据 = 解析/改版真故障(油果旧版模式)
        if cat_empty and search_empty and not has_net:
            return "real_fail", f"有分类但分类/搜索数据空且无网络拦截证据(站点改版/解析失效,真机没数据),真故障（{summary}）"
        # 仅 playcheck 失败且 CDN 403/451、其余核心 ok: 出口 IP/地区白名单拦,
        # 不是蜘蛛故障; 用户真机确认过则判正常, 未确认保持待观察等真机证据
        # CDN 伪装 404 同理(八度 2026-12-21: fengbao CDN 对 VM/代理/多 UA 全 404 html,
        # 真机正常); 404 可能为真死链, 仅用户真机确认时才判正常, 未确认不放行
        if set(failed) == {"playcheck"} and all(st(x) == "ok" for x in ("category", "detail", "play")) \
                and ("HTTP 403" in err("playcheck") or "HTTP 451" in err("playcheck")
                     or (user_confirmed and "HTTP 404" in err("playcheck"))):
            if user_confirmed:
                return "pass", f"用户真机确认正常;仅playcheck被CDN按VM出口403拦(环境拦),核心链全通判正常（{summary}）"
            return "network_blocked", f"仅playcheck被CDN按VM出口403拦,核心链全通,待用户真机确认（{summary}）"
        if any(any(c in err(x) for c in cascade) for x in failed) and has_net:
            return "network_blocked", f"级联失败带网络拦截证据,环境拦待观察（{summary}）"
        if "timeout" in {st(x) for x in failed} or has_net:
            return "network_blocked", f"核心阶段{','.join(failed)}网络类失败,环境拦待观察（{summary}）"
        if set(failed) <= {"playcheck"}:
            return "needs_live_review", f"仅播放验证未过(CDN环境或真故障待定性)（{summary}）"
        return "real_fail", f"核心阶段{','.join(failed)}失败（{summary}）"

    def _check_tester(self, name, f, path, started, t0, hints, mode, record_queue=True, proxy_prefix=None):
        """用灵风 PY 测试器 test_runner 复核（9阶段：加载/初始化/首页/分类/分页真伪/详情/播放/播放验证/搜索相关性）。"""
        import hashlib as _hl
        runner = _tester_runner()
        uniq = name + ".py"
        result_file = runner.parent / ".test_results" / (_hl.md5(uniq.encode("utf-8")).hexdigest() + ".json")
        timeout = int(self.config.get("tester_timeout", 170))
        out = ""
        try:
            env = dict(os.environ)
            if proxy_prefix:
                env["SPIDER_PROXY_PREFIX"] = proxy_prefix
            p = subprocess.run([sys.executable, str(runner), uniq, str(path)],
                               cwd=str(runner.parent), capture_output=True, text=True,
                               timeout=timeout, env=env)
            out = (p.stdout or "") + (p.stderr or "")
            data = json.loads(result_file.read_text(encoding="utf-8"))
            stages = data.get("stages") or []
        except subprocess.TimeoutExpired:
            stages = []
            cat, basis = "network_blocked", f"测试器整体超时 {timeout}s（网络类）"
            out = basis
        except Exception as e:
            stages = []
            cat, basis = "needs_live_review", f"测试器启动/读结果失败: {e}"[:300]
            out = basis
        else:
            cat, basis = self.map_tester_stages(
                stages, user_confirmed=name in (self.config.get("user_confirmed_normal") or []))
            if data.get("health_score") is not None:
                basis += f"；健康分{data['health_score']}"
            if data.get("diagnosis"):
                basis += "；诊断:" + "；".join(data["diagnosis"][:3])
            if proxy_prefix:
                basis = f"代理辅助({proxy_prefix})复测：" + basis
        if self._is_known_down(name) and cat != "pass":
            cat = "known_down"
        dur = round(time.time() - t0, 2)
        stage_summary = [{"stage": x.get("stage"), "status": x.get("status"),
                          "ms": x.get("ms"), "error": (x.get("error") or "")[:200]}
                         for x in stages]
        with self._db_lock, self._conn() as c:
            c.execute("UPDATE files SET tester_category=?, tester_basis=?, tester_at=?, tester_stages=? WHERE name=?",
                      (cat, basis, now_str(), json.dumps(stage_summary, ensure_ascii=False), name))
        full_detail = f"{LABELS.get(cat, cat)}（测试器复核 {dur}s）{basis}"
        if hints:
            full_detail += "；" + "；".join(hints)
        if cat == "pass":
            self.snapshot_known_good(name, path)
        self._record(name, started, dur, cat, full_detail, out, mode, queue=record_queue)
        return {"name": name, "category": cat, "duration": dur, "detail": full_detail,
                "output_tail": tail_text(out), "check_method": "tester",
                "tester_stages": stage_summary}

    def _check_once(self, name, mode="full", record_queue=True):
        found = self.discover()
        if name not in found:
            raise KeyError("未找到文件: " + name)
        f = found[name]
        path = Path(f["path"])
        if f.get("quarantine"):
            return {"name": name, "category": "quarantine", "duration": 0,
                    "detail": "隔离文件，跳过检测（不执行、不入队）", "output_tail": ""}
        started = now_str()
        t0 = time.time()
        hints = []
        if not f["brand_present"]:
            hints.append("无 _BRAND_B64（仅提示）")
        if f["size"] == 0:
            hints.append("文件为空")
        # 1) 语法
        try:
            py_compile.compile(str(path), doraise=True)
        except Exception as e:
            dur = round(time.time() - t0, 2)
            detail = "语法错误: " + str(e)[:300]
            self._record(name, started, dur, "syntax_error", detail, str(e), mode, queue=record_queue)
            return {"name": name, "category": "syntax_error", "duration": dur,
                    "detail": detail, "output_tail": tail_text(str(e))}
        # 2) quick：只语法
        if mode == "quick":
            dur = round(time.time() - t0, 2)
            if not f["has_selftest"]:
                cat, detail = "no_selftest", "语法通过；无自测文件"
                self.snapshot_known_good(name, path)
            else:
                cat, detail = "pass", "quick 语法通过（未跑自测）"
            if hints:
                detail += "；" + "；".join(hints)
            self._record(name, started, dur, cat, detail, "", mode, queue=record_queue)
            return {"name": name, "category": cat, "duration": dur, "detail": detail, "output_tail": ""}
        # 3) 无自测：分类蜘蛛走通用冒烟；根目录无自测的蜘蛛类文件也走冒烟（保留标注），
        #    非蜘蛛文件维持 no_selftest 不误报
        if not f["has_selftest"]:
            raw = path.read_bytes()
            looks_spider = b"homeContent" in raw or b"class Spider" in raw
            if f["source_category"] != "现有" or looks_spider:
                return self._check_smoke(name, f, path, started, t0, hints, mode, record_queue=record_queue)
            dur = round(time.time() - t0, 2)
            detail = "语法通过；无自测文件，未做运行验证"
            if hints:
                detail += "；" + "；".join(hints)
            self.snapshot_known_good(name, path)
            self._record(name, started, dur, "no_selftest", detail, "", mode, queue=record_queue)
            return {"name": name, "category": "no_selftest", "duration": dur,
                    "detail": detail, "output_tail": ""}
        # 4) 串行跑自测（子进程，cwd=文件所在目录）
        out, ok, timed_out = "", False, False
        try:
            p = subprocess.run([sys.executable, f["selftest_path"], str(path)],
                               cwd=str(path.parent), capture_output=True, text=True,
                               timeout=self.timeout)
            out = (p.stdout or "") + (p.stderr or "")
            ok = p.returncode == 0
        except subprocess.TimeoutExpired as e:
            timed_out = True
            out = ((e.stdout or b"").decode("utf-8", "ignore") if isinstance(e.stdout, bytes) else (e.stdout or "")) \
                + ((e.stderr or b"").decode("utf-8", "ignore") if isinstance(e.stderr, bytes) else (e.stderr or ""))
            out += f"\n超时 {self.timeout}s"
        dur = round(time.time() - t0, 2)
        cat = self.classify(name, ok, out, timed_out)
        detail = LABELS.get(cat, cat) + f"（自测耗时 {dur}s）"
        if hints:
            detail += "；" + "；".join(hints)
        if cat == "pass":
            # 只有完整自测通过才更新 known-good，避免语法过但播不了的文件覆盖好快照
            self.snapshot_known_good(name, path)
        self._record(name, started, dur, cat, detail, out, mode, queue=record_queue)
        return {"name": name, "category": cat, "duration": dur, "detail": detail,
                "output_tail": tail_text(out), "check_method": "selftest"}


    def check_one(self, name, mode="full"):
        """可信度三段判定：首次失败进待确认，自动复测至多3次综合判定。"""
        if mode == "quick":
            # quick 只查语法：不得覆盖全链判定/分类/队列（2026-12-21 17:33 每小时
            # quick 把 19 个待观察刷成全正常，根因在此）。语法错为确定性失败才定案；
            # 无历史判定的新文件只给待观察·未实测，不给正常。
            with self._db_lock, self._conn() as c:
                row = c.execute("SELECT last_category,last_checked_at,last_duration,last_detail,"
                                "verdict,verdict_basis,confidence FROM files WHERE name=?",
                                (name,)).fetchone()
            prior = dict(row) if row else {}
            result = self._check_once(name, mode="quick", record_queue=False)
            cat = result["category"]
            attempt = [{"attempt": 1, "at": now_str(), "category": cat, "method": "quick",
                        "category_label": LABELS.get(cat, cat),
                        "duration": result.get("duration"),
                        "evidence": (result.get("detail") or "")[:300]}]
            if cat == "syntax_error":
                verdict, basis, confidence, final_cat = self.judge_attempts([cat])
                self._set_verdict(name, verdict, basis, confidence, attempt)
                self._queue_update(name, final_cat, basis)
                return {**result, "category": final_cat, "verdict": verdict,
                        "verdict_label": self.VERDICT_LABELS.get(verdict, verdict),
                        "verdict_basis": basis, "confidence": confidence,
                        "attempts": 1, "attempts_detail": attempt}
            if prior.get("verdict") and prior.get("last_category") not in (None, "", "unknown"):
                with self._db_lock, self._conn() as c:
                    c.execute("UPDATE files SET last_category=?,last_checked_at=?,"
                              "last_duration=?,last_detail=? WHERE name=?",
                              (prior["last_category"], prior["last_checked_at"],
                               prior["last_duration"], prior["last_detail"], name))
                basis = (prior.get("verdict_basis") or "") + "；quick语法通过，未覆盖全链判定"
                return {**result, "category": prior["last_category"],
                        "verdict": prior["verdict"],
                        "verdict_label": self.VERDICT_LABELS.get(prior["verdict"], prior["verdict"]),
                        "verdict_basis": basis, "confidence": prior.get("confidence"),
                        "attempts": 1, "attempts_detail": attempt}
            verdict, basis, confidence = "observe", "quick仅语法通过、未全链实测→待观察", 50
            self._set_verdict(name, verdict, basis, confidence, attempt)
            return {**result, "verdict": verdict,
                    "verdict_label": self.VERDICT_LABELS[verdict],
                    "verdict_basis": basis, "confidence": confidence,
                    "attempts": 1, "attempts_detail": attempt}
        max_attempts = max(1, int(self.config.get("verdict_attempts", 3)))
        interval = float(self.config.get("verdict_interval_sec", 5))
        attempts, result = [], None
        for i in range(1, max_attempts + 1):
            if (i == 2 and mode != "quick" and self.config.get("tester_enabled", True)
                    and _tester_runner().exists()):
                found = self.discover()
                f = found[name]
                result = self._check_tester(name, f, Path(f["path"]), now_str(),
                                            time.time(), [], mode, record_queue=False)
            else:
                result = self._check_once(name, mode=mode, record_queue=False)
            cat = result["category"]
            attempts.append({"attempt": i, "at": now_str(), "category": cat,
                             "method": result.get("check_method") or ("selftest" if i == 1 else "smoke"),
                             "category_label": LABELS.get(cat, cat),
                             "duration": result.get("duration"),
                             "evidence": (result.get("detail") or "")[:300]})
            # 确定性/已知挂/隔离/quick 一次定案；正常仅在首测或此前全正常时定案，
            # 此前有失败时继续第三次综合判定（如自测真失败+测试器抽样通过）
            if mode == "quick" or cat in ("no_selftest", "syntax_error",
                                          "known_down", "quarantine"):
                break
            if cat == "pass" and all(a["category"] in ("pass", "no_selftest") for a in attempts):
                break
            if i < max_attempts:
                seq = "/".join(LABELS.get(a["category"], a["category"]) for a in attempts)
                self._set_verdict(name, "pending_confirm",
                                  f"待确认：已检测{i}次（{seq}），复测中不判定失效",
                                  40, attempts)
                if interval > 0:
                    time.sleep(interval)
        cats = [a["category"] for a in attempts]
        verdict, basis, confidence, final_cat = self.judge_attempts(
            cats, user_confirmed=name in (self.config.get("user_confirmed_normal") or []))
        proxy_prefix = self.config.get("proxy_prefix") if self.config.get("proxy_assist", True) else None
        if verdict == "observe" and proxy_prefix and mode != "quick":
            found = self.discover(); f = found[name]
            pres = self._check_tester(name, f, Path(f["path"]), now_str(), time.time(), [], mode,
                                      record_queue=False, proxy_prefix=proxy_prefix)
            attempts.append({"attempt": len(attempts) + 1, "at": now_str(), "category": pres["category"],
                             "method": "tester_proxy", "category_label": LABELS.get(pres["category"], pres["category"]),
                             "duration": pres.get("duration"), "evidence": (pres.get("detail") or "")[:300]})
            if pres["category"] == "pass":
                verdict, final_cat, confidence = "normal", "pass", 85
                basis = f"直连出口拦,代理辅助({proxy_prefix})测通全链,判正常"
            else:
                basis = basis + f"；代理辅助({proxy_prefix})亦未测通,保持待观察"
            result = pres
        self._set_verdict(name, verdict, basis, confidence, attempts)
        with self._db_lock, self._conn() as c:
            c.execute("UPDATE files SET last_category=? WHERE name=?", (final_cat, name))
        # 队列只收异常确认；待观察进观察；正常自动销项
        evidence = basis + "\n" + (result.get("output_tail") or result.get("detail") or "")
        if verdict == "abnormal":
            self._queue_update(name, final_cat, evidence)
        elif verdict == "observe":
            self._queue_update(name, final_cat if final_cat in OBSERVE_CATS else "needs_live_review", evidence)
        elif verdict == "normal":
            self._queue_update(name, "pass", evidence)
        return {**result, "category": final_cat, "verdict": verdict,
                "verdict_label": self.VERDICT_LABELS.get(verdict, verdict),
                "verdict_basis": basis, "confidence": confidence,
                "attempts": len(attempts), "attempts_detail": attempts}

    def check_many(self, names=None, mode="full", only_abnormal=False, repair_after=False,
                   source=None, content=None, limit=None, sample=None, seed=None):
        if not self._run_lock.acquire(blocking=False):
            raise RuntimeError("已有检测/修复在进行中，不能并发启动")
        try:
            if names is None:
                files = self.list_files(source=source, content=content)
                files = [f for f in files if not f.get("quarantine")]
                if only_abnormal:
                    names = [f["name"] for f in files
                             if f["category"] in ("real_fail", "syntax_error", "timeout",
                                                  "network_blocked", "needs_live_review", "unknown")]
                else:
                    names = [f["name"] for f in files]
            names = list(names)
            if limit or sample:
                names = sorted(names)  # 分批/抽样按名稳定排序，避免异常置顶反复测同一批
            if sample:
                names = random.Random(seed).sample(names, min(int(sample), len(names)))
            if limit:
                names = names[:int(limit)]
            self.progress = {"running": True, "mode": mode, "current": None, "done": 0,
                             "total": len(names), "started_at": now_str(), "last_result": None}
            results = []
            for n in names:  # 严格串行，防并行误报
                self.progress["current"] = n
                try:
                    r = self.check_one(n, mode=mode)
                except Exception as e:
                    r = {"name": n, "category": "real_fail", "duration": 0,
                         "detail": "检测异常: " + str(e)[:200], "output_tail": str(e)}
                if repair_after and r["category"] in QUEUE_CATS | OBSERVE_CATS:
                    try:
                        rep = self._repair_inner(n, initial=r)
                        r = {**r, "repair": rep}
                        # 修复后状态以复检为准，刷新结果分类
                        cur = [f for f in self.list_files() if f["name"] == n]
                        if cur:
                            r["category"] = cur[0]["category"]
                    except Exception as e:
                        r = {**r, "repair_error": str(e)[:200]}
                results.append(r)
                self.progress["done"] += 1
            self.progress["last_result"] = {
                "finished_at": now_str(),
                "pass": sum(1 for r in results if r["category"] == "pass"),
                "total": len(results)}
            return results
        finally:
            self.progress["running"] = False
            self.progress["current"] = None
            self._run_lock.release()

    # ---------- 自动修复 ----------
    def repair(self, name):
        if not self._run_lock.acquire(blocking=False):
            raise RuntimeError("已有检测/修复在进行中，不能并发启动")
        try:
            self.progress = {"running": True, "mode": "repair", "current": name, "done": 0,
                             "total": 1, "started_at": now_str(), "last_result": None}
            r = self._repair_inner(name)
            self.progress["done"] = 1
            self.progress["last_result"] = {"finished_at": now_str(), "repair": r}
            return r
        finally:
            self.progress["running"] = False
            self.progress["current"] = None
            self._run_lock.release()

    def _encoding_issues(self, data):
        issues = []
        if data.startswith(b"\xef\xbb\xbf"):
            issues.append("BOM")
        if b"\r\n" in data:
            issues.append("CRLF")
        if data and not data.endswith(b"\n"):
            issues.append("缺末尾换行")
        return issues

    def _repair_inner(self, name, initial=None):
        found = self.discover()
        if name not in found:
            raise KeyError("未找到文件: " + name)
        if found[name].get("quarantine"):
            return self._repair_done(name, [], "quarantine", "隔离文件不检测、不修复、不入队")
        # 分类新蜘蛛 / 冒烟失败：平台只重试+清缓存，不硬改代码（修复由代理按 movie_spider 标准做）
        smoke_only = not found[name]["has_selftest"]
        path = Path(found[name]["path"])
        actions = []
        backup = self.make_backup(name, path)
        actions.append({"action": "backup", "result": "ok", "backup_path": backup})
        self._log_repair(name, "backup", "ok", backup, "修复前备份")

        cur = initial or self.check_one(name, mode="full")
        cat = cur["category"]

        # 1) 编码格式确定性修复（BOM/CRLF/末尾换行），不改代码逻辑；冒烟/分类蜘蛛跳过
        data = path.read_bytes() if not smoke_only else b""
        issues = self._encoding_issues(data)
        if issues:
            fixed = data
            if fixed.startswith(b"\xef\xbb\xbf"):
                fixed = fixed[3:]
            fixed = fixed.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
            if fixed and not fixed.endswith(b"\n"):
                fixed += b"\n"
            path.write_bytes(fixed)
            self._log_repair(name, "fix_encoding", "applied", backup, ",".join(issues))
            actions.append({"action": "fix_encoding", "result": "applied", "detail": ",".join(issues)})
            new = self.check_one(name, mode="full")
            if RANK.get(new["category"], 9) > RANK.get(cat, 9):
                self.rollback(name, backup)
                self._log_repair(name, "rollback", "done", backup, "编码修复后变差，已回滚")
                actions.append({"action": "rollback", "result": "done"})
                cur = self.check_one(name, mode="full")
            else:
                cur = new
            cat = cur["category"]
            if cat in ("pass", "no_selftest"):
                return self._repair_done(name, actions, cat, "编码修复后复检通过")

        # 2) 清 __pycache__ 后复检（仅在异常时，避免无谓重跑）
        if cat not in ("pass", "no_selftest", "known_down"):
            removed = 0
            cache = path.parent / "__pycache__"
            if cache.is_dir():
                for pyc in list(cache.glob(name + ".*.pyc")) + list(cache.glob(name + "_selftest.*.pyc")):
                    try:
                        pyc.unlink(); removed += 1
                    except OSError:
                        pass
            self._log_repair(name, "clear_pycache", "done", backup, f"删除 {removed} 个 pyc")
            actions.append({"action": "clear_pycache", "result": "done", "detail": str(removed)})

        # 3) 语法错误 + 可编译 known-good -> 恢复
        if cat == "syntax_error" and not smoke_only:
            kg = self.backups_dir / name / "known-good.py"
            restored = False
            if kg.exists():
                try:
                    py_compile.compile(str(kg), doraise=True)
                    shutil.copy2(kg, path)
                    restored = True
                except Exception:
                    restored = False
            if restored:
                self._log_repair(name, "restore_known_good", "applied", backup, str(kg))
                actions.append({"action": "restore_known_good", "result": "applied"})
                new = self.check_one(name, mode="full")
                if RANK.get(new["category"], 9) > RANK.get(cat, 9):
                    self.rollback(name, backup)
                    self._log_repair(name, "rollback", "done", backup, "恢复后变差，已回滚")
                    actions.append({"action": "rollback", "result": "done"})
                    cur = self.check_one(name, mode="full")
                else:
                    cur = new
                cat = cur["category"]
                if cat in ("pass", "no_selftest"):
                    return self._repair_done(name, actions, cat, "已从 known-good 恢复并复检通过")
            else:
                self._log_repair(name, "restore_known_good", "unavailable", backup, "无可编译 known-good 快照")
                actions.append({"action": "restore_known_good", "result": "unavailable"})

        # 4) 网络/超时：不改文件自动重试一次（含清缓存后复检）
        if cat in ("network_blocked", "timeout", "needs_live_review") or (smoke_only and cat == "real_fail"):
            new = self.check_one(name, mode="full")
            self._log_repair(name, "retry_once", new["category"], backup, "网络/超时类自动重试一次")
            actions.append({"action": "retry_once", "result": new["category"]})
            cur, cat = new, new["category"]
            if cat in ("pass", "no_selftest"):
                return self._repair_done(name, actions, cat, "重试后复检通过")
            if cat in OBSERVE_CATS:
                return self._repair_done(name, actions, cat, "仍为环境/待定性类，只观察不入修复队列")

        # 5) 修不了：入队等 Muse 巡查（known_down 不入队）
        if cat in QUEUE_CATS:
            self._queue_update(name, cat, cur.get("output_tail", ""))
            self._log_repair(name, "enqueue", "pending_agent", backup, cat)
            actions.append({"action": "enqueue", "result": "pending_agent"})
            return self._repair_done(name, actions, cat,
                                     "平台确定性修复无效，已入修复队列待 Muse 处理")
        return self._repair_done(name, actions, cat, "无需修复或已知挂，不入队")

    def _repair_done(self, name, actions, category, message):
        return {"name": name, "category": category, "category_label": LABELS.get(category, category),
                "actions": actions, "message": message}

def main(argv=None):
    ap = argparse.ArgumentParser(description="py 监控平台 CLI（与 Web 共用核心与 DB）")
    ap.add_argument("--config", default=None, help="config.json 路径（默认平台目录下）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    pc = sub.add_parser("check")
    pc.add_argument("--only", default=None)
    pc.add_argument("--all", action="store_true")
    pc.add_argument("--quick", action="store_true", help="只做语法扫描")
    pc.add_argument("--only-abnormal", action="store_true")
    pc.add_argument("--repair", action="store_true", help="检测后对异常自动修复尝试")
    pc.add_argument("--only-category", default=None,
                    help="按分类检测：来源/内容（如 纯净/影视），也可只给来源或 /内容")
    pc.add_argument("--source", default=None, help="只测该来源（如 现有/纯净/全量）")
    pc.add_argument("--content", default=None, help="只测该内容（如 影视/短剧/直播/成人/其他）")
    pc.add_argument("--limit", type=int, default=None, help="最多测 N 个（分批冒烟）")
    pc.add_argument("--sample", type=int, default=None, help="随机抽样 N 个")
    pc.add_argument("--seed", type=int, default=None, help="抽样随机种子（可复现）")
    pr = sub.add_parser("repair"); pr.add_argument("--only", required=True)
    pq = sub.add_parser("queue"); pq.add_argument("--json", action="store_true")
    pd = sub.add_parser("queue-done"); pd.add_argument("--name", required=True)
    pd.add_argument("--note", default="")
    sub.add_parser("snapshot")
    args = ap.parse_args(argv)
    m = Monitor(config_path=args.config)
    if args.cmd == "status":
        s = m.summary()
        print(f"总数 {s['total']} 正常 {s['pass']} 异常 {s['abnormal']} 已知挂 {s['known_down']} "
              f"待定性 {s['needs_live_review']} 环境拦 {s['network_blocked']} 无自测 {s['no_selftest']} "
              f"未检测 {s['unknown']} 队列待修 {s['queue_pending']} 平均健康分 {s['avg_health']} "
              f"疑似异常 {s['suspected']} 确认故障 {s['confirmed_fault']} 隔离 {s['quarantine']}")
        print(f"来源 {s['by_source']}  内容 {s['by_content']}")
        for f in m.list_files():
            print(f"{f['category_label']:<8} {f['display_name']}  健康分 {f['health_score']} [{f['state_label']}] "
                  f"{f['last_checked_at'] or '-'}  {f['diagnosis']}")
        return 0
    if args.cmd == "check":
        mode = "quick" if args.quick else "full"
        names = [args.only] if args.only else None
        source, content = args.source, args.content
        if args.only_category:
            oc = args.only_category.replace(":", "/")
            if "/" in oc:
                a, b = oc.split("/", 1)
                source = source or (a or None)
                content = content or (b or None)
            elif oc in Monitor.KNOWN_CONTENTS:
                content = content or oc
            else:
                source = source or oc
        results = m.check_many(names=names, mode=mode,
                               only_abnormal=args.only_abnormal, repair_after=args.repair,
                               source=source, content=content,
                               limit=args.limit, sample=args.sample, seed=args.seed)
        for r in results:
            print(f"{LABELS.get(r['category'], r['category']):<8} {r['name']}  {r['duration']}s  {r['detail']}")
        ok = sum(1 for r in results if r["category"] in ("pass", "no_selftest"))
        print(f"\n{ok}/{len(results)} 正常（含无自测语法通过）")
        return 0 if ok == len(results) else 1
    if args.cmd == "repair":
        r = m.repair(args.only)
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r["category"] in ("pass", "no_selftest") else 1
    if args.cmd == "queue":
        rows = m.list_queue()
        if args.json:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
        else:
            if not rows:
                print("队列为空")
            for q in rows:
                print(f"[{q['status']}] {q['name']} {q['category']} 首次 {q['first_seen']} 最近 {q['last_seen']}")
        return 0
    if args.cmd == "snapshot":
        snap = m.export_snapshot()
        print(f"snapshot 已导出 data/snapshot.json：{snap['status']['total']} 个文件，"
              f"来源 {snap['status']['by_source']} 内容 {snap['status']['by_content']}")
        return 0
    if args.cmd == "queue-done":
        print("已销项" if m.queue_done(args.name, args.note) else "队列中无此项")
        return 0
    return 2

if __name__ == "__main__":
    sys.exit(main())
