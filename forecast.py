"""Record local filesystem usage and project when it may reach a capacity limit."""
from __future__ import annotations

import argparse
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import time

DAY = 86_400
MAX_SAMPLES = 1000
SCHEMA = """
CREATE TABLE IF NOT EXISTS usage (
  id INTEGER PRIMARY KEY,
  volume TEXT NOT NULL,
  sampled_at REAL NOT NULL,
  used_bytes INTEGER NOT NULL CHECK (used_bytes >= 0),
  total_bytes INTEGER NOT NULL CHECK (total_bytes > 0 AND used_bytes <= total_bytes)
);
CREATE INDEX IF NOT EXISTS volume_history ON usage(volume, sampled_at);
"""


def epoch_iso(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def validate_volume(name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_. -]{0,63}", name):
        raise ValueError("volume name must use 1–64 simple characters")


def record(conn, name, path):
    total, used, _available = shutil.disk_usage(path)
    now = time.time()
    with conn:
        conn.execute("INSERT INTO usage(volume,sampled_at,used_bytes,total_bytes) VALUES (?,?,?,?)",
                     (name, now, used, total))
    return {"volume": name, "sampled_at": epoch_iso(now), "used_bytes": used, "total_bytes": total,
            "used_percent": round(100 * used / total, 2)}


def forecast(samples, target_percent):
    """Project a linear trend in bytes/day; samples are (epoch, used, total)."""
    result = {"state": "insufficient_history", "samples_used": 0, "target_percent": target_percent,
              "last_sample_at": None, "last_used_percent": None, "growth_bytes_per_day": None,
              "days_from_last_sample": None}
    if not samples:
        return result
    latest_time, latest_used, capacity = samples[-1]

    # A filesystem resize invalidates the trend before the resize. Use
    # only the current contiguous fixed-capacity segment.
    relevant = []
    for sample in reversed(samples):
        if sample[2] != capacity:
            break
        relevant.append(sample)
    relevant.reverse()
    # Retain only the most recently recorded value for each timestamp.
    relevant = [(key, *value) for key, value in {
        stamp: (used, total) for stamp, used, total in relevant
    }.items()]
    result.update(samples_used=len(relevant), last_sample_at=epoch_iso(latest_time),
                  last_used_percent=round(100 * latest_used / capacity, 2))
    target_bytes = capacity * target_percent / 100
    if latest_used >= target_bytes:
        result.update(state="at_or_above_threshold", days_from_last_sample=0.0)
        return result
    if len(relevant) < 3 or latest_time - relevant[0][0] < DAY / 24:
        return result

    first_time = relevant[0][0]
    xs = [(stamp - first_time) / DAY for stamp, _, _ in relevant]
    # Center the y-axis near the latest reading to preserve precision.
    ys = [used - latest_used for _, used, _ in relevant]
    mx = sum(xs) / len(xs)
    my = sum(ys) / len(ys)
    growth = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    result["growth_bytes_per_day"] = round(growth, 2)
    if growth <= 0:
        result["state"] = "not_growing"
        return result
    result.update(state="projected", days_from_last_sample=round((target_bytes - latest_used) / growth, 2))
    return result


def report(conn, name, window_days, target):
    newest = time.time()
    oldest = newest - window_days * DAY
    samples = conn.execute(
        "SELECT sampled_at,used_bytes,total_bytes FROM usage "
        "WHERE volume=? AND sampled_at BETWEEN ? AND ? "
        "ORDER BY sampled_at DESC,id DESC LIMIT ?",
        (name, oldest, newest, MAX_SAMPLES),
    ).fetchall()
    return {"volume": name, "window_days": window_days, **forecast(list(reversed(samples)), target)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default="capacity.sqlite3", type=Path, help="local SQLite database")
    subs = p.add_subparsers(required=True, dest="command")
    collect = subs.add_parser("record", help="capture a measurement from a local directory")
    collect.add_argument("--volume", required=True, help="stable name for this volume")
    collect.add_argument("--path", required=True, type=Path, help="directory on monitored filesystem")
    show = subs.add_parser("report", help="forecast from collected history")
    show.add_argument("--volume", required=True)
    show.add_argument("--window-days", type=int, default=30)
    show.add_argument("--threshold", type=float, default=90.0)
    args = p.parse_args()
    try:
        validate_volume(args.volume)
        if args.command == "report" and not (1 <= args.window_days <= 3650 and 1 <= args.threshold <= 100):
            raise ValueError("window must be 1–3650 days; threshold must be 1–100 percent")
        if args.command == "record" and not args.path.is_dir():
            raise ValueError("record path must be an existing directory")
        with closing(sqlite3.connect(args.db)) as conn:
            conn.executescript(SCHEMA)
            if args.command == "record":
                result = record(conn, args.volume, args.path)
            else:
                result = report(conn, args.volume, args.window_days, args.threshold)
    except (ValueError, OSError, sqlite3.Error) as exc:
        print(f"Cannot complete request: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
