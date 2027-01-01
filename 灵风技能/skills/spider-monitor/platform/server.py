#!/usr/bin/env python3
# py 监控平台 Web 服务：只绑本机（config host，默认 127.0.0.1:8766），无鉴权，绝不暴露公网。
import json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
from monitor import Monitor, BASE

STATIC = BASE / "static"
MIME = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8"}

def make_handler(monitor):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass
        def _json(self, obj, code=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            try:
                return json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except Exception:
                return {}
        def _start_bg(self, fn):
            if monitor.progress.get("running"):
                return self._json({"error": "已有检测/修复在进行中", "progress": monitor.progress}, 409)
            def run():
                try:
                    fn()
                except Exception as e:
                    monitor.progress["last_result"] = {"error": str(e)[:300]}
            threading.Thread(target=run, daemon=True).start()
            self._json({"started": True}, 202)
        def do_GET(self):
            u = urlparse(self.path)
            q = parse_qs(u.query)
            try:
                if u.path in ("/", "/index.html"):
                    return self._static("index.html")
                if u.path.startswith("/static/"):
                    return self._static(u.path[len("/static/"):])
                if u.path == "/api/status":
                    return self._json(monitor.summary())
                if u.path == "/api/files":
                    return self._json({"files": monitor.list_files(
                        source=(q.get("source") or [None])[0],
                        content=(q.get("content") or [None])[0],
                        category=(q.get("category") or [None])[0]),
                        "progress": monitor.progress})
                if u.path == "/api/history":
                    name = (q.get("name") or [""])[0]
                    return self._json(monitor.history(name, int((q.get("limit") or [50])[0])))
                if u.path == "/api/queue":
                    return self._json({"queue": monitor.list_queue(q=(q.get("q") or [None])[0], status=(q.get("status") or [None])[0], category=(q.get("category") or [None])[0], sort=(q.get("sort") or [None])[0])})
                if u.path == "/api/trend":
                    days = int((q.get("days") or [7])[0])
                    return self._json({"days": days, "trend": monitor.trend(days)})
                return self._json({"error": "not found"}, 404)
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        def do_POST(self):
            u = urlparse(self.path)
            data = self._body()
            try:
                if u.path == "/api/check":
                    mode = "quick" if data.get("quick") else "full"
                    if data.get("name"):
                        names, only_ab = [data["name"]], False
                    elif data.get("only_abnormal"):
                        names, only_ab = None, True
                    else:
                        names, only_ab = None, False
                    repair = bool(data.get("repair"))
                    return self._start_bg(lambda: monitor.check_many(
                        names=names, mode=mode, only_abnormal=only_ab, repair_after=repair,
                        source=data.get("source"), content=data.get("content"),
                        limit=data.get("limit"), sample=data.get("sample"),
                        seed=data.get("seed")))
                if u.path == "/api/repair":
                    if not data.get("name"):
                        return self._json({"error": "缺少 name"}, 400)
                    return self._start_bg(lambda: monitor.repair(data["name"]))
                if u.path == "/api/queue-done":
                    ok = monitor.queue_done(data.get("name", ""), data.get("note", ""))
                    return self._json({"done": ok})
                return self._json({"error": "not found"}, 404)
            except Exception as e:
                return self._json({"error": str(e)[:300]}, 500)
        def _static(self, rel):
            p = (STATIC / rel).resolve()
            if STATIC.resolve() not in p.parents and p != STATIC.resolve():
                return self._json({"error": "forbidden"}, 403)
            if not p.is_file():
                return self._json({"error": "not found"}, 404)
            body = p.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", MIME.get(p.suffix, "application/octet-stream"))
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return H

def scheduler(monitor):
    cfg = monitor.config.get("schedule") or {}
    if not cfg.get("enabled", True):
        return
    quick_iv = int(cfg.get("quick_interval_sec", 3600))
    full_iv = int(cfg.get("full_interval_sec", 86400))
    last_quick = last_full = time.time()  # 启动不立即跑，避免惊扰；到期才跑
    while True:
        time.sleep(30)
        now = time.time()
        try:
            if monitor.progress.get("running"):
                continue
            if full_iv and now - last_full >= full_iv:
                last_full = now
                monitor.check_many(mode="full", repair_after=True)
            elif quick_iv and now - last_quick >= quick_iv:
                last_quick = now
                monitor.check_many(mode="quick")
        except Exception:
            pass

def make_server(monitor=None, host=None, port=None):
    monitor = monitor or Monitor()
    host = host if host is not None else monitor.host
    port = port if port is not None else monitor.port
    return ThreadingHTTPServer((host, port), make_handler(monitor)), monitor

def main():
    server, monitor = make_server()
    threading.Thread(target=scheduler, args=(monitor,), daemon=True).start()
    print(f"py监控平台 http://{monitor.host}:{monitor.port}/  watch={monitor.watch_dirs}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()
