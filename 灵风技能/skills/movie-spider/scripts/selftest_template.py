from __future__ import annotations
import base64
import hashlib
import importlib.util
import json
import os
import py_compile
import sys

BRAND_B64 = "VEct54G16aOO"
BRAND = base64.b64decode(BRAND_B64).decode("utf-8")

CONFIG = {
    "spider": "",
    "site": "",
    "cache_dir": ".",
    "stub": True,
    "tid": "",
    "keyword": "",
    "pg": 1,
    "flag": "",
    "play_id": "",
}

RESULTS = []


class _Resp:
    def __init__(self, text, status=200):
        self.text = text
        self.status_code = status
        self.encoding = "utf-8"
        self.content = text.encode("utf-8")
        self.headers = {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http %s" % self.status_code)

    def json(self):
        return json.loads(self.text)


_FIXTURE_CANDIDATES = (
    os.environ.get("SPIDER_FIXTURES_DIR"),
    os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures")),
)
FIXTURES_DIR = next((p for p in _FIXTURE_CANDIDATES if p and os.path.isdir(p)), "")


def _cache_paths(url):
    name = CONFIG["site"] + "_cache_" + hashlib.md5(str(url).encode("utf-8")).hexdigest() + ".txt"
    paths = [os.path.join(CONFIG["cache_dir"], name)]
    if FIXTURES_DIR:
        paths.append(os.path.join(FIXTURES_DIR, name))
    return paths


def _stub_get(url, headers=None, timeout=30, **kw):
    for path in _cache_paths(url):
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                return _Resp(fh.read())
    raise RuntimeError("missing cache: %s" % os.path.join(CONFIG["cache_dir"], CONFIG["site"] + "_cache_" + hashlib.md5(str(url).encode("utf-8")).hexdigest() + ".txt"))


def _stub_session_get(self, url, headers=None, timeout=30, **kw):
    return _stub_get(url, headers=headers, timeout=timeout, **kw)


def _load(path):
    spec = importlib.util.spec_from_file_location("target_spider", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["target_spider"] = mod
    spec.loader.exec_module(mod)
    return mod.Spider()


def _case(name, fn, check):
    try:
        data = fn()
        ok, detail = check(data)
    except Exception as exc:
        ok, detail = False, "%s: %s" % (type(exc).__name__, exc)
    RESULTS.append((name, "PASS" if ok else "FAIL", detail))


def _check_home(data):
    classes = data.get("class") or []
    filters = data.get("filters") or {}
    missing = [c.get("type_id") for c in classes if c.get("type_id") not in filters]
    unique_ids = len({c.get("type_id") for c in classes}) == len(classes)
    independent = len({id(filters[c["type_id"]]) for c in classes if c.get("type_id") in filters}) == len(classes)
    tree_path = os.path.join(CONFIG["cache_dir"], CONFIG["site"] + "_categories.json") if CONFIG["site"] else ""
    tree = None
    if tree_path and os.path.isfile(tree_path):
        with open(tree_path, "r", encoding="utf-8") as fh:
            tree = json.load(fh)
    effective = {}
    if tree is not None:
        for c in tree:
            source_groups = []
            if c.get("subcategories"):
                source_groups.append(c["subcategories"])
            source_groups.extend(c.get("groups", []))
            effective[str(c["type_id"])] = [g for g in source_groups if g.get("value")]
    no_group_tids = {k for k, v in effective.items() if not v}
    shape_ok = True
    group_ids = []
    groups_count = 0
    options = 0
    empty_groups = 0
    for c in classes:
        tid = c.get("type_id")
        groups = filters.get(tid) or []
        if not isinstance(groups, list):
            shape_ok = False
            continue
        if tree is not None and not groups and str(tid) not in no_group_tids:
            shape_ok = False
            continue
        groups_count += len(groups)
        for g in groups:
            group_ids.append(id(g))
            values = g.get("value") or []
            if len(values) < 2:
                empty_groups += 1
                shape_ok = False
            if not values or values[0].get("n") != "全部" or values[0].get("v") != "":
                shape_ok = False
            if not g.get("key") or not g.get("name"):
                shape_ok = False
            options += max(0, len(values) - 1)
            for item in values[1:]:
                name = str(item.get("n") or "")
                if ":" in name or "：" in name:
                    shape_ok = False
    group_independent = len(set(group_ids)) == len(group_ids)
    ok = bool(classes) and not missing and unique_ids and independent and shape_ok and group_independent
    detail = "class=%s filters=%s groups=%s options=%s empty_groups=%s" % (len(classes), len(filters), groups_count, options, empty_groups)
    if tree is not None:
        want_class = [[c["type_id"], c["type_name"]] for c in tree]
        got_class = [[c.get("type_id"), c.get("type_name")] for c in classes]
        groups_ok = True
        for c in tree:
            got_groups = filters.get(c["type_id"]) or []
            source_groups = []
            if c.get("subcategories"):
                source_groups.append(c["subcategories"])
            source_groups.extend(c.get("groups", []))
            want_groups = [g for g in source_groups if g.get("value")]
            if c.get("subcategories") and c["subcategories"].get("value"):
                if not got_groups or got_groups[0].get("key") != c["subcategories"].get("key"):
                    groups_ok = False
            if len(got_groups) != len(want_groups):
                groups_ok = False
                continue
            for want, got in zip(want_groups, got_groups):
                if got.get("key") != want["key"] or got.get("name") != want["name"]:
                    groups_ok = False
                values = got.get("value") or []
                if not values or values[0].get("n") != "全部" or values[0].get("v") != "":
                    groups_ok = False
                    continue
                want_items = [[n, v] for n, v in want.get("value", [])]
                got_items = [[x.get("n"), x.get("v")] for x in values[1:]]
                if got_items != want_items:
                    groups_ok = False
        tree_ok = got_class == want_class and groups_ok and len(filters) == len(tree)
        ok = ok and tree_ok
        detail += " tree_match=%s" % tree_ok
    elif tree_path:
        ok = False
        detail += " tree_missing=%s" % tree_path
    return ok, detail


def _check_list(data, label):
    rows = data.get("list") or []
    ok = bool(rows) and int(data.get("page") or 0) >= 1 and int(data.get("pagecount") or 0) >= 1
    return ok, "%s rows=%s page=%s pagecount=%s" % (label, len(rows), data.get("page"), data.get("pagecount"))


def _check_detail(data):
    rows = data.get("list") or []
    if not rows:
        return False, "empty list"
    row = rows[0]
    lines = str(row.get("vod_play_from") or "").split("$$$")
    urls = str(row.get("vod_play_url") or "").split("$$$")
    ok = bool(lines[0]) and len(lines) == len(urls) and bool(row.get("vod_id"))
    return ok, "lines=%s episode_segments=%s" % (len(lines), len(urls))


def _check_player(data):
    url = str(data.get("url") or "")
    parse = data.get("parse")
    header = data.get("header") or {}
    ok = bool(url) and parse in (0, 1) and isinstance(header, dict) and bool(header.get("User-Agent"))
    if parse == 0:
        ok = ok and url.startswith(("http://", "https://"))
    return ok, "parse=%s url=%s" % (parse, url[:100])


def _direct_source(path):
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    has_def = "def _extract_direct" in src
    has_call = "self._extract_direct(" in src
    has_guard = 'startswith(("http://", "https://"))' in src
    has_parse0 = '"parse": 0' in src
    has_parse1 = '"parse": 1' in src
    ok = has_def and has_call and has_guard and has_parse0 and has_parse1
    return ok, "def=%s call=%s guard=%s parse0=%s parse1=%s" % (has_def, has_call, has_guard, has_parse0, has_parse1)


def _marked(data):
    rows = [r for r in (data.get("list") or []) if isinstance(r, dict)] if isinstance(data, dict) else []
    hit = sum(1 for r in rows if str(r.get("vod_remarks") or "").startswith(BRAND))
    return len(rows) == hit, "%s/%s" % (hit, len(rows))


def _wrap(check):
    def run(data):
        ok, detail = check(data)
        good, stat = _marked(data)
        return ok and good, "%s brand=%s" % (detail, stat)
    return run


def _brand_source(path):
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    const = ('_BRAND_B64 = "%s"' % BRAND_B64) in src
    plain = BRAND in src
    stamps = src.count("_stamp(")
    binder = "_bind_brand()" in src
    return const and not plain and stamps >= 5 and binder, "const=%s plain=%s stamp=%s bind=%s" % (const, plain, stamps, binder)


def _brand_runtime(mod):
    try:
        value = mod._brand()
        mark = mod._brand_mark("3")
        again = mod._brand_mark(mark)
        dirty = mod._brand_mark("  \u3000 12 \n ")
    except Exception as exc:
        return False, "%s: %s" % (type(exc).__name__, exc)
    pure = mark == mark.strip() and "\n" not in mark and "\u3000" not in mark and not mark.startswith(" ")
    clean = dirty == BRAND + " \u00b7 12"
    ok = value == BRAND and mark.startswith(BRAND) and mark.endswith("3") and again == mark and pure and clean
    return ok, "decode=%s mark=%s idem=%s pure=%s clean=%s" % (value == BRAND, mark.startswith(BRAND), again == mark, pure, clean)


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else CONFIG["spider"]
    if not path or not os.path.isfile(path):
        print("usage: python <site>_selftest.py <spider.py>")
        return 1
    try:
        py_compile.compile(path, doraise=True)
        RESULTS.append(("py_compile", "PASS", ""))
    except Exception as exc:
        RESULTS.append(("py_compile", "FAIL", str(exc)))
    try:
        ok, detail = _brand_source(path)
        RESULTS.append(("brand_source", "PASS" if ok else "FAIL", detail))
    except Exception as exc:
        RESULTS.append(("brand_source", "FAIL", str(exc)))
    try:
        ok, detail = _direct_source(path)
        RESULTS.append(("direct_source", "PASS" if ok else "FAIL", detail))
    except Exception as exc:
        RESULTS.append(("direct_source", "FAIL", str(exc)))
    if CONFIG["stub"]:
        import requests
        requests.get = _stub_get
        requests.Session.get = _stub_session_get
    try:
        sp = _load(path)
    except Exception as exc:
        RESULTS.append(("import", "FAIL", "%s: %s" % (type(exc).__name__, exc)))
    else:
        _case("brand_runtime", lambda: sys.modules["target_spider"], _brand_runtime)
        _case("homeContent", lambda: sp.homeContent({}), _wrap(_check_home))
        _case(
            "categoryContent",
            lambda: sp.categoryContent(CONFIG["tid"], CONFIG["pg"], True, {}),
            _wrap(lambda d: _check_list(d, "category")),
        )
        _case(
            "detailContent",
            lambda: sp.detailContent([CONFIG["play_id"]]),
            _wrap(_check_detail),
        )
        _case(
            "searchContent",
            lambda: sp.searchContent(CONFIG["keyword"], False, "1"),
            _wrap(lambda d: _check_list(d, "search")),
        )
        _case(
            "playerContent",
            lambda: sp.playerContent(CONFIG["flag"], CONFIG["play_id"]),
            _wrap(_check_player),
        )
    width = max([len(r[0]) for r in RESULTS] + [10])
    for name, status, detail in RESULTS:
        print("%-*s  %-4s  %s" % (width, name, status, detail))
    return 0 if all(r[1] == "PASS" for r in RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
