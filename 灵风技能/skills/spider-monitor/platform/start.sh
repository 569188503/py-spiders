#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
mkdir -p data backups logs
if [ -f data/server.pid ] && kill -0 "$(cat data/server.pid)" 2>/dev/null; then
  echo "已在运行 PID $(cat data/server.pid)  http://127.0.0.1:8766/"
  exit 0
fi
nohup python3 server.py >> logs/server.log 2>&1 &
echo $! > data/server.pid
sleep 1
if kill -0 "$(cat data/server.pid)" 2>/dev/null; then
  echo "已启动 PID $(cat data/server.pid)  http://127.0.0.1:8766/"
else
  echo "启动失败，看 logs/server.log"; tail -20 logs/server.log; exit 1
fi
