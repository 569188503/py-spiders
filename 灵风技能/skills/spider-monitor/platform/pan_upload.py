#!/usr/bin/env python3
import argparse, base64, hashlib, json, os, sys, urllib.parse, urllib.request, pathlib
BASE = "https://your-pan.example"
def key_from_source(url):
    p = urllib.parse.urlparse(url)
    if p.netloc != "your-pan.example":
        return None
    path = urllib.parse.unquote(p.path)
    if path.startswith("/raw/"):
        return path[len("/raw/"):]
    return None
def main():
    ap = argparse.ArgumentParser(description="Upload a repaired spider back to its original pan path")
    ap.add_argument("file")
    ap.add_argument("--source-url", required=True)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    key = key_from_source(a.source_url)
    if not key:
        print(json.dumps({"ok": False, "error": "source_url not on pan", "source_url": a.source_url}, ensure_ascii=False)); return 2
    data = pathlib.Path(a.file).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    if a.dry_run:
        print(json.dumps({"ok": True, "dry_run": True, "key": key, "size": len(data), "sha256": sha}, ensure_ascii=False)); return 0
    pw = os.environ.get("PAN_ADMIN_PASSWORD")
    if not pw:
        print(json.dumps({"ok": False, "error": "PAN_ADMIN_PASSWORD env not set (credential is never stored in files)"}, ensure_ascii=False)); return 3
    url = BASE + "/api/write/items/" + urllib.parse.quote(key, safe="/")
    req = urllib.request.Request(url, data=data, method="PUT", headers={
        "Authorization": "Basic " + base64.b64encode(("admin:" + pw).encode()).decode(),
        "Content-Type": "text/x-python",
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"})
    with urllib.request.urlopen(req, timeout=60) as r:
        status = r.status
    raw = BASE + "/raw/" + urllib.parse.quote(key, safe="/")
    back = b""
    try:
        import requests, time
        for _ in range(3):
            try:
                resp = requests.get(raw, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"}, timeout=60)
                if resp.status_code == 200 and len(resp.content) == len(data):
                    back = resp.content; break
                back = resp.content
            except Exception:
                time.sleep(2)
    except ImportError:
        vreq = urllib.request.Request(raw, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"})
        with urllib.request.urlopen(vreq, timeout=60) as r:
            back = r.read()
    ok = hashlib.sha256(back).hexdigest() == sha
    print(json.dumps({"ok": ok, "key": key, "size": len(data), "sha256": sha, "put_status": status, "verify": "sha256 match" if ok else "MISMATCH"}, ensure_ascii=False))
    return 0 if ok else 4
if __name__ == "__main__":
    sys.exit(main())
