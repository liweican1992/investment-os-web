#!/usr/bin/env bash
# Created by 李伟灿
# vm04 Investment OS Web service launcher.

set -euo pipefail

APP_ROOT="/disk1/liwc/workspace/investment-os-web"
PYTHON="/disk1/liwc/venvs/investment-os/bin/python"
WORKSPACE="/disk1/liwc/InvestmentOS"
RUNTIME_DIR="/disk1/liwc/run/investment-os-web"
PID_FILE="$RUNTIME_DIR/server.pid"
LOG_FILE="$RUNTIME_DIR/server.log"

export HOME="/disk1/liwc"
export CODEX_HOME="/disk1/liwc/.codex"
export PATH="/disk1/liwc/bin:/bin:/usr/bin:/usr/local/bin:/sbin"

find_pid() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(cat "$PID_FILE" 2>/dev/null || true)"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      printf '%s\n' "$pid"
      return 0
    fi
  fi

  pgrep -f "^${PYTHON} ${APP_ROOT}/server.py .*--port 8766" | head -n 1 || true
}

start_service() {
  mkdir -p "$RUNTIME_DIR"
  chmod 700 "$RUNTIME_DIR"

  local pid
  pid="$(find_pid)"
  if [[ -n "$pid" ]]; then
    printf 'Investment OS Web 已在运行，PID=%s\n' "$pid"
    printf '%s\n' "$pid" > "$PID_FILE"
    return 0
  fi

  cd "$APP_ROOT"
  nohup "$PYTHON" "$APP_ROOT/server.py" \
    --workspace "$WORKSPACE" \
    --host 127.0.0.1 \
    --port 8766 \
    --firebase-admin-credentials /disk1/liwc/secrets/firebase-adminsdk.json \
    --firebase-web-config /disk1/liwc/secrets/firebase-web-config.json \
    --credential-encryption-key-file /disk1/liwc/secrets/credential-encryption.key \
    >> "$LOG_FILE" 2>&1 &

  pid=$!
  printf '%s\n' "$pid" > "$PID_FILE"
  sleep 2

  if ! kill -0 "$pid" 2>/dev/null; then
    printf 'Investment OS Web 启动失败，请检查 %s\n' "$LOG_FILE" >&2
    return 1
  fi

  printf 'Investment OS Web 已启动，PID=%s\n' "$pid"
}

stop_service() {
  local pid
  pid="$(find_pid)"
  if [[ -z "$pid" ]]; then
    rm -f "$PID_FILE"
    printf 'Investment OS Web 未运行\n'
    return 0
  fi

  kill "$pid"
  for _ in {1..20}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      rm -f "$PID_FILE"
      printf 'Investment OS Web 已停止\n'
      return 0
    fi
    sleep 1
  done

  kill -9 "$pid"
  rm -f "$PID_FILE"
  printf 'Investment OS Web 已强制停止\n'
}

status_service() {
  local pid
  pid="$(find_pid)"
  if [[ -z "$pid" ]]; then
    printf 'Investment OS Web 未运行\n'
    return 1
  fi

  printf 'Investment OS Web 正在运行，PID=%s\n' "$pid"
  tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(HOME|CODEX_HOME|PATH)='
}

case "${1:-status}" in
  start) start_service ;;
  stop) stop_service ;;
  restart) stop_service; start_service ;;
  status) status_service ;;
  *) printf '用法: %s {start|stop|restart|status}\n' "$0" >&2; exit 2 ;;
esac
