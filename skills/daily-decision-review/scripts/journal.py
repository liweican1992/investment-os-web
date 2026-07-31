#!/usr/bin/env python3
import argparse
import csv
import fcntl
import os
import sys
import tempfile
from datetime import datetime
from urllib.request import Request, urlopen


# Decision data belongs to the user workspace, never to the installed Skill.
# A custom workspace can supply INVESTMENT_OS_DECISION_JOURNAL; the default
# remains an independent local data directory for direct Skill use.
BASE_DIR = os.environ.get(
    "INVESTMENT_OS_DECISION_JOURNAL",
    os.path.join(os.path.expanduser("~"), "Documents", "InvestmentOS", "decision-journal"),
)
CSV_PATH = os.path.join(BASE_DIR, "decisions.csv")
LOCK_PATH = os.path.join(BASE_DIR, ".decisions.lock")
FIELDS = [
    "id",
    "created_at",
    "symbol",
    "name",
    "market",
    "price",
    "action",
    "position",
    "buy_zone",
    "add_zone",
    "stop_rule",
    "thesis",
    "horizon",
    "source_thread",
    "review_status",
    "notes",
]


def ensure_file():
    os.makedirs(BASE_DIR, exist_ok=True)
    if not os.path.exists(CSV_PATH):
        with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()


def read_rows():
    ensure_file()
    with open(CSV_PATH, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_rows(rows):
    ensure_file()
    fd, tmp_path = tempfile.mkstemp(prefix="decisions.", suffix=".csv", dir=BASE_DIR, text=True)
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})
    os.replace(tmp_path, CSV_PATH)


def with_lock(fn):
    os.makedirs(BASE_DIR, exist_ok=True)
    with open(LOCK_PATH, "w", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            return fn()
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def next_id(rows):
    ids = []
    for row in rows:
        try:
            ids.append(int(row.get("id", 0)))
        except ValueError:
            pass
    return str(max(ids, default=0) + 1)


def cmd_add(args):
    def locked_add():
        rows = read_rows()
        row = {
            "id": next_id(rows),
            "created_at": args.created_at or datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "symbol": args.symbol,
            "name": args.name,
            "market": args.market,
            "price": args.price,
            "action": args.action,
            "position": args.position,
            "buy_zone": args.buy_zone,
            "add_zone": args.add_zone,
            "stop_rule": args.stop_rule,
            "thesis": args.thesis,
            "horizon": args.horizon,
            "source_thread": args.source_thread,
            "review_status": "open",
            "notes": args.notes,
        }
        rows.append(row)
        write_rows(rows)
        return row

    row = with_lock(locked_add)
    print(f"Added decision #{row['id']}: {row['name']} {row['symbol']} {row['action']} @ {row['price']}")


def cmd_list(args):
    rows = read_rows()
    if args.symbol:
        rows = [r for r in rows if r.get("symbol") == args.symbol]
    if args.status:
        rows = [r for r in rows if r.get("review_status") == args.status]
    rows = rows[-args.limit :]
    if not rows:
        print("No records found.")
        return
    for r in rows:
        print(
            f"#{r['id']} {r['created_at']} {r['symbol']} {r['name']} "
            f"{r['action']} price={r['price']} pos={r['position']} "
            f"buy={r['buy_zone']} stop={r['stop_rule']} status={r['review_status']}"
        )
        if args.verbose:
            print(f"  thesis: {r['thesis']}")
            if r.get("notes"):
                print(f"  notes: {r['notes']}")


def cmd_due(args):
    rows = [r for r in read_rows() if r.get("review_status") == "open"]
    if args.symbol:
        rows = [r for r in rows if r.get("symbol") == args.symbol]
    if not rows:
        print("No open decisions.")
        return
    print("| id | created_at | symbol | name | action | price | horizon | thesis |")
    print("|---:|---|---|---|---|---:|---|---|")
    for r in rows:
        thesis = (r.get("thesis") or "").replace("|", "/")
        print(
            f"| {r['id']} | {r['created_at']} | {r['symbol']} | {r['name']} | "
            f"{r['action']} | {r['price']} | {r['horizon']} | {thesis} |"
        )


def _sina_code(symbol, market="A"):
    symbol = symbol.strip()
    if market != "A":
        return None
    if symbol.startswith(("6", "5", "9")):
        return "sh" + symbol
    if symbol.startswith(("0", "3", "2", "1")):
        return "sz" + symbol
    if symbol.startswith(("4", "8")):
        return "bj" + symbol
    return None


def _fetch_a_quote(symbol):
    code = _sina_code(symbol)
    if not code:
        return None
    url = "https://hq.sinajs.cn/list=" + code
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://finance.sina.com.cn/"})
    with urlopen(req, timeout=10) as resp:
        raw = resp.read()
    try:
        text = raw.decode("gbk")
    except UnicodeDecodeError:
        text = raw.decode("utf-8")
    start = text.find('"')
    end = text.rfind('"')
    if start < 0 or end <= start:
        return None
    fields = text[start + 1:end].split(",")
    if len(fields) < 32 or not fields[0]:
        return None
    try:
        price = float(fields[3])
        prev_close = float(fields[2])
        high = float(fields[4])
        low = float(fields[5])
        amount = float(fields[9])
        pct = (price / prev_close - 1) * 100 if prev_close else 0.0
    except ValueError:
        return None
    return {
        "name": fields[0],
        "price": price,
        "prev_close": prev_close,
        "change_pct": pct,
        "high": high,
        "low": low,
        "amount_yi": amount / 100000000,
        "date": fields[30] if len(fields) > 30 else "",
        "time": fields[31] if len(fields) > 31 else "",
    }


def cmd_check(args):
    rows = [r for r in read_rows() if r.get("review_status") == "open"]
    if args.symbol:
        rows = [r for r in rows if r.get("symbol") == args.symbol]
    if not rows:
        print("No open decisions.")
        return
    print("| id | created_at | symbol | name | action | decision_price | current_price | return | today | thesis |")
    print("|---:|---|---|---|---|---:|---:|---:|---:|---|")
    cache = {}
    for r in rows:
        symbol = r.get("symbol", "")
        if symbol not in cache:
            cache[symbol] = _fetch_a_quote(symbol)
        q = cache[symbol]
        thesis = (r.get("thesis") or "").replace("|", "/")
        if not q:
            print(
                f"| {r['id']} | {r['created_at']} | {symbol} | {r['name']} | "
                f"{r['action']} | {r['price']} | NA | NA | NA | {thesis} |"
            )
            continue
        try:
            decision_price = float(r.get("price", ""))
            ret = (q["price"] / decision_price - 1) * 100
            ret_s = f"{ret:+.2f}%"
        except ValueError:
            ret_s = "NA"
        print(
            f"| {r['id']} | {r['created_at']} | {symbol} | {r['name']} | "
            f"{r['action']} | {r['price']} | {q['price']:.2f} | {ret_s} | "
            f"{q['change_pct']:+.2f}% | {thesis} |"
        )


def cmd_update(args):
    def locked_update():
        rows = read_rows()
        found = False
        for row in rows:
            if row.get("id") == args.id:
                found = True
                if args.status:
                    row["review_status"] = args.status
                if args.notes:
                    existing = row.get("notes", "")
                    row["notes"] = (existing + " | " if existing else "") + args.notes
                break
        if not found:
            return False
        write_rows(rows)
        return True

    if not with_lock(locked_update):
        print(f"No record with id={args.id}", file=sys.stderr)
        return 1
    print(f"Updated decision #{args.id}")
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Cross-stock trading decision journal")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Add a decision record")
    add.add_argument("--symbol", required=True)
    add.add_argument("--name", required=True)
    add.add_argument("--market", default="A")
    add.add_argument("--price", required=True)
    add.add_argument("--action", required=True, help="buy_watch/wait/no_chase/add/reduce/sell")
    add.add_argument("--position", default="")
    add.add_argument("--buy-zone", default="")
    add.add_argument("--add-zone", default="")
    add.add_argument("--stop-rule", default="")
    add.add_argument("--thesis", default="")
    add.add_argument("--horizon", default="1d,3d,5d")
    add.add_argument("--source-thread", default="")
    add.add_argument("--created-at", default="")
    add.add_argument("--notes", default="")
    add.set_defaults(func=cmd_add)

    list_cmd = sub.add_parser("list", help="List records")
    list_cmd.add_argument("--symbol", default="")
    list_cmd.add_argument("--status", default="")
    list_cmd.add_argument("--limit", type=int, default=20)
    list_cmd.add_argument("--verbose", action="store_true")
    list_cmd.set_defaults(func=cmd_list)

    due = sub.add_parser("due", help="Show open records for review")
    due.add_argument("--symbol", default="")
    due.set_defaults(func=cmd_due)

    check = sub.add_parser("check", help="Fetch current quotes and show open decision performance")
    check.add_argument("--symbol", default="")
    check.set_defaults(func=cmd_check)

    update = sub.add_parser("update", help="Update review status or notes")
    update.add_argument("--id", required=True)
    update.add_argument("--status", choices=["open", "validated", "invalidated", "mixed", "closed"], default="")
    update.add_argument("--notes", default="")
    update.set_defaults(func=cmd_update)

    return parser


def main():
    parser = build_parser()
    args = parser.parse_args()
    result = args.func(args)
    if isinstance(result, int):
        return result
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
