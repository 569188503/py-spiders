#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ -f data/server.pid ] && kill -0 "$(cat data/server.pid)" 2>/dev/null; then
  kill "$(cat data/server.pid)"; rm -f data/server.pid; echo "已停止"
else
  echo "未运行"; rm -f data/server.pid
fi
