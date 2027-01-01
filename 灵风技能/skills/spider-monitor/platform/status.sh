#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ -f data/server.pid ] && kill -0 "$(cat data/server.pid)" 2>/dev/null; then
  echo "运行中 PID $(cat data/server.pid)  http://127.0.0.1:8766/"
  curl -s --max-time 5 http://127.0.0.1:8766/api/status || true
  echo
else
  echo "未运行（跑 ./start.sh 拉起）"
fi
