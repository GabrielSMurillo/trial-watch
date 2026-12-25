"""Describe how the primary outcomes differ between two versions of one trial.

These rules say what changed in the text. They do not say if the change matters or why it was made.
"""

import re
import unicodedata
from difflib import SequenceMatcher

SIMILAR = 0.6


def normalize(text: str) -> str:
    """Ignore case, spacing and a final period. Keep symbols: '<' and '>=' carry meaning."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    return re.sub(r"\s+", " ", text).strip().rstrip(".").strip()


def _key(outcome: dict, *fields: str) -> tuple[str, ...]:
    return tuple(normalize(outcome[f]) for f in fields)


def _similarity(a: dict, b: dict) -> float:
    return SequenceMatcher(
        None, normalize(a["measure"]), normalize(b["measure"]), autojunk=False
    ).ratio()


def _pair(before: list[dict], after: list[dict]):
    """Match outcomes from the strictest rule to the loosest, so order never matters."""
    old, new, pairs = list(before), list(after), []
    for fields in (
        ("measure", "time_frame", "description"),
        ("measure", "time_frame"),
        ("measure",),
    ):
        for a in list(old):
            match = next((b for b in new if _key(a, *fields) == _key(b, *fields)), None)
            if match is not None:
                pairs.append((a, match))
                old.remove(a)
                new.remove(match)
    scored = sorted(
        ((_similarity(a, b), i, j) for i, a in enumerate(old) for j, b in enumerate(new)),
        key=lambda s: (-s[0], s[1], s[2]),
    )
    used_old, used_new = set(), set()
    for score, i, j in scored:
        if score >= SIMILAR and i not in used_old and j not in used_new:
            pairs.append((old[i], new[j]))
            used_old.add(i)
            used_new.add(j)
    removed = [a for i, a in enumerate(old) if i not in used_old]
    added = [b for j, b in enumerate(new) if j not in used_new]
    return pairs, removed, added


def outcome_changes(before: list[dict], after: list[dict]) -> list[dict]:
    pairs, removed, added = _pair(before, after)
    changes = []
    for a, b in pairs:
        kinds = [
            f"{field}_changed"
            for field in ("measure", "time_frame", "description")
            if _key(a, field) != _key(b, field)
        ]
        if kinds:
            changes.append({"kinds": kinds, "before": a, "after": b})
    changes += [{"kinds": ["removed"], "before": a, "after": None} for a in removed]
    changes += [{"kinds": ["added"], "before": None, "after": b} for b in added]
    return changes


def _reached(event: str | None, posted: str | None) -> bool | None:
    """Had the event happened when the change was posted? None when the dates cannot tell."""
    if not event or not posted:
        return None
    size = min(len(event), len(posted))
    if event[:size] == posted[:size] and len(event) < len(posted):
        return None  # The registry gives only the month, and it is the same month.
    return event[:size] <= posted[:size]


def timing(version: dict) -> str:
    started = _reached(version["start_date"], version["posted_date"])
    if started is None:
        return "unknown"
    if not started:
        return "before_start"
    completed = _reached(version["completion_date"], version["posted_date"])
    return "after_primary_completion" if completed else "after_start"


def compare(previous: dict, current: dict) -> dict | None:
    changes = outcome_changes(previous["outcomes"], current["outcomes"])
    if not changes:
        return None
    return {
        "nct_id": current["nct_id"],
        "title": current["title"],
        "sponsor": current["sponsor"],
        "sponsor_class": current["sponsor_class"],
        "phases": current["phases"],
        "status": current["status"],
        "posted_date": current["posted_date"],
        "previous_posted_date": previous["posted_date"],
        "timing": timing(current),
        "changes": changes,
        "url": f"https://clinicaltrials.gov/study/{current['nct_id']}",
    }
