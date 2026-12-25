"""Append-only history: one Parquet file per capture, holding only the trials that changed."""

import hashlib
import json
import os
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

TEXT = pa.string()
OUTCOME = pa.struct([("measure", TEXT), ("time_frame", TEXT), ("description", TEXT)])
SCHEMA = pa.schema(
    [
        ("nct_id", TEXT),
        ("title", TEXT),
        ("status", TEXT),
        ("start_date", TEXT),
        ("start_date_type", TEXT),
        ("completion_date", TEXT),
        ("completion_date_type", TEXT),
        ("posted_date", TEXT),
        ("sponsor", TEXT),
        ("sponsor_class", TEXT),
        ("phases", pa.list_(TEXT)),
        ("outcomes", pa.list_(OUTCOME)),
        ("content_hash", TEXT),
        ("data_timestamp", TEXT),
    ]
)


def content_hash(trial: dict) -> str:
    """Identity of what we track. A new posting date alone is not a new version."""
    skip = {"posted_date", "content_hash", "data_timestamp"}
    tracked = {k: v for k, v in trial.items() if k not in skip}
    text = json.dumps(tracked, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


class Store:
    def __init__(self, root: Path):
        self.versions = Path(root) / "versions"

    def files(self) -> list[Path]:
        # The name starts with the registry timestamp, so name order is time order.
        return sorted(self.versions.glob("*.parquet"))

    def last_timestamp(self) -> str | None:
        """Read from the state file, so a capture with no changes still moves the clock."""
        path = self.versions.parent / "state.json"
        return json.loads(path.read_text())["data_timestamp"] if path.exists() else None

    def latest_hashes(self) -> dict[str, str]:
        latest = {}
        for path in self.files():
            table = pq.read_table(path, columns=["nct_id", "content_hash"])
            latest.update(
                zip(table["nct_id"].to_pylist(), table["content_hash"].to_pylist(), strict=True)
            )
        return latest

    def append(self, trials: list[dict], timestamp: str) -> int:
        known = self.latest_hashes()
        rows = []
        for trial in trials:
            digest = content_hash(trial)
            if known.get(trial["nct_id"]) != digest:
                rows.append({**trial, "content_hash": digest, "data_timestamp": timestamp})
        self.versions.mkdir(parents=True, exist_ok=True)
        if rows:
            rows.sort(key=lambda r: r["nct_id"])
            target = self.versions / f"{timestamp.replace(':', '')}.parquet"
            if target.exists():
                raise FileExistsError(f"{target} already exists; history is append-only")
            partial = target.with_suffix(".partial")
            pq.write_table(
                pa.Table.from_pylist(rows, schema=SCHEMA),
                partial,
                compression="zstd",
                compression_level=19,
            )
            os.replace(partial, target)
        # Last on purpose: if we stop before this line, the next run repeats the same window.
        state = self.versions.parent / "state.json"
        partial = state.with_suffix(".partial")
        partial.write_text(json.dumps({"data_timestamp": timestamp}) + "\n")
        os.replace(partial, state)
        return len(rows)

    def version_pairs(self):
        """Yield (previous, current) for every trial with more than one saved version."""
        files = self.files()
        repeated: set[str] = set()
        for path in files[1:]:
            repeated.update(pq.read_table(path, columns=["nct_id"])["nct_id"].to_pylist())
        previous: dict[str, dict] = {}
        for path in files:
            table = pq.read_table(path, filters=[("nct_id", "in", repeated)]) if repeated else None
            for row in table.to_pylist() if table else []:
                if row["nct_id"] in previous:
                    yield previous[row["nct_id"]], row
                previous[row["nct_id"]] = row
