"""Bounded execution contracts for Investment OS analysis jobs."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import importlib
import json
import os
from pathlib import Path
import re
import signal
import shutil
import subprocess
import threading
import time
from typing import Any, Callable, Mapping, Protocol


EXECUTION_EVENT_SCHEMA = "investment-os/execution-event-v1"
EXECUTION_STATUSES = frozenset({"completed", "failed", "timed_out", "cancelled", "blocked"})


def _resolved_child(path: Path, parent: Path, label: str) -> Path:
    resolved = Path(path).expanduser().resolve(strict=False)
    try:
        resolved.relative_to(parent)
    except ValueError as exc:
        raise ValueError(f"{label} 必须位于 {parent}") from exc
    return resolved


@dataclass(frozen=True)
class ExecutionSpec:
    """All in-memory inputs required by an analysis executor.

    The environment is deliberately excluded from ``repr`` and from the safe
    archive metadata returned by :meth:`archive_metadata`.
    """

    run_id: str
    workspace: Path
    run_dir: Path
    command: tuple[str, ...]
    environment: Mapping[str, str] = field(repr=False)
    prompt: str = field(default="", repr=False)
    model: str | None = None
    analysis_type: str = ""
    network_access: bool = False
    timeout_seconds: int = 1800
    stdout_path: Path | None = None
    stderr_path: Path | None = None
    event_path: Path | None = None

    def __post_init__(self) -> None:
        run_id = str(self.run_id).strip()
        if not run_id:
            raise ValueError("run_id 不能为空")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds 必须大于 0")

        workspace = Path(self.workspace).expanduser().resolve(strict=False)
        run_dir = _resolved_child(Path(self.run_dir), workspace, "run_dir")
        stdout_path = _resolved_child(self.stdout_path or run_dir / "stdout.log", run_dir, "stdout_path")
        stderr_path = _resolved_child(self.stderr_path or run_dir / "stderr.log", run_dir, "stderr_path")
        event_path = _resolved_child(self.event_path or run_dir / "codex-events.jsonl", run_dir, "event_path")

        object.__setattr__(self, "run_id", run_id)
        object.__setattr__(self, "workspace", workspace)
        object.__setattr__(self, "run_dir", run_dir)
        object.__setattr__(self, "command", tuple(str(part) for part in self.command))
        object.__setattr__(self, "environment", dict(self.environment))
        object.__setattr__(self, "prompt", str(self.prompt))
        object.__setattr__(self, "model", str(self.model).strip() if self.model else None)
        object.__setattr__(self, "analysis_type", str(self.analysis_type).strip())
        object.__setattr__(self, "stdout_path", stdout_path)
        object.__setattr__(self, "stderr_path", stderr_path)
        object.__setattr__(self, "event_path", event_path)

    def archive_metadata(self) -> dict[str, Any]:
        """Return non-secret execution metadata suitable for JSON archives."""
        return {
            "run_id": self.run_id,
            "workspace": str(self.workspace),
            "run_dir": str(self.run_dir),
            "stdout_file": self.stdout_path.name,
            "stderr_file": self.stderr_path.name,
            "event_file": self.event_path.name,
            "model": self.model,
            "analysis_type": self.analysis_type,
            "network_access": self.network_access,
            "timeout_seconds": self.timeout_seconds,
        }


@dataclass(frozen=True)
class ExecutionResult:
    status: str
    exit_code: int | None
    duration_seconds: float
    error: str = ""
    executor: str = ""
    executor_version: str = ""

    def __post_init__(self) -> None:
        if self.status not in EXECUTION_STATUSES:
            raise ValueError(f"不支持的执行状态：{self.status}")
        if self.duration_seconds < 0:
            raise ValueError("duration_seconds 不能小于 0")


class AnalysisExecutor(Protocol):
    def execute(
        self,
        spec: ExecutionSpec,
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> ExecutionResult:
        """Execute one already-frozen analysis job."""


def create_execution_event(
    *,
    run_id: str,
    sequence: int,
    event_type: str,
    payload: Mapping[str, Any] | None = None,
    created_at: str | None = None,
) -> dict[str, Any]:
    event = {
        "schema": EXECUTION_EVENT_SCHEMA,
        "run_id": str(run_id),
        "sequence": sequence,
        "type": str(event_type),
        "created_at": created_at or datetime.now(timezone.utc).isoformat(),
        "payload": dict(payload or {}),
    }
    if not validate_execution_event(event):
        raise ValueError("执行事件字段不合法")
    return event


def validate_execution_event(event: Mapping[str, Any]) -> bool:
    required = {"schema", "run_id", "sequence", "type", "created_at", "payload"}
    if not required.issubset(event):
        return False
    return (
        event.get("schema") == EXECUTION_EVENT_SCHEMA
        and isinstance(event.get("run_id"), str)
        and bool(str(event.get("run_id", "")).strip())
        and isinstance(event.get("sequence"), int)
        and not isinstance(event.get("sequence"), bool)
        and event.get("sequence", -1) >= 0
        and isinstance(event.get("type"), str)
        and bool(str(event.get("type", "")).strip())
        and isinstance(event.get("created_at"), str)
        and bool(str(event.get("created_at", "")).strip())
        and isinstance(event.get("payload"), Mapping)
    )


def append_execution_event(path: Path, event: Mapping[str, Any]) -> None:
    """Append one validated internal event without rewriting prior progress."""
    if not validate_execution_event(event):
        raise ValueError("执行事件字段不合法")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(dict(event), ensure_ascii=False, separators=(",", ":")) + "\n")


def read_execution_events(path: Path, after: int = -1, limit: int = 200) -> list[dict[str, Any]]:
    """Read a bounded event page, ignoring partial or malformed JSONL rows."""
    try:
        cursor = int(after)
    except (TypeError, ValueError):
        cursor = -1
    try:
        page_size = min(max(int(limit), 0), 200)
    except (TypeError, ValueError):
        page_size = 200
    if page_size == 0 or not Path(path).is_file():
        return []
    events: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8", errors="replace") as stream:
        for line in stream:
            try:
                event = json.loads(line)
            except (json.JSONDecodeError, TypeError):
                continue
            if not isinstance(event, Mapping) or not validate_execution_event(event):
                continue
            if int(event["sequence"]) <= cursor:
                continue
            events.append(dict(event))
            if len(events) >= page_size:
                break
    return events


_SENSITIVE_MESSAGE_PATTERNS = (
    re.compile(r"(?i)((?:api[_ -]?key|token|secret|password)\s*[:=]\s*)[^\s,;]+"),
    re.compile(r'(?i)((?:api[_ -]?key|token|secret|password)\s*[\":=]+\s*)[^\s,;\"}]+'),
    re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b"),
)

_SENSITIVE_ENV_MARKERS = ("KEY", "TOKEN", "SECRET", "PASSWORD")


def _safe_message_text(value: Any, limit: int = 500) -> str:
    text = str(value or "").strip()
    for pattern in _SENSITIVE_MESSAGE_PATTERNS:
        text = pattern.sub(lambda match: (match.group(1) if match.lastindex else "") + "[已隐藏]", text)
    return text[:limit]


def codex_progress_events(
    document: Mapping[str, Any],
    environment: Mapping[str, str] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Map raw Codex JSON items to a small, secret-safe progress vocabulary."""
    safe_document = _redact_sdk_value(document, environment or {})
    raw_type = str(document.get("type") or "")
    item = safe_document.get("item") if isinstance(safe_document, Mapping) else None
    if not isinstance(item, Mapping):
        return []
    item_type = str(item.get("type") or "")
    item_id = str(item.get("id") or "").strip()
    tool_labels = {
        "command_execution": "命令执行",
        "file_change": "文件处理",
        "mcp_tool_call": "工具调用",
        "web_search": "联网检索",
        "image_generation": "图片生成",
    }
    if item_type in tool_labels and raw_type in {"item.started", "item.completed"}:
        payload = {"name": tool_labels[item_type]}
        if item_id:
            payload["item_id"] = item_id
        event_type = "tool.started" if raw_type == "item.started" else "tool.completed"
        return [(event_type, payload)]
    if item_type == "agent_message" and raw_type in {"item.started", "item.updated", "item.completed"}:
        text = _safe_message_text(item.get("text"))
        return [("message.delta", {"text": text})] if text else []
    return []


def _sdk_payload_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, Mapping):
        return dict(payload)
    model_dump = getattr(payload, "model_dump", None)
    if callable(model_dump):
        dumped = model_dump(by_alias=True, exclude_none=True, mode="json")
        return dict(dumped) if isinstance(dumped, Mapping) else {}
    return {}


def _sdk_item(document: Mapping[str, Any]) -> dict[str, Any]:
    item = document.get("item")
    if not isinstance(item, Mapping):
        return {}
    root = item.get("root")
    return dict(root) if isinstance(root, Mapping) else dict(item)


def sdk_progress_events(
    method: str,
    document: Mapping[str, Any],
    environment: Mapping[str, str] | None = None,
) -> list[tuple[str, dict[str, Any]]]:
    """Map Python SDK notifications to the stable internal event vocabulary."""
    safe_document = _redact_sdk_value(document, environment or {})
    if method == "item/agentMessage/delta":
        text = _safe_message_text(safe_document.get("delta") if isinstance(safe_document, Mapping) else "")
        return [("message.delta", {"text": text})] if text else []
    if method not in {"item/started", "item/completed"}:
        return []
    item = _sdk_item(safe_document if isinstance(safe_document, Mapping) else {})
    item_type = str(item.get("type") or "")
    tool_labels = {
        "commandExecution": "命令执行",
        "fileChange": "文件处理",
        "mcpToolCall": "工具调用",
        "webSearch": "联网检索",
        "imageGeneration": "图片生成",
        "dynamicToolCall": "工具调用",
    }
    label = tool_labels.get(item_type)
    if not label:
        return []
    payload = {"name": label}
    item_id = str(item.get("id") or "").strip()
    if item_id:
        payload["item_id"] = item_id
    event_type = "tool.started" if method == "item/started" else "tool.completed"
    return [(event_type, payload)]


def _sdk_final_response(method: str, document: Mapping[str, Any]) -> str:
    if method != "item/completed":
        return ""
    item = _sdk_item(document)
    if item.get("type") != "agentMessage":
        return ""
    phase = str(item.get("phase") or "")
    if phase not in {"final_answer", "finalAnswer", ""}:
        return ""
    return str(item.get("text") or "").strip()


def _sdk_turn_outcome(document: Mapping[str, Any]) -> tuple[str, str]:
    turn = document.get("turn")
    if not isinstance(turn, Mapping):
        return "", ""
    status = str(turn.get("status") or "").strip()
    error = turn.get("error")
    if isinstance(error, Mapping):
        return status, str(error.get("message") or "").strip()
    return status, str(error or "").strip()


def _redact_execution_text(text: str, environment: Mapping[str, str]) -> str:
    redacted = str(text)
    for key, value in environment.items():
        upper_key = str(key).upper()
        secret = str(value or "")
        if secret and any(marker in upper_key for marker in _SENSITIVE_ENV_MARKERS):
            redacted = redacted.replace(secret, "[已隐藏]")
    for pattern in _SENSITIVE_MESSAGE_PATTERNS:
        redacted = pattern.sub(lambda match: (match.group(1) if match.lastindex else "") + "[已隐藏]", redacted)
    return redacted


def redact_execution_text(text: Any, environment: Mapping[str, str] | None = None) -> str:
    """Redact secrets before an executor error reaches an archive or log."""
    return _redact_execution_text(str(text or ""), environment or {})


def _redact_sdk_value(value: Any, environment: Mapping[str, str]) -> Any:
    """Redact secret-looking SDK payload keys and environment values recursively."""
    if isinstance(value, Mapping):
        redacted: dict[str, Any] = {}
        for key, nested in value.items():
            key_text = str(key)
            normalized_key = key_text.upper().replace("-", "_")
            if any(marker in normalized_key for marker in _SENSITIVE_ENV_MARKERS):
                redacted[key_text] = "[已隐藏]"
            else:
                redacted[key_text] = _redact_sdk_value(nested, environment)
        return redacted
    if isinstance(value, (list, tuple)):
        return [_redact_sdk_value(item, environment) for item in value]
    if isinstance(value, str):
        return _redact_execution_text(value, environment)
    return value


class LocalCodexCliExecutor:
    """Run one Codex CLI command with bounded files, timeout and process group."""

    termination_grace_seconds = 5
    poll_interval_seconds = 0.25

    @staticmethod
    def _version(command: tuple[str, ...], workspace: Path, environment: Mapping[str, str]) -> str:
        if not command:
            return ""
        executable = shutil.which(str(command[0]))
        if not executable:
            return ""
        try:
            completed = subprocess.run(
                [executable, "--version"],
                cwd=str(workspace),
                env=dict(environment),
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
        except Exception:  # noqa: BLE001 - version probing must never block execution
            return ""
        output = (completed.stdout or completed.stderr or "").strip().splitlines()
        return _redact_execution_text(output[0], environment) if output else ""

    def execute(
        self,
        spec: ExecutionSpec,
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> ExecutionResult:
        started = time.monotonic()
        sequence = 0
        executor_version = self._version(spec.command, spec.workspace, spec.environment)

        def emit_event(event_type: str, payload: Mapping[str, Any] | None = None) -> None:
            nonlocal sequence
            event = create_execution_event(
                run_id=spec.run_id,
                sequence=sequence,
                event_type=event_type,
                payload=_redact_sdk_value(dict(payload or {}), spec.environment),
            )
            sequence += 1
            try:
                emit(event)
            except Exception:  # noqa: BLE001 - observers must not break execution
                pass

        emit_event("run.started", {"executor": "codex-cli"})
        spec.run_dir.mkdir(parents=True, exist_ok=True)
        if not spec.command:
            error = "未找到 codex 命令；请安装并登录 Codex CLI 后重试。"
            spec.stderr_path.write_text(error, encoding="utf-8")
            emit_event("run.failed", {"status": "blocked"})
            return ExecutionResult("blocked", None, time.monotonic() - started, error, "codex-cli", executor_version)

        try:
            with spec.stdout_path.open("w", encoding="utf-8") as stdout_file, spec.stderr_path.open("w", encoding="utf-8") as stderr_file:
                process = subprocess.Popen(
                    list(spec.command),
                    stdout=stdout_file,
                    stderr=stderr_file,
                    text=True,
                    start_new_session=True,
                    env=dict(spec.environment),
                )
                deadline = time.monotonic() + spec.timeout_seconds
                stdout_offset = 0
                partial_line = ""

                def drain_progress() -> None:
                    nonlocal stdout_offset, partial_line
                    try:
                        with spec.stdout_path.open("r", encoding="utf-8", errors="replace") as progress_file:
                            progress_file.seek(stdout_offset)
                            chunk = progress_file.read()
                            stdout_offset = progress_file.tell()
                    except OSError:
                        return
                    if not chunk:
                        return
                    lines = (partial_line + chunk).split("\n")
                    partial_line = lines.pop()
                    for line in lines:
                        try:
                            document = json.loads(line)
                        except (json.JSONDecodeError, TypeError):
                            continue
                        if not isinstance(document, Mapping):
                            continue
                        for event_type, payload in codex_progress_events(document, spec.environment):
                            emit_event(event_type, payload)

                while process.poll() is None:
                    drain_progress()
                    if cancelled():
                        self._terminate_process_group(process)
                        drain_progress()
                        self._preserve_partial_events(spec)
                        self._redact_persistent_logs(spec)
                        emit_event("run.cancelled")
                        return ExecutionResult("cancelled", None, time.monotonic() - started, executor="codex-cli", executor_version=executor_version)
                    if time.monotonic() >= deadline:
                        self._terminate_process_group(process)
                        drain_progress()
                        self._preserve_partial_events(spec)
                        self._redact_persistent_logs(spec)
                        emit_event("run.failed", {"status": "timed_out"})
                        return ExecutionResult("timed_out", None, time.monotonic() - started, executor="codex-cli", executor_version=executor_version)
                    time.sleep(self.poll_interval_seconds)
                drain_progress()

            stdout = spec.stdout_path.read_text(encoding="utf-8", errors="replace")
            stderr = spec.stderr_path.read_text(encoding="utf-8", errors="replace")
            spec.event_path.write_text(stdout, encoding="utf-8")
            self._redact_persistent_logs(spec)
            stdout = spec.stdout_path.read_text(encoding="utf-8", errors="replace")
            stderr = spec.stderr_path.read_text(encoding="utf-8", errors="replace")
            if cancelled():
                emit_event("run.cancelled")
                return ExecutionResult("cancelled", process.returncode, time.monotonic() - started, executor="codex-cli", executor_version=executor_version)
            if process.returncode != 0:
                combined = "\n".join(part for part in (stdout, stderr) if part).strip()
                error = _redact_execution_text(combined[-1600:] or "Codex 未返回错误详情", spec.environment)
                emit_event("run.failed", {"status": "failed", "exit_code": process.returncode})
                return ExecutionResult("failed", process.returncode, time.monotonic() - started, error, "codex-cli", executor_version)

            emit_event("run.completed", {"exit_code": process.returncode})
            return ExecutionResult("completed", process.returncode, time.monotonic() - started, executor="codex-cli", executor_version=executor_version)
        except FileNotFoundError as exc:
            error = _redact_execution_text(str(exc), spec.environment)
            spec.stderr_path.write_text(error, encoding="utf-8")
            self._redact_persistent_logs(spec)
            emit_event("run.failed", {"status": "blocked"})
            return ExecutionResult("blocked", None, time.monotonic() - started, error, "codex-cli", executor_version)
        except Exception as exc:  # noqa: BLE001
            error = _redact_execution_text(str(exc), spec.environment)
            if not spec.stderr_path.exists():
                spec.stderr_path.write_text(error, encoding="utf-8")
            self._redact_persistent_logs(spec)
            emit_event("run.failed", {"status": "failed"})
            return ExecutionResult("failed", None, time.monotonic() - started, error, "codex-cli", executor_version)

    def _terminate_process_group(self, process: Any) -> None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=self.termination_grace_seconds)
        except (OSError, subprocess.TimeoutExpired):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass

    @staticmethod
    def _preserve_partial_events(spec: ExecutionSpec) -> None:
        if spec.event_path.exists() and spec.event_path.stat().st_size > 0:
            return
        if not spec.stdout_path.exists():
            return
        stdout = spec.stdout_path.read_text(encoding="utf-8", errors="replace")
        if stdout:
            spec.event_path.write_text(stdout, encoding="utf-8")

    @staticmethod
    def _redact_persistent_logs(spec: ExecutionSpec) -> None:
        """Redact CLI-owned files in place while preserving their paths and JSONL shape."""
        for path in (spec.stdout_path, spec.stderr_path, spec.event_path):
            if not path.is_file():
                continue
            original = path.read_text(encoding="utf-8", errors="replace")
            redacted = _redact_execution_text(original, spec.environment)
            if redacted != original:
                path.write_text(redacted, encoding="utf-8")


class CodexSdkExecutor:
    """Run one ephemeral Codex SDK thread with strict pre-turn CLI fallback."""

    poll_interval_seconds = 0.25

    def __init__(
        self,
        fallback: AnalysisExecutor | None = None,
        sdk_loader: Callable[[], Any] | None = None,
    ) -> None:
        self.fallback = fallback or LocalCodexCliExecutor()
        self._sdk_loader = sdk_loader

    def _load_sdk(self) -> Any:
        if self._sdk_loader is not None:
            return self._sdk_loader()
        return importlib.import_module("openai_codex")

    def execute(
        self,
        spec: ExecutionSpec,
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> ExecutionResult:
        started = time.monotonic()
        client: Any = None
        turn: Any = None
        sdk: Any = None
        try:
            sdk = self._load_sdk()
            config_overrides = (
                ('sandbox_workspace_write.network_access=true', 'web_search="live"')
                if spec.network_access
                else ()
            )
            config = sdk.CodexConfig(
                cwd=str(spec.workspace),
                env=dict(spec.environment),
                config_overrides=config_overrides,
            )
            client = sdk.Codex(config)
            thread = client.thread_start(
                approval_mode=sdk.ApprovalMode.deny_all,
                cwd=str(spec.workspace),
                ephemeral=True,
                model=spec.model,
                sandbox=sdk.Sandbox.workspace_write,
            )
            if not spec.prompt:
                raise ValueError("Codex SDK 执行缺少 Prompt")
            # Returning a TurnHandle is the acceptance boundary. Any failure
            # after this point must remain an SDK failure to prevent duplicate
            # model execution through the CLI fallback.
            turn = thread.turn(
                spec.prompt,
                cwd=str(spec.workspace),
                model=spec.model,
                sandbox=sdk.Sandbox.workspace_write,
            )
        except Exception:  # noqa: BLE001 - pre-acceptance errors may safely fall back
            if client is not None:
                try:
                    client.close()
                except Exception:  # noqa: BLE001
                    pass
            return self.fallback.execute(spec, emit, cancelled)

        sdk_version = str(getattr(sdk, "__version__", "") or "")
        sequence = 0

        def emit_event(event_type: str, payload: Mapping[str, Any] | None = None) -> None:
            nonlocal sequence
            event = create_execution_event(
                run_id=spec.run_id,
                sequence=sequence,
                event_type=event_type,
                payload=_redact_sdk_value(dict(payload or {}), spec.environment),
            )
            sequence += 1
            try:
                emit(event)
            except Exception:  # noqa: BLE001 - observers must not break execution
                pass

        spec.run_dir.mkdir(parents=True, exist_ok=True)
        spec.stdout_path.write_text("", encoding="utf-8")
        spec.stderr_path.write_text("", encoding="utf-8")
        spec.event_path.write_text("", encoding="utf-8")
        emit_event("run.started", {"executor": "codex-sdk", "executor_version": sdk_version})

        monitor_stop = threading.Event()
        requested_outcome = {"status": ""}
        deadline = started + spec.timeout_seconds

        def monitor_interrupt() -> None:
            while not monitor_stop.wait(self.poll_interval_seconds):
                requested = "cancelled" if cancelled() else "timed_out" if time.monotonic() >= deadline else ""
                if not requested:
                    continue
                requested_outcome["status"] = requested
                try:
                    turn.interrupt()
                except Exception:  # noqa: BLE001 - the stream reports the terminal failure
                    pass
                return

        monitor = threading.Thread(
            target=monitor_interrupt,
            name=f"codex-sdk-interrupt-{spec.run_id}",
            daemon=True,
        )
        monitor.start()
        terminal_status = ""
        terminal_error = ""
        final_response = ""
        message_deltas: list[str] = []
        try:
            for notification in turn.stream():
                method = str(getattr(notification, "method", "") or "")
                document = _sdk_payload_dict(getattr(notification, "payload", None))
                raw_line = json.dumps(
                    _redact_sdk_value({"method": method, "params": document}, spec.environment),
                    ensure_ascii=False,
                    separators=(",", ":"),
                )
                with spec.event_path.open("a", encoding="utf-8") as stream:
                    stream.write(_redact_execution_text(raw_line, spec.environment) + "\n")
                for event_type, payload in sdk_progress_events(method, document, spec.environment):
                    emit_event(event_type, payload)
                    if event_type == "message.delta":
                        message_deltas.append(str(payload.get("text") or ""))
                response = _sdk_final_response(method, document)
                if response:
                    final_response = response
                if method == "turn/completed":
                    terminal_status, terminal_error = _sdk_turn_outcome(document)

            requested = requested_outcome["status"]
            if cancelled() or requested == "cancelled":
                emit_event("run.cancelled")
                return ExecutionResult(
                    "cancelled",
                    None,
                    time.monotonic() - started,
                    executor="codex-sdk",
                    executor_version=sdk_version,
                )
            if requested == "timed_out":
                emit_event("run.failed", {"status": "timed_out"})
                return ExecutionResult(
                    "timed_out",
                    None,
                    time.monotonic() - started,
                    executor="codex-sdk",
                    executor_version=sdk_version,
                )
            if terminal_status not in {"completed", ""}:
                error = _redact_execution_text(terminal_error or f"Codex SDK turn 状态异常：{terminal_status}", spec.environment)
                spec.stderr_path.write_text(error, encoding="utf-8")
                emit_event("run.failed", {"status": "failed"})
                return ExecutionResult(
                    "failed",
                    None,
                    time.monotonic() - started,
                    error,
                    "codex-sdk",
                    sdk_version,
                )
            if not terminal_status:
                raise RuntimeError("Codex SDK 未返回 turn/completed 事件")

            summary = _redact_execution_text(final_response or "".join(message_deltas).strip(), spec.environment)
            spec.stdout_path.write_text((summary + "\n") if summary else "", encoding="utf-8")
            if summary:
                (spec.run_dir / "summary.md").write_text(summary + "\n", encoding="utf-8")
            emit_event("run.completed", {"exit_code": 0})
            return ExecutionResult(
                "completed",
                0,
                time.monotonic() - started,
                executor="codex-sdk",
                executor_version=sdk_version,
            )
        except Exception as exc:  # noqa: BLE001 - accepted turns never fall back
            error = _redact_execution_text(str(exc), spec.environment)
            spec.stderr_path.write_text(error, encoding="utf-8")
            emit_event("run.failed", {"status": "failed"})
            return ExecutionResult(
                "failed",
                None,
                time.monotonic() - started,
                error,
                "codex-sdk",
                sdk_version,
            )
        finally:
            monitor_stop.set()
            monitor.join(timeout=max(self.poll_interval_seconds * 2, 0.1))
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass


class AnalysisExecutorRouter:
    """Route only explicitly allow-listed analysis types to the SDK."""

    def __init__(
        self,
        *,
        default_executor: AnalysisExecutor,
        sdk_executor: AnalysisExecutor,
        sdk_analysis_types: set[str] | frozenset[str],
    ) -> None:
        self.default_executor = default_executor
        self.sdk_executor = sdk_executor
        self.sdk_analysis_types = frozenset(
            str(value).strip() for value in sdk_analysis_types if str(value).strip()
        )

    def execute(
        self,
        spec: ExecutionSpec,
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> ExecutionResult:
        executor = self.sdk_executor if spec.analysis_type in self.sdk_analysis_types else self.default_executor
        return executor.execute(spec, emit, cancelled)


class FakeAnalysisExecutor:
    """Deterministic executor for lifecycle tests and explicit local development."""

    scenarios = frozenset({"success", "failure", "timeout", "cancelled", "missing-result", "malformed-events"})

    def __init__(self, scenario: str = "success", artifacts: Mapping[str, str] | None = None) -> None:
        normalized = str(scenario).strip().lower() or "success"
        if normalized not in self.scenarios:
            raise ValueError(f"不支持的 Fake 执行场景：{scenario}")
        self.scenario = normalized
        self.artifacts = dict(artifacts or {})

    def execute(
        self,
        spec: ExecutionSpec,
        emit: Callable[[dict[str, Any]], None],
        cancelled: Callable[[], bool],
    ) -> ExecutionResult:
        started = time.monotonic()
        sequence = 0

        def emit_event(event_type: str, payload: Mapping[str, Any] | None = None) -> None:
            nonlocal sequence
            event = create_execution_event(
                run_id=spec.run_id,
                sequence=sequence,
                event_type=event_type,
                payload=payload,
            )
            sequence += 1
            try:
                emit(event)
            except Exception:  # noqa: BLE001
                pass

        spec.run_dir.mkdir(parents=True, exist_ok=True)
        emit_event("run.started", {"executor": "fake", "scenario": self.scenario})
        scenario = "cancelled" if cancelled() else self.scenario
        raw_event = "{malformed fake event\n" if scenario == "malformed-events" else f'{{"type":"fake.{scenario}"}}\n'
        spec.stdout_path.write_text(raw_event, encoding="utf-8")
        spec.event_path.write_text(raw_event, encoding="utf-8")
        spec.stderr_path.write_text("fake failure\n" if scenario == "failure" else "", encoding="utf-8")

        if scenario in {"success", "malformed-events", "missing-result"}:
            for relative_name, content in self.artifacts.items():
                artifact_path = _resolved_child(spec.run_dir / relative_name, spec.run_dir, "artifact")
                if scenario == "missing-result" and artifact_path.name == "result.md":
                    continue
                artifact_path.parent.mkdir(parents=True, exist_ok=True)
                artifact_path.write_text(str(content), encoding="utf-8")
        if scenario in {"success", "malformed-events"} and "result.md" not in self.artifacts:
            (spec.run_dir / "result.md").write_text("# Fake analysis result\n", encoding="utf-8")

        duration = time.monotonic() - started
        if scenario == "failure":
            emit_event("run.failed", {"status": "failed", "exit_code": 1})
            return ExecutionResult("failed", 1, duration, "fake failure", "fake", "deterministic-v1")
        if scenario == "timeout":
            emit_event("run.failed", {"status": "timed_out"})
            return ExecutionResult("timed_out", None, duration, executor="fake", executor_version="deterministic-v1")
        if scenario == "cancelled":
            emit_event("run.cancelled")
            return ExecutionResult("cancelled", None, duration, executor="fake", executor_version="deterministic-v1")
        emit_event("run.completed", {"exit_code": 0})
        return ExecutionResult("completed", 0, duration, executor="fake", executor_version="deterministic-v1")
