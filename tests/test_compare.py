import pytest

from trial_watch.compare import compare, outcome_changes, timing


def outcome(measure, time_frame="12 months", description=""):
    return {"measure": measure, "time_frame": time_frame, "description": description}


def kinds(before, after):
    return sorted(k for c in outcome_changes(before, after) for k in c["kinds"])


def test_order_case_and_spacing_are_not_changes():
    before = [outcome("Overall survival"), outcome("Adverse events")]
    after = [outcome("adverse  events."), outcome("OVERALL SURVIVAL", "12 Months")]
    assert kinds(before, after) == []


def test_replaced_outcome_is_removed_and_added():
    assert kinds([outcome("Overall survival")], [outcome("Tumor size on MRI")]) == [
        "added",
        "removed",
    ]


def test_time_frame_change():
    before, after = [outcome("Overall survival")], [outcome("Overall survival", "6 months")]
    assert kinds(before, after) == ["time_frame_changed"]


def test_threshold_symbol_is_a_change():
    before, after = [outcome("Patients with HbA1c < 7%")], [outcome("Patients with HbA1c > 7%")]
    assert kinds(before, after) == ["measure_changed"]


def test_same_measure_at_two_times_pairs_by_time():
    before = [outcome("Pain", "1 week"), outcome("Pain", "4 weeks")]
    assert kinds(before, [outcome("Pain", "4 weeks")]) == ["removed"]
    removed = outcome_changes(before, [outcome("Pain", "4 weeks")])[0]
    assert removed["before"]["time_frame"] == "1 week"


def pairs(before, after):
    return {
        (c["before"]["time_frame"], c["after"]["time_frame"])
        for c in outcome_changes(before, after)
        if c["before"] and c["after"]
    }


@pytest.mark.parametrize(
    ("short", "long"),
    [
        ("PFS", "Progression-Free Survival (PFS)"),
        ("WOTA 1", "Water Orientation Test Alyn 1 (WOTA 1) score"),
        ("Overall Survival (OS)", "Registrational Cohorts: Arms A and B: Overall Survival (OS)"),
    ],
)
def test_longer_name_with_the_same_words_is_one_outcome(short, long):
    assert kinds([outcome(short)], [outcome(long)]) == ["measure_changed"]
    assert kinds([outcome(long)], [outcome(short)]) == ["measure_changed"]


def test_short_names_pair_with_their_own_long_name():
    before = [outcome("WOTA 1", "9 months"), outcome("WOTA 2", "8 months")]
    after = [
        outcome("Water Orientation Test Alyn 2 (WOTA 2) score", "8 months"),
        outcome("Water Orientation Test Alyn 1 (WOTA 1) score", "9 months"),
    ]
    assert pairs(before, after) == {("9 months", "9 months"), ("8 months", "8 months")}


def test_renamed_outcomes_pair_by_their_numbers():
    before = [outcome(f"Number of days with logs at {n} weeks", f"{n} weeks") for n in (6, 12, 24)]
    after = [
        outcome("Average number of days with logs at weeks 1-12", "Weeks 1 - 12"),
        outcome("Average number of days with logs at weeks 1-24", "1 to 24 weeks"),
        outcome("Average number of days with logs from weeks 1-6", "Weeks 1 to 6"),
    ]
    assert pairs(before, after) == {
        ("6 weeks", "Weeks 1 to 6"),
        ("12 weeks", "Weeks 1 - 12"),
        ("24 weeks", "1 to 24 weeks"),
    }


def test_same_measure_pairs_with_the_closest_time_frame():
    before = [outcome("Pain", "1 week"), outcome("Pain", "4 weeks")]
    after = [outcome("Pain", "Week 4"), outcome("Pain", "Week 1")]
    assert pairs(before, after) == {("1 week", "Week 1"), ("4 weeks", "Week 4")}


def test_filler_words_alone_do_not_pair():
    assert kinds([outcome("Rate of the")], [outcome("Tumor size of the liver")]) == [
        "added",
        "removed",
    ]


def test_identical_duplicates_are_counted():
    assert kinds([outcome("Pain"), outcome("Pain")], [outcome("Pain")]) == ["removed"]


@pytest.mark.parametrize(
    ("start", "completion", "expected"),
    [
        ("2026-12-01", "2027-06", "after_start"),
        ("2026-12-22", "2027-06", "after_start"),
        ("2027-01-10", "2027-06", "before_start"),
        ("2027-01", "2027-06", "before_start"),
        ("2026-12", "2027-06", "unknown"),
        (None, "2027-06", "unknown"),
        ("2025-01", "2026-10", "after_primary_completion"),
        ("2025-01", "2026-12", "after_start"),
    ],
)
def test_timing(start, completion, expected):
    version = {"start_date": start, "completion_date": completion, "posted_date": "2026-12-22"}
    assert timing(version) == expected


def test_compare_ignores_other_fields():
    base = {"outcomes": [outcome("Pain")], "status": "RECRUITING"}
    assert compare(base, {**base, "status": "COMPLETED"}) is None
