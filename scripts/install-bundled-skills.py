#!/usr/bin/env python3
"""Install the audited Investment OS Skill bundle without touching user data."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path


REQUIRED_SCHEMA = "investment-os/bundled-skills-v1"
DEFAULT_TARGET = Path.home() / ".codex" / "skills"
IGNORED_NAMES = {".git", ".DS_Store", "__pycache__", ".cache", ".env", "reports"}


def ignored(_: str, names: list[str]) -> set[str]:
    return {name for name in names if name in IGNORED_NAMES or name.endswith(".pyc")}


def bundle_root() -> Path:
    return Path(__file__).resolve().parents[1]


def load_manifest(root: Path) -> dict:
    manifest_path = root / "skills" / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"无法读取 Skills 清单：{error}") from error
    if manifest.get("schema") != REQUIRED_SCHEMA or not isinstance(manifest.get("skills"), list):
        raise ValueError("Skills 清单格式不受支持")
    names = [item.get("name") for item in manifest["skills"] if isinstance(item, dict)]
    if not names or any(not isinstance(name, str) or not name for name in names) or len(names) != len(set(names)):
        raise ValueError("Skills 清单包含无效或重复名称")
    for name in names:
        skill_dir = root / "skills" / name
        if not (skill_dir / "SKILL.md").is_file():
            raise ValueError(f"清单中的 Skill 不完整：{name}")
    return manifest


def safe_target(value: str) -> Path:
    target = Path(value).expanduser().resolve()
    blocked = {Path("/").resolve(), Path.home().resolve(), bundle_root().resolve()}
    if target in blocked or target.name != "skills":
        raise ValueError("--target 必须是一个名为 skills 的专用目录，不能是系统目录、主目录或项目根目录")
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="安装 Investment OS 的内置 Skills（不包含个人数据或登录态）")
    parser.add_argument("--target", default=str(DEFAULT_TARGET), help="Codex Skills 目录，默认 ~/.codex/skills")
    parser.add_argument("--dry-run", action="store_true", help="只显示计划，不写入文件")
    parser.add_argument("--replace", action="store_true", help="明确覆盖同名已安装 Skill")
    parser.add_argument("--only", nargs="+", metavar="SKILL", help="只安装指定的一个或多个清单内 Skill")
    args = parser.parse_args()

    root = bundle_root()
    try:
        manifest = load_manifest(root)
        target = safe_target(args.target)
    except ValueError as error:
        print(f"错误：{error}", file=sys.stderr)
        return 2

    all_names = [item["name"] for item in manifest["skills"]]
    names = args.only or all_names
    unknown = sorted(set(names) - set(all_names))
    if unknown:
        print("错误：--only 包含不在清单中的 Skill：" + ", ".join(unknown), file=sys.stderr)
        return 2
    conflicts = [name for name in names if (target / name).exists()]
    if conflicts and not args.replace:
        print("发现同名 Skill，默认不会覆盖：" + ", ".join(conflicts), file=sys.stderr)
        print("如已确认要以此版本替换，请重新运行并加 --replace。", file=sys.stderr)
        return 3

    action = "将覆盖" if args.replace else "将安装"
    print(f"{action} {len(names)} 个 Skills 到 {target}")
    for name in names:
        print(f"  {'replace' if name in conflicts else 'install'}  {name}")
    if args.dry_run:
        print("dry-run：未写入任何文件。")
        return 0

    target.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".investment-os-skills-", dir=target))
    try:
        for name in names:
            shutil.copytree(root / "skills" / name, staging / name, ignore=ignored)
        for name in names:
            destination = target / name
            if destination.exists():
                shutil.rmtree(destination)
            (staging / name).replace(destination)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print("完成：没有复制工作区、报告、缓存、密钥或 Codex 登录态。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
