#!/usr/bin/env python3
"""Append-only daily close snapshots and decision follow-up scoring."""

import argparse
import csv
import fcntl
import json
import os
import sys
import tempfile
from datetime import datetime
from decimal import Decimal, InvalidOperation


# Decision data belongs to the user workspace, never to the installed Skill.
# A custom workspace can supply INVESTMENT_OS_DECISION_JOURNAL; the default
# remains an independent local data directory for direct Skill use.
BASE_DIR = os.environ.get(
    "INVESTMENT_OS_DECISION_JOURNAL",
    os.path.join(os.path.expanduser("~"), "Documents", "InvestmentOS", "decision-journal"),
)
CSV_PATH = os.path.join(BASE_DIR, "daily_reviews.csv")
LOCK_PATH = os.path.join(BASE_DIR, ".daily_reviews.lock")
DECISIONS_PATH = os.path.join(BASE_DIR, "decisions.csv")
FIELDS = [
    "date",
    "captured_at",
    "market_regime",
    "equity_market_value",
    "equity_weight_pct",
    "estimated_day_pnl",
    "benchmarks_json",
    "quotes_json",
    "holdings_json",
    "watch_signals_json",
    "decision_ids",
    "action_summary",
    "source",
]


def ensure_file():
    os.makedirs(BASE_DIR, exist_ok=True)
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as handle:
            csv.DictWriter(handle, fieldnames=FIELDS).writeheader()


def read_rows():
    ensure_file()
    with open(CSV_PATH, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def write_rows(rows):
    fd, temporary = tempfile.mkstemp(prefix="daily_reviews.", suffix=".csv", dir=BASE_DIR, text=True)
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})
    os.replace(temporary, CSV_PATH)


def with_lock(callback):
    os.makedirs(BASE_DIR, exist_ok=True)
    with open(LOCK_PATH, "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return callback()
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def parse_json(value, label, expected_type):
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(f"{label} is not valid JSON: {error.msg}") from error
    if not isinstance(parsed, expected_type):
        name = expected_type.__name__
        raise ValueError(f"{label} must be a JSON {name}")
    return parsed


def parse_decimal(value, label):
    try:
        return Decimal(str(value))
    except InvalidOperation as error:
        raise ValueError(f"{label} must be numeric") from error


def quote_close(quotes, symbol):
    quote = quotes.get(symbol)
    if isinstance(quote, dict):
        value = quote.get("close")
    else:
        value = quote
    if value is None:
        return None
    try:
        return Decimal(str(value))
    except InvalidOperation:
        return None


def validate_quotes(quotes):
    if not quotes:
        raise ValueError("quotes_json cannot be empty")
    invalid = [symbol for symbol in quotes if quote_close(quotes, symbol) is None]
    if invalid:
        raise ValueError("quotes_json requires a numeric close for: " + ", ".join(invalid))


def cmd_append(args):
    try:
        parse_decimal(args.equity_market_value, "equity_market_value")
        parse_decimal(args.equity_weight_pct, "equity_weight_pct")
        parse_decimal(args.estimated_day_pnl, "estimated_day_pnl")
        benchmarks = parse_json(args.benchmarks_json, "benchmarks_json", dict)
        quotes = parse_json(args.quotes_json, "quotes_json", dict)
        holdings = parse_json(args.holdings_json, "holdings_json", list)
        watch_signals = parse_json(args.watch_signals_json, "watch_signals_json", list)
        validate_quotes(quotes)
    except ValueError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    def locked_append():
        rows = read_rows()
        existing = next((row for row in rows if row.get("date") == args.date), None)
        if existing:
            return existing, False
        row = {
            "date": args.date,
            "captured_at": args.captured_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "market_regime": args.market_regime,
            "equity_market_value": str(parse_decimal(args.equity_market_value, "equity_market_value")),
            "equity_weight_pct": str(parse_decimal(args.equity_weight_pct, "equity_weight_pct")),
            "estimated_day_pnl": str(parse_decimal(args.estimated_day_pnl, "estimated_day_pnl")),
            "benchmarks_json": json.dumps(benchmarks, ensure_ascii=False, sort_keys=True),
            "quotes_json": json.dumps(quotes, ensure_ascii=False, sort_keys=True),
            "holdings_json": json.dumps(holdings, ensure_ascii=False),
            "watch_signals_json": json.dumps(watch_signals, ensure_ascii=False),
            "decision_ids": args.decision_ids,
            "action_summary": args.action_summary,
            "source": args.source,
        }
        rows.append(row)
        write_rows(rows)
        return row, True

    row, created = with_lock(locked_append)
    if created:
        print(f"Appended daily review {row['date']} @ {row['captured_at']}")
    else:
        print(f"Daily review already exists for {row['date']}; kept the original close snapshot.")


def cmd_list(args):
    rows = read_rows()
    if args.from_date:
        rows = [row for row in rows if row.get("date", "") >= args.from_date]
    if args.to_date:
        rows = [row for row in rows if row.get("date", "") <= args.to_date]
    rows = rows[-args.limit :]
    if not rows:
        print("No daily reviews found.")
        return
    print("| date | equity market value | equity weight | day pnl | regime | action summary |")
    print("|---|---:|---:|---:|---|---|")
    for row in rows:
        summary = row.get("action_summary", "").replace("|", "/")
        print(
            f"| {row['date']} | {row['equity_market_value']} | {row['equity_weight_pct']}% | "
            f"{row['estimated_day_pnl']} | {row['market_regime']} | {summary} |"
        )


def cmd_summary(args):
    rows = read_rows()
    if args.from_date:
        rows = [row for row in rows if row.get("date", "") >= args.from_date]
    if args.to_date:
        rows = [row for row in rows if row.get("date", "") <= args.to_date]
    if not rows:
        print("No daily reviews found.")
        return
    rows.sort(key=lambda row: row["date"])
    first, latest = rows[0], rows[-1]
    first_value = parse_decimal(first["equity_market_value"], "equity_market_value")
    latest_value = parse_decimal(latest["equity_market_value"], "equity_market_value")
    total_return = (latest_value / first_value - 1) * 100 if first_value else Decimal("0")
    print(f"Snapshot coverage: {first['date']} to {latest['date']} ({len(rows)} trading-day snapshots)")
    print(f"Equity market value: {first_value:.2f} -> {latest_value:.2f} ({total_return:+.2f}%)")
    print(f"Latest regime: {latest['market_regime']}")
    if len(rows) > 1:
        previous = rows[-2]
        previous_value = parse_decimal(previous["equity_market_value"], "equity_market_value")
        change = (latest_value / previous_value - 1) * 100 if previous_value else Decimal("0")
        print(f"Latest close-to-close equity change: {change:+.2f}%")
    print("Note: this is mark-to-market tracking, not realised P&L. Confirmed trades or cash flows must be separately recorded in the holdings file.")


def read_decisions():
    if not os.path.exists(DECISIONS_PATH):
        return []
    with open(DECISIONS_PATH, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def cmd_decision_score(args):
    try:
        horizons = sorted({int(value.strip()) for value in args.horizons.split(",") if value.strip()})
    except ValueError:
        print("Error: horizons must look like 1,3,5", file=sys.stderr)
        return 2
    if not horizons or min(horizons) < 1:
        print("Error: horizons must be positive trading-day counts", file=sys.stderr)
        return 2

    reviews = sorted(read_rows(), key=lambda row: row["date"])
    decisions = read_decisions()
    if not reviews or not decisions:
        print("Need both daily_reviews.csv and decisions.csv before scoring.")
        return

    print("| id | symbol | action | horizon | decision price | close date | close | price change |")
    print("|---:|---|---|---:|---:|---|---:|---:|")
    emitted = 0
    for decision in decisions:
        if args.status and decision.get("review_status") != args.status:
            continue
        decision_date = (decision.get("created_at") or "")[:10]
        # A trading-day horizon is meaningful only when the decision was
        # anchored by a close snapshot on its own date. Older decisions that
        # predate this log remain available for manual review, but must not be
        # relabelled as "1d" merely because the first snapshot arrived later.
        anchored = any(row.get("date") == decision_date for row in reviews)
        if not anchored:
            continue
        followups = [row for row in reviews if row.get("date", "") > decision_date]
        try:
            decision_price = Decimal(decision["price"])
        except (InvalidOperation, KeyError):
            continue
        for horizon in horizons:
            if len(followups) < horizon:
                continue
            review = followups[horizon - 1]
            try:
                quotes = json.loads(review["quotes_json"])
            except json.JSONDecodeError:
                continue
            close = quote_close(quotes, decision.get("symbol", ""))
            if close is None or not decision_price:
                continue
            price_change = (close / decision_price - 1) * 100
            print(
                f"| {decision['id']} | {decision['symbol']} | {decision['action']} | {horizon}d | "
                f"{decision_price:.2f} | {review['date']} | {close:.2f} | {price_change:+.2f}% |"
            )
            emitted += 1
    if not emitted:
        print("No decision has enough subsequent daily close snapshots yet.")
    print("Price change is evidence, not an automatic verdict: wait/no-chase decisions require manual discipline review.")


def build_parser():
    parser = argparse.ArgumentParser(description="Append-only A-share close snapshots and decision scoring")
    sub = parser.add_subparsers(dest="command", required=True)

    append = sub.add_parser("append", help="Append one final close snapshot; one row per trading date")
    append.add_argument("--date", required=True)
    append.add_argument("--captured-at", default="")
    append.add_argument("--market-regime", required=True)
    append.add_argument("--equity-market-value", required=True)
    append.add_argument("--equity-weight-pct", required=True)
    append.add_argument("--estimated-day-pnl", required=True)
    append.add_argument("--benchmarks-json", required=True)
    append.add_argument("--quotes-json", required=True)
    append.add_argument("--holdings-json", required=True)
    append.add_argument("--watch-signals-json", required=True)
    append.add_argument("--decision-ids", default="")
    append.add_argument("--action-summary", required=True)
    append.add_argument("--source", default="a-share-portfolio-close-review")
    append.set_defaults(func=cmd_append)

    list_cmd = sub.add_parser("list", help="List daily close snapshots")
    list_cmd.add_argument("--from-date", default="")
    list_cmd.add_argument("--to-date", default="")
    list_cmd.add_argument("--limit", type=int, default=20)
    list_cmd.set_defaults(func=cmd_list)

    summary = sub.add_parser("summary", help="Summarise mark-to-market snapshots")
    summary.add_argument("--from-date", default="")
    summary.add_argument("--to-date", default="")
    summary.set_defaults(func=cmd_summary)

    score = sub.add_parser("decision-score", help="Show 1/3/5 trading-day price outcomes for recorded decisions")
    score.add_argument("--horizons", default="1,3,5")
    score.add_argument("--status", default="")
    score.set_defaults(func=cmd_decision_score)
    return parser


def main():
    args = build_parser().parse_args()
    result = args.func(args)
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
