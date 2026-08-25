#!/usr/bin/env bash
# vm04 Investment OS Web service launcher and M3 runtime gate.

set -euo pipefail

SCRIPT_PATH="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/$(basename -- "${BASH_SOURCE[0]}")"
APP_ROOT="${INVESTMENT_OS_SERVICE_APP_ROOT:-/disk1/liwc/workspace/investment-os-web}"
PYTHON_39="${INVESTMENT_OS_SERVICE_PYTHON_39:-/disk1/liwc/venvs/investment-os/bin/python}"
PYTHON_311="${INVESTMENT_OS_SERVICE_PYTHON_311:-/disk1/liwc/venvs/investment-os-py311/bin/python}"
WORKSPACE="${INVESTMENT_OS_SERVICE_WORKSPACE:-/disk1/liwc/InvestmentOS}"
RUNTIME_DIR="${INVESTMENT_OS_SERVICE_RUNTIME_DIR:-/disk1/liwc/run/investment-os-web}"
PID_FILE="$RUNTIME_DIR/server.pid"
LOG_FILE="$RUNTIME_DIR/server.log"
PROFILE_FILE="$RUNTIME_DIR/runtime-profile.env"
BACKUP_DIR="${INVESTMENT_OS_SERVICE_BACKUP_DIR:-/disk1/liwc/backups/investment-os-web}"
BACKUP_MARKER="$RUNTIME_DIR/m3-backup.env"
CANDIDATE_MARKER="$RUNTIME_DIR/m3-candidate-validation.env"
SHADOW_MARKER="$RUNTIME_DIR/m3-shadow-validation.env"
SDK_MARKER="$RUNTIME_DIR/m3-sdk-validation.env"
PORT="${INVESTMENT_OS_SERVICE_PORT:-8766}"
HOST="${INVESTMENT_OS_SERVICE_HOST:-0.0.0.0}"
SERVICE_SCRIPT="${INVESTMENT_OS_SERVICE_SCRIPT:-$SCRIPT_PATH}"
SDK_CONTRACT_SCOPE="per-user-sdk-contract"
SDK_CONTRACT_TESTS=(
  "tests/test_codex_sdk_executor.py"
  "tests/test_analysis_executor.py"
  "tests/test_fake_analysis_executor.py"
)

export HOME="/disk1/liwc"
export CODEX_HOME="/disk1/liwc/.codex"
export PATH="/disk1/liwc/bin:/bin:/usr/bin:/usr/local/bin:/sbin"
export INVESTMENT_OS_ANALYSIS_CONCURRENCY="${INVESTMENT_OS_ANALYSIS_CONCURRENCY:-4}"

mkdir -p "$RUNTIME_DIR"
chmod 700 "$RUNTIME_DIR"

profile_value() {
  local key="$1"
  if [[ ! -f "$PROFILE_FILE" ]]; then
    return 0
  fi
  awk -F= -v wanted="$key" '$1 == wanted {sub(/^[^=]*=/, ""); print; exit}' "$PROFILE_FILE"
}

active_python() {
  if [[ -n "${INVESTMENT_OS_PYTHON_PATH:-}" ]]; then
    printf '%s\n' "$INVESTMENT_OS_PYTHON_PATH"
    return 0
  fi
  local value
  value="$(profile_value python || true)"
  printf '%s\n' "${value:-$PYTHON_39}"
}

active_executor() {
  local value
  value="$(profile_value analysis_executor || true)"
  printf '%s\n' "${value:-cli}"
}

active_sdk_types() {
  local value
  value="$(profile_value sdk_analysis_types || true)"
  if [[ -n "$value" ]]; then
    printf '%s\n' "$value"
  elif [[ "$(active_python)" == "$PYTHON_311" ]]; then
    printf '%s\n' "discipline-draft"
  else
    printf '%s\n' ""
  fi
}

write_profile() {
  local python_path="$1"
  local executor="$2"
  local sdk_types="$3"
  local temporary="$PROFILE_FILE.tmp.$$"
  umask 077
  printf 'python=%s\nanalysis_executor=%s\nsdk_analysis_types=%s\n' \
    "$python_path" "$executor" "$sdk_types" > "$temporary"
  mv -f "$temporary" "$PROFILE_FILE"
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  else
    shasum -a 256 "$1" | awk '{print $1}'
  fi
}

sha256_stdin() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum | awk '{print $1}'
  else
    shasum -a 256 | awk '{print $1}'
  fi
}

candidate_python() {
  env -u COMPANY_API_KEY -u OPENAI_API_KEY "$PYTHON_311" "$@"
}

m3_code_fingerprint() {
  [[ -f "$APP_ROOT/server.py" ]] || return 1
  [[ -f "$APP_ROOT/analysis_executor.py" ]] || return 1
  [[ -f "$SERVICE_SCRIPT" ]] || return 1
  [[ -f "$APP_ROOT/requirements-codex-sdk.txt" ]] || return 1
  {
    printf 'server.py=%s\n' "$(sha256_file "$APP_ROOT/server.py")"
    printf 'analysis_executor.py=%s\n' "$(sha256_file "$APP_ROOT/analysis_executor.py")"
    printf 'service-script=%s\n' "$(sha256_file "$SERVICE_SCRIPT")"
    printf 'requirements-codex-sdk.txt=%s\n' "$(sha256_file "$APP_ROOT/requirements-codex-sdk.txt")"
  } | sha256_stdin
}

marker_value() {
  local marker="$1" key="$2"
  awk -F= -v wanted="$key" '$1 == wanted {sub(/^[^=]*=/, ""); print; exit}' "$marker"
}

marker_passed() {
  local marker="$1" expected archive current_version current_sdk_version
  [[ -f "$marker" ]] && grep -q '^status=passed$' "$marker" || return 1
  case "$marker" in
    "$CANDIDATE_MARKER")
      [[ "$(marker_value "$marker" python)" == "$PYTHON_311" ]] || return 1
      [[ -x "$PYTHON_311" ]] || return 1
      current_version="$(candidate_python -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')" || return 1
      current_sdk_version="$(candidate_python -c 'import openai_codex; print(openai_codex.__version__)')" || return 1
      [[ "$current_version" == 3.11.* ]] || return 1
      [[ "$current_sdk_version" == "0.147.0" ]] || return 1
      [[ "$(marker_value "$marker" python_version)" == "$current_version" ]] || return 1
      [[ "$(marker_value "$marker" sdk_version)" == "$current_sdk_version" ]] || return 1
      ;;
    "$SHADOW_MARKER"|"$BACKUP_MARKER")
      expected="$(m3_code_fingerprint)" || return 1
      [[ "$(marker_value "$marker" code_fingerprint)" == "$expected" ]] || return 1
      if [[ "$marker" == "$BACKUP_MARKER" ]]; then
        archive="$(marker_value "$marker" archive)"
        [[ -n "$archive" && -f "$archive" ]] || return 1
      fi
      ;;
    "$SDK_MARKER")
      expected="$(m3_code_fingerprint)" || return 1
      [[ "$(marker_value "$marker" code_fingerprint)" == "$expected" ]] || return 1
      [[ "$(marker_value "$marker" scope)" == "$SDK_CONTRACT_SCOPE" ]] || return 1
      [[ "$(marker_value "$marker" python)" == "$PYTHON_311" ]] || return 1
      [[ -x "$PYTHON_311" ]] || return 1
      current_version="$(candidate_python -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')" || return 1
      current_sdk_version="$(candidate_python -c 'import openai_codex; print(openai_codex.__version__)')" || return 1
      [[ "$current_version" == 3.11.* ]] || return 1
      [[ "$current_sdk_version" == "0.147.0" ]] || return 1
      [[ "$(marker_value "$marker" python_version)" == "$current_version" ]] || return 1
      [[ "$(marker_value "$marker" sdk_version)" == "$current_sdk_version" ]] || return 1
      [[ "$(marker_value "$marker" network)" == "not-used" ]] || return 1
      [[ "$(marker_value "$marker" key)" == "not-required" ]] || return 1
      [[ "$(marker_value "$marker" contract_tests)" == "${SDK_CONTRACT_TESTS[*]}" ]] || return 1
      ;;
  esac
}

candidate_check() {
  [[ -x "$PYTHON_311" ]] || { printf '候选解释器不存在：%s\n' "$PYTHON_311" >&2; return 1; }
  local version sdk_version
  version="$(candidate_python -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
  [[ "$version" == 3.11.* ]] || { printf '候选解释器版本不是 Python 3.11：%s\n' "$version" >&2; return 1; }
  sdk_version="$(candidate_python -c 'import openai_codex; print(openai_codex.__version__)')"
  [[ "$sdk_version" == "0.147.0" ]] || { printf '候选 SDK 版本不是 0.147.0：%s\n' "$sdk_version" >&2; return 1; }
  candidate_python -c 'import cryptography, firebase_admin, pypdf'
  printf '候选解释器通过版本与 SDK 依赖检查：%s (%s, SDK %s)\n' "$PYTHON_311" "$version" "$sdk_version"
}

validate_candidate() {
  candidate_check
  local temporary="$CANDIDATE_MARKER.tmp.$$" version sdk_version
  version="$(candidate_python -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
  sdk_version="$(candidate_python -c 'import openai_codex; print(openai_codex.__version__)')"
  umask 077
  printf 'status=passed\npython=%s\npython_version=%s\nsdk_version=%s\nvalidated_at=%s\nscope=version-sdk-imports\n' \
    "$PYTHON_311" "$version" "$sdk_version" "$(date '+%Y-%m-%dT%H:%M:%S%z')" > "$temporary"
  mv -f "$temporary" "$CANDIDATE_MARKER"
  printf '候选门禁已记录：%s\n' "$CANDIDATE_MARKER"
}

mark_external_gate() {
  local marker="$1" scope="$2" command_name="$4" fingerprint
  [[ "${3:-}" == "passed" ]] || { printf '用法：%s passed\n' "$command_name" >&2; return 2; }
  fingerprint="$(m3_code_fingerprint)" || { printf '无法计算 M3 代码指纹。\n' >&2; return 1; }
  local temporary="$marker.tmp.$$"
  umask 077
  printf 'status=passed\nvalidated_at=%s\nscope=%s\ncode_fingerprint=%s\n' \
    "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$scope" "$fingerprint" > "$temporary"
  mv -f "$temporary" "$marker"
  printf '外部门禁已记录：%s\n' "$marker"
}

validate_sdk_contract() {
  candidate_check
  local test_file temporary fingerprint version sdk_version
  for test_file in "${SDK_CONTRACT_TESTS[@]}"; do
    [[ -f "$APP_ROOT/$test_file" ]] || {
      printf 'SDK 合约测试文件不存在：%s\n' "$APP_ROOT/$test_file" >&2
      return 1
    }
    (
      cd "$APP_ROOT"
      env -u COMPANY_API_KEY -u OPENAI_API_KEY \
        INVESTMENT_OS_ANALYSIS_EXECUTOR=cli \
        INVESTMENT_OS_SDK_ANALYSIS_TYPES=discipline-draft \
        "$PYTHON_311" "$test_file"
    ) || {
      printf 'SDK 合约测试失败：%s\n' "$test_file" >&2
      return 1
    }
  done

  fingerprint="$(m3_code_fingerprint)" || {
    printf '无法计算 M3 代码指纹。\n' >&2
    return 1
  }
  version="$(candidate_python -c 'import sys; print(".".join(map(str, sys.version_info[:3])))')"
  sdk_version="$(candidate_python -c 'import openai_codex; print(openai_codex.__version__)')"
  temporary="$SDK_MARKER.tmp.$$"
  umask 077
  printf 'status=passed\nscope=%s\npython=%s\npython_version=%s\nsdk_version=%s\nnetwork=not-used\nkey=not-required\ncontract_tests=%s\ncode_fingerprint=%s\nvalidated_at=%s\n' \
    "$SDK_CONTRACT_SCOPE" "$PYTHON_311" "$version" "$sdk_version" "${SDK_CONTRACT_TESTS[*]}" "$fingerprint" "$(date '+%Y-%m-%dT%H:%M:%S%z')" > "$temporary"
  mv -f "$temporary" "$SDK_MARKER"
  printf 'SDK 用户上下文合约门禁已记录：%s\n' "$SDK_MARKER"
}

backup_m3() {
  local stamp archive temporary fingerprint
  stamp="$(date '+%Y%m%d-%H%M%S')"
  fingerprint="$(m3_code_fingerprint)" || { printf '无法计算 M3 代码指纹。\n' >&2; return 1; }
  mkdir -p "$BACKUP_DIR"
  chmod 700 "$BACKUP_DIR"
  archive="$BACKUP_DIR/m3-before-py311-${stamp}.tar.gz"
  tar -czf "$archive" -C "$APP_ROOT" \
    --exclude='.git' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='鱼盆趋势' \
    .
  [[ -s "$archive" ]] || { printf 'M3 备份归档未生成：%s\n' "$archive" >&2; return 1; }
  temporary="$BACKUP_MARKER.tmp.$$"
  umask 077
  printf 'status=passed\narchive=%s\ncreated_at=%s\nscope=application-tree\ncode_fingerprint=%s\n' \
    "$archive" "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$fingerprint" > "$temporary"
  mv -f "$temporary" "$BACKUP_MARKER"
  printf 'M3 备份已建立：%s\n' "$archive"
}

process_command() {
  local pid="$1"
  [[ -r "/proc/$pid/cmdline" ]] || return 0
  tr '\0' ' ' < "/proc/$pid/cmdline"
}

process_matches_service() {
  local pid="$1" command_line
  command_line="$(process_command "$pid")"
  [[ "$command_line" == *"$APP_ROOT/server.py"* && "$command_line" == *"--port $PORT"* ]]
}

find_pid() {
  if [[ -f "$PID_FILE" ]]; then
    local pid
    pid="$(<"$PID_FILE")"
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null && process_matches_service "$pid"; then
      printf '%s\n' "$pid"
      return 0
    fi
  fi

  local candidate
  for candidate in $(pgrep -f "$APP_ROOT/server.py" 2>/dev/null || true); do
    if kill -0 "$candidate" 2>/dev/null && process_matches_service "$candidate"; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
}

wait_for_health() {
  local url="http://127.0.0.1:${PORT}/api/health"
  if ! command -v curl >/dev/null 2>&1; then
    sleep 2
    return 0
  fi
  for _ in {1..20}; do
    if curl -fsS --max-time 2 "$url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  return 1
}

start_service() {
  local python_path executor sdk_types pid
  python_path="$(active_python)"
  executor="$(active_executor)"
  sdk_types="$(active_sdk_types)"
  [[ -x "$python_path" ]] || { printf '解释器不存在或不可执行：%s\n' "$python_path" >&2; return 1; }
  if [[ "$python_path" == "$PYTHON_311" ]]; then
    marker_passed "$CANDIDATE_MARKER" || { printf '拒绝直接启动 Python 3.11：候选验证门禁未通过。\n' >&2; return 1; }
    marker_passed "$SHADOW_MARKER" || { printf '拒绝直接启动 Python 3.11：影子服务验证门禁未通过。\n' >&2; return 1; }
    marker_passed "$SDK_MARKER" || { printf '拒绝直接启动 Python 3.11：SDK 用户上下文合约门禁未通过。\n' >&2; return 1; }
    marker_passed "$BACKUP_MARKER" || { printf '拒绝直接启动 Python 3.11：M3 备份门禁未通过。\n' >&2; return 1; }
  fi

  pid="$(find_pid || true)"
  if [[ -n "$pid" ]]; then
    printf 'Investment OS Web 已在运行，PID=%s，Python=%s，executor=%s，sdk_types=%s\n' \
      "$pid" "$python_path" "$executor" "${sdk_types:-<none>}"
    printf '%s\n' "$pid" > "$PID_FILE"
    return 0
  fi

  cd "$APP_ROOT"
  nohup env \
    INVESTMENT_OS_ANALYSIS_EXECUTOR="$executor" \
    INVESTMENT_OS_SDK_ANALYSIS_TYPES="$sdk_types" \
    "$python_path" "$APP_ROOT/server.py" \
    --workspace "$WORKSPACE" \
    --host "$HOST" \
    --port "$PORT" \
    --firebase-admin-credentials /disk1/liwc/secrets/firebase-adminsdk.json \
    --firebase-web-config /disk1/liwc/secrets/firebase-web-config.json \
    --credential-encryption-key-file /disk1/liwc/secrets/credential-encryption.key \
    >> "$LOG_FILE" 2>&1 &

  pid=$!
  printf '%s\n' "$pid" > "$PID_FILE"
  if ! wait_for_health; then
    printf 'Investment OS Web 健康检查失败，请检查 %s\n' "$LOG_FILE" >&2
    kill "$pid" 2>/dev/null || true
    rm -f "$PID_FILE"
    return 1
  fi
  printf 'Investment OS Web 已启动，PID=%s，Python=%s，executor=%s，sdk_types=%s\n' \
    "$pid" "$python_path" "$executor" "${sdk_types:-<none>}"
}

stop_service() {
  local pid
  pid="$(find_pid || true)"
  if [[ -z "$pid" ]]; then
    rm -f "$PID_FILE"
    printf 'Investment OS Web 未运行\n'
    return 0
  fi

  kill "$pid" 2>/dev/null || true
  for _ in {1..20}; do
    if ! kill -0 "$pid" 2>/dev/null; then
      rm -f "$PID_FILE"
      printf 'Investment OS Web 已停止，PID=%s\n' "$pid"
      return 0
    fi
    sleep 1
  done

  kill -9 "$pid" 2>/dev/null || true
  rm -f "$PID_FILE"
  printf 'Investment OS Web 已强制停止，PID=%s\n' "$pid"
}

status_service() {
  local pid python_path executor sdk_types
  python_path="$(active_python)"
  executor="$(active_executor)"
  sdk_types="$(active_sdk_types)"
  printf 'runtime_profile=%s\n' "$PROFILE_FILE"
  printf 'python_path=%s\nanalysis_executor=%s\nsdk_analysis_types=%s\n' \
    "$python_path" "$executor" "${sdk_types:-<none>}"
  pid="$(find_pid || true)"
  if [[ -z "$pid" ]]; then
    printf 'Investment OS Web 未运行\n'
    return 1
  fi
  printf 'Investment OS Web 正在运行，PID=%s\n' "$pid"
  printf 'cmdline=%s\n' "$(process_command "$pid")"
  if [[ -r "/proc/$pid/environ" ]]; then
    tr '\0' '\n' < "/proc/$pid/environ" | grep -E '^(HOME|CODEX_HOME|INVESTMENT_OS_ANALYSIS_EXECUTOR|INVESTMENT_OS_SDK_ANALYSIS_TYPES|INVESTMENT_OS_ANALYSIS_CONCURRENCY)=' || true
  fi
}

switch_to_py311() {
  marker_passed "$CANDIDATE_MARKER" || { printf '缺少候选验证门禁：%s\n' "$CANDIDATE_MARKER" >&2; return 1; }
  marker_passed "$SHADOW_MARKER" || { printf '缺少影子服务验证门禁：%s\n' "$SHADOW_MARKER" >&2; return 1; }
  marker_passed "$SDK_MARKER" || { printf '缺少 SDK 用户上下文合约门禁：%s\n' "$SDK_MARKER" >&2; return 1; }
  marker_passed "$BACKUP_MARKER" || { printf '缺少 M3 备份门禁：%s\n' "$BACKUP_MARKER" >&2; return 1; }
  stop_service
  write_profile "$PYTHON_311" "cli" "discipline-draft"
  if ! start_service; then
    printf 'Python 3.11 启动/健康检查失败，自动回滚到 Python 3.9 + 纯 CLI。\n' >&2
    write_profile "$PYTHON_39" "cli" ""
    start_service
    return 1
  fi
}

rollback_service() {
  stop_service
  write_profile "$PYTHON_39" "cli" ""
  start_service
  printf '已回滚到 Python 3.9 + 纯 CLI；discipline-draft SDK allowlist 已关闭。\n'
}

case "${1:-status}" in
  start) start_service ;;
  stop) stop_service ;;
  restart) stop_service; start_service ;;
  status) status_service ;;
  validate-candidate) validate_candidate ;;
  validate-sdk-contract) validate_sdk_contract ;;
  backup-m3) backup_m3 ;;
  mark-shadow-validated) mark_external_gate "$SHADOW_MARKER" "shadow-service" "${2:-}" "$0 mark-shadow-validated" ;;
  switch-to-py311) switch_to_py311 ;;
  rollback) rollback_service ;;
  *) printf '用法: %s {start|stop|restart|status|validate-candidate|validate-sdk-contract|backup-m3|mark-shadow-validated passed|switch-to-py311|rollback}\n' "$0" >&2; exit 2 ;;
esac
