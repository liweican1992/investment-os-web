#!/usr/bin/env python3
"""Export local decision-journal records into a JSON payload for the dashboard."""

from __future__ import annotations

import argparse
import csv
import json
from datetime import datetime
from pathlib import Path


def read_csv(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_json(value: str, fallback):
    try:
        return json.loads(value) if value else fallback
    except json.JSONDecodeError:
        return fallback


def parse_review(row: dict) -> dict:
    parsed = dict(row)
    for field, fallback in (
        ("benchmarks_json", {}),
        ("quotes_json", {}),
        ("holdings_json", []),
        ("watch_signals_json", []),
    ):
        parsed[field.removesuffix("_json")] = parse_json(row.get(field, ""), fallback)
        parsed.pop(field, None)
    return parsed


def main() -> None:
    parser = argparse.ArgumentParser(description="Export investment dashboard data as JSON")
    parser.add_argument("--workspace", default=".", help="Directory containing decision_journal")
    parser.add_argument("--output", default="-", help="Output path, or - for stdout")
    parser.add_argument("--review-limit", type=int, default=30)
    parser.add_argument("--decision-limit", type=int, default=100)
    args = parser.parse_args()

    workspace = Path(args.workspace).expanduser().resolve()
    journal_dir = workspace / "decision_journal"
    reviews = [parse_review(row) for row in read_csv(journal_dir / "daily_reviews.csv")]
    reviews.sort(key=lambda item: item.get("date", ""))
    decisions = read_csv(journal_dir / "decisions.csv")
    decisions.sort(key=lambda item: item.get("created_at", ""), reverse=True)
    reports = [
        {"name": path.name, "updatedAt": datetime.fromtimestamp(path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}
        for path in sorted(workspace.glob("*.md"), key=lambda item: item.stat().st_mtime, reverse=True)
    ]
    payload = {
        "generatedAt": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M %Z"),
        "workspace": str(workspace),
        "latestReview": reviews[-1] if reviews else None,
        "reviews": reviews[-args.review_limit :],
        "decisions": decisions[: args.decision_limit],
        "reports": reports,
    }
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output == "-":
        print(content)
    else:
        Path(args.output).write_text(content + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
