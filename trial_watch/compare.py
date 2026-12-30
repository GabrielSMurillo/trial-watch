"""Describe how the primary outcomes differ between two versions of one trial.

These rules say what changed in the text. They do not say if the change matters or why it was made.
"""

import re
import unicodedata
from difflib import SequenceMatcher

SIMILAR = 0.6
NUMBERS_WEIGHT = 0.2
FILLER = {"a", "an", "and", "at", "by", "for", "from", "in", "of", "on", "or", "the", "to", "with"}


def normalize(text: str) -> str:
    """Ignore case, spacing and a final period. Keep symbols: '<' and '>=' carry meaning."""
    text = unicodedata.normalize("NFKC", text or "").casefold()
    return re.sub(r"\s+", " ", text).strip().rstrip(".").strip()


def _key(outcome: dict, *fields: str) -> tuple[str, ...]:
    return tuple(normalize(outcome[f]) for f in fields)


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", normalize(text))) - FILLER


def _numbers(outcome: dict) -> set[str]:
    return set(re.findall(r"\d+", normalize(f"{outcome['measure']} {outcome['time_frame']}")))


def _score(a: dict, b: dict) -> tuple[bool, float] | None:
    """How well two outcomes fit as one, or None when their names are too different to pair.

    A short name whose words all appear in the longer one also fits: 'PFS' and
    'Progression-Free Survival (PFS)'. Shared numbers help to tell '6 weeks' from '12 weeks'.
    """
    old, new = normalize(a["measure"]), normalize(b["measure"])
    similarity = SequenceMatcher(None, old, new, autojunk=False).ratio()
    words = sorted((_words(old), _words(new)), key=len)
    if similarity < SIMILAR and not (words[0] and words[0] <= words[1]):
        return None
    numbers_a, numbers_b = _numbers(a), _numbers(b)
    union = numbers_a | numbers_b
    shared = len(numbers_a & numbers_b) / len(union) if union else 1.0
    return old == new, similarity + NUMBERS_WEIGHT * shared


def _pair(before: list[dict], after: list[dict]):
    """Match outcomes from the strictest rule to the loosest, so order never matters."""
    old, new, pairs = list(before), list(after), []
    for fields in (("measure", "time_frame", "description"), ("measure", "time_frame")):
        for a in list(old):
            match = next((b for b in new if _key(a, *fields) == _key(b, *fields)), None)
            if match is not None:
                pairs.append((a, match))
                old.remove(a)
                new.remove(match)
    scored = [
        (score, i, j)
        for i, a in enumerate(old)
        for j, b in enumerate(new)
        if (score := _score(a, b)) is not None
    ]
    scored.sort(key=lambda s: (not s[0][0], -s[0][1], s[1], s[2]))
    used_old, used_new = set(), set()
    for _, i, j in scored:
        if i not in used_old and j not in used_new:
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
