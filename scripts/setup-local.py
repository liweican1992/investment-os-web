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


def configure_openbb(workspace: Path, python_path: Path, port: int = 6900) -> None:
    config_path = workspace / "workspace.yaml"
    document = read_json(config_path, {"format": "investment-os/workspace-v1"})
    services = document.get("services") if isinstance(document.get("services"), dict) else {}
    services["openbb"] = {
        "python": str(python_path.resolve()),
        "cwd": str(python_path.resolve().parent.parent),
        "port": port,
        "managed_by": "investment-os/setup-local.py",
    }
    document["services"] = services
    write_json(config_path, document)


def create_openbb_runtime(runtime: Path, base_python: str, dry_run: bool = False) -> Path:
    python_path = venv_python(runtime)
    if python_path.is_file():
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
    codex = shutil.which("codex")
    return {
        "app_root": str(APP_ROOT),
        "python": sys.version.split()[0],
        "workspace": str(workspace),
        "workspace_initialized": paths["config"].is_file(),
        "codex_cli_found": bool(codex),
        "port_8766_available": port_available(8766),
        "openbb": {key: openbb.get(key) for key in ("state", "runtime_ready", "api_running", "runtime_error")},
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Install and diagnose a private local Investment OS workspace")
    parser.add_argument("--workspace", type=Path, default=Path.home() / "Documents" / "InvestmentOS")
    parser.add_argument("--skills-target", type=Path, default=Path.home() / ".codex" / "skills")
    parser.add_argument("--with-openbb", action="store_true", help="install OpenBB in this checkout's .runtime directory")
    parser.add_argument("--openbb-python", default="", help="compatible Python 3.10+ used to create the OpenBB venv")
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
        base_python = find_openbb_python(args.openbb_python)
        if not base_python:
            print("OpenBB requires Python 3.10+; install one (for example python3.11) and rerun with --openbb-python.", file=sys.stderr)
            return 2
        runtime = APP_ROOT / ".runtime" / "openbb"
        python_path = create_openbb_runtime(runtime, base_python, args.dry_run)
        if args.dry_run:
            print(f"[dry-run] configure OpenBB runtime for workspace: {python_path}")
        else:
            configure_openbb(workspace, python_path)
            print(f"OpenBB ready: {python_path}")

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
