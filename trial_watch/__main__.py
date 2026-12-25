import argparse
import json
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

import httpx

from trial_watch.compare import compare
from trial_watch.registry import IncompleteCapture, data_timestamp, fetch
from trial_watch.store import Store

# Ask again for the last days: the append step drops what we already have.
OVERLAP = timedelta(days=3)


def capture(store: Store, client: httpx.Client) -> str:
    timestamp = data_timestamp(client)
    last = store.last_timestamp()
    if last == timestamp:
        return f"No new registry data since {timestamp}."
    since = (date.fromisoformat(last[:10]) - OVERLAP).isoformat() if last else None
    trials = fetch(client, since)
    if data_timestamp(client) != timestamp:
        raise IncompleteCapture("the registry published new data during the capture; run it again")
    saved = store.append(trials, timestamp)
    return f"Read {len(trials):,} trials, saved {saved:,} new versions ({timestamp})."


def changes(store: Store, output: Path) -> str:
    found = [c for before, after in store.version_pairs() if (c := compare(before, after))]
    found.sort(key=lambda c: (c["posted_date"] or "", c["nct_id"]), reverse=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(found, indent=1, ensure_ascii=False) + "\n")
    timings = dict(Counter(c["timing"] for c in found))
    return f"{len(found):,} trials changed a primary outcome {timings}. Saved to {output}."


def main() -> None:
    parser = argparse.ArgumentParser(prog="trial_watch")
    parser.add_argument("command", choices=["capture", "changes"])
    parser.add_argument("--data", type=Path, default=Path("data"))
    parser.add_argument("--output", type=Path, default=Path("build/changes.json"))
    args = parser.parse_args()
    store = Store(args.data)
    if args.command == "changes":
        print(changes(store, args.output))
        return
    with httpx.Client(timeout=60) as client:
        print(capture(store, client))


if __name__ == "__main__":
    main()
