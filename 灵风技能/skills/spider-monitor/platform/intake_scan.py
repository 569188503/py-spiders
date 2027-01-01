#!/usr/bin/env python3
import hashlib
import json
import py_compile
import sys
import tempfile
import zipfile
from pathlib import Path

BASE = Path(__file__).resolve().parent
INCOMING = BASE / "incoming"
WORKSPACE = Path.home() / "workspace"
FILM_MARKERS = ("homeContent", "categoryContent", "detailContent",
                "searchContent", "playerContent", "_BRAND_B64")


def scan_py(path, display_name):
    raw = path.read_bytes()
    text = raw.decode("utf-8", "ignore")
    markers = [m for m in FILM_MARKERS if m in text]
    syntax_ok = True
    syntax_error = ""
    try:
        with tempfile.TemporaryDirectory() as td:
            py_compile.compile(str(path), cfile=str(Path(td) / "x.pyc"), doraise=True)
    except Exception as e:
        syntax_ok = False
        syntax_error = str(e)[:300]
    existing = WORKSPACE / (path.stem + ".py")
    same_as_existing = bool(existing.exists() and existing.read_bytes() == raw)
    return {
        "name": path.stem,
        "file": display_name,
        "size": len(raw),
        "sha256": hashlib.sha256(raw).hexdigest(),
        "syntax_ok": syntax_ok,
        "syntax_error": syntax_error,
        "film_markers": markers,
        "is_film_spider": len(markers) >= 3,
        "has_existing": existing.exists(),
        "same_as_existing": same_as_existing,
        "has_selftest": (WORKSPACE / (path.stem + "_selftest.py")).exists(),
    }


def main():
    INCOMING.mkdir(parents=True, exist_ok=True)
    results = []
    for p in sorted(INCOMING.rglob("*")):
        if p.is_dir():
            continue
        if p.suffix == ".py" and not p.name.endswith("_selftest.py"):
            results.append(scan_py(p, str(p.relative_to(INCOMING))))
        elif p.suffix == ".zip":
            try:
                with zipfile.ZipFile(p) as z:
                    for info in z.infolist():
                        name = Path(info.filename).name
                        if not name.endswith(".py") or name.endswith("_selftest.py"):
                            continue
                        with tempfile.TemporaryDirectory() as td:
                            tmp = Path(td) / name
                            tmp.write_bytes(z.read(info))
                            results.append(scan_py(tmp, f"{p.name}!{info.filename}"))
            except zipfile.BadZipFile:
                results.append({"name": p.stem, "file": p.name, "error": "bad_zip"})
    film = [r for r in results if r.get("is_film_spider")]
    other = [r for r in results if not r.get("is_film_spider")]
    broken = [r for r in film if not r.get("syntax_ok")]
    print(json.dumps({
        "total": len(results),
        "film_spiders": len(film),
        "unrelated_skipped": [r["file"] for r in other],
        "syntax_broken": [r["file"] for r in broken],
        "duplicates_existing": [r["file"] for r in film if r.get("has_existing") and not r.get("same_as_existing")],
        "identical_existing": [r["file"] for r in film if r.get("same_as_existing")],
        "files": results,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
