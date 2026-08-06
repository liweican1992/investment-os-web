#!/usr/bin/env python3
"""Set up a private local Investment OS runtime from a checked-out repository.

This script never copies portfolios, reports, API keys or Codex credentials.
OpenBB is optional and is installed into ``.runtime/openbb`` under this app
checkout, leaving the user's normal Python environment untouched.
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import shutil
import socket
import subprocess
import sys
from pathlib import Path
from typing import Any


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
OPENBB_PACKAGES = ("openbb", "openbb-platform-api", "uvicorn")


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_json(path: Path, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return fallback
    return value if isinstance(value, dict) else fallback


def venv_python(runtime: Path) -> Path:
    return runtime / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def compatible_python(executable: str) -> bool:
    try:
        result = subprocess.run([executable, "-c", "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')"], capture_output=True, text=True, timeout=5, check=False)
        major, minor = (int(part) for part in result.stdout.strip().split("."))
        return (major, minor) >= (3, 10)
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def find_openbb_python(explicit: str = "") -> str | None:
    candidates = [explicit] if explicit else []
    candidates.extend([sys.executable, *(shutil.which(name) or "" for name in ("python3.12", "python3.11", "python3.10", "python3"))])
    seen: set[str] = set()
    for candidate in candidates:
        if candidate and candidate not in seen and compatible_python(candidate):
            seen.add(candidate)
            return candidate
    return None


def executable_path(value: str) -> Path | None:
    """Resolve either an absolute Python path or a command on PATH."""
    if not value:
        return None
    candidate = Path(value).expanduser()
    if candidate.is_file():
        return candidate.parent.resolve() / candidate.name
    located = shutil.which(value)
    if not located:
        return None
    located_path = Path(located).expanduser()
    return located_path.parent.resolve() / located_path.name


def openbb_runtime_check(executable: str | Path) -> tuple[bool, str]:
    """Validate the SDK and API import without changing the candidate runtime."""
    python_path = executable_path(str(executable))
    if not python_path or not os.access(python_path, os.X_OK):
        return False, "Python executable does not exist or is not executable"
    try:
        result = subprocess.run(
            [str(python_path), "-c", "from importlib.util import find_spec; assert find_spec('openbb') and find_spec('openbb_platform_api')"],
            capture_output=True,
            text=True,
            timeout=8,
            check=False,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, str(exc)
    if result.returncode == 0:
        return True, ""
    return False, (result.stderr or result.stdout or "OpenBB SDK/API import failed").strip()[-500:]


def configured_openbb_python(workspace: Path) -> str:
    document = read_json(workspace / "workspace.yaml", {})
    services = document.get("services") if isinstance(document, dict) else {}
    openbb = services.get("openbb") if isinstance(services, dict) else {}
    return str(openbb.get("python") or "") if isinstance(openbb, dict) else ""


def running_openbb_python_candidates() -> list[str]:
    """Infer a runtime from a locally running OpenBB API, if one exists.

    This avoids scanning a user's home directory.  A process command only becomes
    a candidate and is still import-validated before setup writes configuration.
    """
    try:
        result = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=3, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    candidates: list[str] = []
    for line in result.stdout.splitlines():
        pid, _, command = line.strip().partition(" ")
        if not pid.isdigit() or "openbb_platform_api" not in command:
            continue
        try:
            executable = subprocess.run(["ps", "-p", pid, "-o", "comm="], capture_output=True, text=True, timeout=3, check=False).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            continue
        if executable:
            candidates.append(executable)
    return candidates


def openbb_runtime_candidates(workspace: Path, explicit: str = "") -> list[tuple[str, str]]:
    """Return conservative local OpenBB candidates, ordered by user intent."""
    candidates: list[tuple[str, str]] = []
    if explicit:
        candidates.append(("--openbb-python", explicit))
    if os.environ.get("INVESTMENT_OS_OPENBB_PYTHON"):
        candidates.append(("INVESTMENT_OS_OPENBB_PYTHON", os.environ["INVESTMENT_OS_OPENBB_PYTHON"]))
    if configured := configured_openbb_python(workspace):
        candidates.append(("workspace.yaml", configured))
    managed = venv_python(APP_ROOT / ".runtime" / "openbb")
    candidates.append(("app-managed runtime", str(managed)))
    if active_venv := os.environ.get("VIRTUAL_ENV"):
        candidates.append(("active virtual environment", str(venv_python(Path(active_venv)))))
    candidates.extend(("running OpenBB API", candidate) for candidate in running_openbb_python_candidates())
    if openbb_cli := shutil.which("openbb"):
        try:
            first_line = Path(openbb_cli).read_text(encoding="utf-8", errors="ignore").splitlines()[0]
            if first_line.startswith("#!"):
                interpreter = shlex.split(first_line[2:])
                if interpreter and Path(interpreter[0]).name != "env":
                    candidates.append(("openbb command", interpreter[0]))
        except (OSError, IndexError, ValueError):
            pass
    candidates.extend(("current/system Python", candidate) for candidate in (sys.executable, *(shutil.which(name) or "" for name in ("python3.12", "python3.11", "python3.10", "python3"))))
    return candidates


def find_existing_openbb_runtime(workspace: Path, explicit: str = "") -> dict[str, str] | None:
    """Find a verified local runtime.  Discovery never installs or modifies it."""
    seen: set[str] = set()
    for source, candidate in openbb_runtime_candidates(workspace, explicit):
        python_path = executable_path(candidate)
        identity = str(python_path) if python_path else candidate
        if not candidate or identity in seen:
            continue
        seen.add(identity)
        ready, _ = openbb_runtime_check(candidate)
        if ready and python_path:
            return {"python": str(python_path), "source": source}
    return None


def is_app_managed_openbb_runtime(python_path: Path) -> bool:
    try:
        python_path.resolve().relative_to((APP_ROOT / ".runtime" / "openbb").resolve())
        return True
    except ValueError:
        return False


def configure_openbb(workspace: Path, python_path: Path, port: int = 6900, *, managed: bool = True, detected_from: str = "") -> None:
    config_path = workspace / "workspace.yaml"
    document = read_json(config_path, {"format": "investment-os/workspace-v1"})
    services = document.get("services") if isinstance(document.get("services"), dict) else {}
    # Keep the virtual-environment entry point instead of resolving its Python
    # symlink to the base interpreter.  Resolving that symlink silently drops
    # the venv's site-packages and makes a correctly installed OpenBB runtime
    # look unavailable to the web service.
    expanded_python = python_path.expanduser()
    configured_python = expanded_python.parent.resolve() / expanded_python.name
    service = {
        "python": str(configured_python),
        "cwd": str(configured_python.parent.parent),
        "port": port,
        "managed": managed,
    }
    if managed:
        service["managed_by"] = "investment-os/setup-local.py"
    elif detected_from:
        service["detected_from"] = detected_from
    services["openbb"] = service
    document["services"] = services
    write_json(config_path, document)


def create_openbb_runtime(runtime: Path, base_python: str, dry_run: bool = False) -> Path:
    python_path = venv_python(runtime)
    if python_path.is_file():
        ready, _ = openbb_runtime_check(python_path)
        if ready:
            return python_path
        if dry_run:
            print(f"[dry-run] repair OpenBB packages in: {runtime}")
            print(f"[dry-run] install: {' '.join(OPENBB_PACKAGES)}")
            return python_path
        environment = {**os.environ, "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
        subprocess.run([str(python_path), "-m", "pip", "install", "--upgrade", "pip", *OPENBB_PACKAGES], check=True, env=environment)
        return python_path
    if dry_run:
        print(f"[dry-run] create OpenBB runtime: {runtime}")
        print(f"[dry-run] install: {' '.join(OPENBB_PACKAGES)}")
        return python_path
    subprocess.run([base_python, "-m", "venv", str(runtime)], check=True)
    environment = {**os.environ, "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    subprocess.run([str(python_path), "-m", "pip", "install", "--upgrade", "pip", *OPENBB_PACKAGES], check=True, env=environment)
    return python_path


def install_skills(target: Path, replace: bool, dry_run: bool) -> None:
    command = [sys.executable, str(APP_ROOT / "scripts" / "install-bundled-skills.py"), "--target", str(target)]
    if replace:
        command.append("--replace")
    if dry_run:
        command.append("--dry-run")
    subprocess.run(command, check=True)


def port_available(port: int) -> bool:
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind(("127.0.0.1", port))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def doctor(workspace: Path) -> dict[str, Any]:
    import server

    paths = server.workspace_paths(workspace)
    openbb = server.openbb_status(paths, refresh=True) if paths["config"].is_file() else {"state": "not-configured"}
    detected_runtime = find_existing_openbb_runtime(workspace)
    codex = shutil.which("codex")
    return {
        "app_root": str(APP_ROOT),
        "python": sys.version.split()[0],
        "workspace": str(workspace),
        "workspace_initialized": paths["config"].is_file(),
        "codex_cli_found": bool(codex),
        "port_8766_available": port_available(8766),
        "openbb": {key: openbb.get(key) for key in ("state", "runtime_ready", "api_running", "runtime_error")},
        "openbb_runtime_detected": bool(detected_runtime),
        "openbb_runtime_source": detected_runtime.get("source") if detected_runtime else None,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Install and diagnose a private local Investment OS workspace")
    parser.add_argument("--workspace", type=Path, default=Path.home() / "Documents" / "InvestmentOS")
    parser.add_argument("--skills-target", type=Path, default=Path.home() / ".codex" / "skills")
    parser.add_argument("--with-openbb", action="store_true", help="reuse a verified local OpenBB runtime, or install one in this checkout")
    parser.add_argument("--openbb-python", default="", help="existing OpenBB Python to reuse, or compatible Python 3.10+ used to create a managed runtime")
    parser.add_argument("--force-managed-openbb", action="store_true", help="skip discovery and use this checkout's managed .runtime/openbb environment")
    parser.add_argument("--replace-skills", action="store_true", help="explicitly replace same-name bundled Skills")
    parser.add_argument("--skip-skills", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--doctor", action="store_true", help="only print local readiness; do not create or change anything")
    parser.add_argument("--serve", action="store_true", help="start the web server after successful setup")
    args = parser.parse_args()
    workspace = args.workspace.expanduser().resolve()
    skills_target = args.skills_target.expanduser().resolve()

    if args.doctor:
        print(json.dumps(doctor(workspace), ensure_ascii=False, indent=2))
        return 0
    if args.dry_run:
        print(f"[dry-run] initialize workspace: {workspace}")
    else:
        import server
        server.ensure_workspace(workspace)
        print(f"workspace ready: {workspace}")

    if not args.skip_skills:
        install_skills(skills_target, args.replace_skills, args.dry_run)

    if args.with_openbb:
        runtime = APP_ROOT / ".runtime" / "openbb"
        existing = None if args.force_managed_openbb else find_existing_openbb_runtime(workspace, args.openbb_python)
        if existing:
            python_path = Path(existing["python"])
            managed = is_app_managed_openbb_runtime(python_path)
            if args.dry_run:
                print(f"[dry-run] reuse verified OpenBB runtime ({existing['source']}): {python_path}")
            else:
                configure_openbb(workspace, python_path, managed=managed, detected_from=existing["source"])
                print(f"OpenBB reused ({existing['source']}): {python_path}")
        else:
            base_python = find_openbb_python(args.openbb_python)
            if not base_python:
                print("No verified local OpenBB runtime was found. OpenBB requires Python 3.10+ to create one; install Python 3.10/3.11 and rerun with --openbb-python.", file=sys.stderr)
                return 2
            python_path = create_openbb_runtime(runtime, base_python, args.dry_run)
            managed = True
            if args.dry_run:
                print(f"[dry-run] configure app-managed OpenBB runtime for workspace: {python_path}")
            else:
                configure_openbb(workspace, python_path, managed=managed)
                print(f"OpenBB installed in app-managed runtime: {python_path}")

    readiness = doctor(workspace)
    print(json.dumps(readiness, ensure_ascii=False, indent=2))
    if not readiness["codex_cli_found"]:
        print("Note: install and log in to Codex CLI before running research tasks.", file=sys.stderr)
    if args.serve:
        if not readiness["port_8766_available"]:
            print("Port 8766 is already in use; stop the existing service or choose another port manually.", file=sys.stderr)
            return 3
        return subprocess.call([sys.executable, str(APP_ROOT / "server.py"), "--workspace", str(workspace)])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
