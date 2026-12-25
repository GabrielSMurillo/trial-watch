import json

import httpx
import pytest

from trial_watch import registry
from trial_watch.__main__ import capture, changes
from trial_watch.registry import IncompleteCapture
from trial_watch.store import Store


def study(nct, measure="Overall survival", posted="2026-12-01", status="RECRUITING"):
    return {
        "protocolSection": {
            "identificationModule": {"nctId": nct, "briefTitle": f"Trial {nct}"},
            "statusModule": {
                "overallStatus": status,
                "startDateStruct": {"date": "2026-01-05", "type": "ACTUAL"},
                "primaryCompletionDateStruct": {"date": "2027-06"},
                "lastUpdatePostDateStruct": {"date": posted},
            },
            "outcomesModule": {"primaryOutcomes": [{"measure": measure, "timeFrame": "1 year"}]},
        }
    }


class FakeRegistry:
    """Serves one study per page, like a very small API v2."""

    def __init__(self, studies, stamps, total=None, failures=0):
        self.studies, self.stamps, self.total = studies, list(stamps), total
        self.failures, self.queries = failures, []

    def __call__(self, request):
        if self.failures:
            self.failures -= 1
            return httpx.Response(503)
        if request.url.path.endswith("/version"):
            stamp = self.stamps.pop(0) if len(self.stamps) > 1 else self.stamps[0]
            return httpx.Response(200, json={"dataTimestamp": stamp})
        self.queries.append(request.url.params["filter.advanced"])
        index = int(request.url.params.get("pageToken", 0))
        body = {"studies": self.studies[index : index + 1]}
        if index == 0:
            body["totalCount"] = len(self.studies) if self.total is None else self.total
        if index + 1 < len(self.studies):
            body["nextPageToken"] = str(index + 1)
        return httpx.Response(200, json=body)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(registry.time, "sleep", lambda _: None)


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "data")


def run(store, fake):
    with httpx.Client(transport=httpx.MockTransport(fake)) as client:
        return capture(store, client)


DAY1, DAY2, DAY3 = "2026-12-01T10:00:00", "2026-12-08T10:00:00", "2026-12-09T10:00:00"


def test_baseline_then_change(store, tmp_path):
    first = FakeRegistry([study("NCT1"), study("NCT2")], [DAY1])
    run(store, first)
    assert "LastUpdatePostDate" not in first.queries[0]

    second = FakeRegistry(
        [study("NCT1", "Tumor size on MRI", "2026-12-08"), study("NCT2", posted="2026-12-08")],
        [DAY2],
    )
    # NCT2 only has a new posting date, so it is not a new version.
    assert "saved 1 new versions" in run(store, second)
    assert "LastUpdatePostDate]RANGE[2026-11-28,MAX]" in second.queries[0]

    output = tmp_path / "changes.json"
    changes(store, output)
    [found] = json.loads(output.read_text())
    assert (found["nct_id"], found["timing"]) == ("NCT1", "after_start")
    assert found["changes"][0]["before"]["measure"] == "Overall survival"


def test_same_registry_data_is_not_read_twice(store):
    run(store, FakeRegistry([study("NCT1")], [DAY1]))
    again = FakeRegistry([study("NCT1")], [DAY1])
    assert "No new registry data" in run(store, again)
    assert again.queries == []


def test_clock_moves_when_nothing_changed(store):
    run(store, FakeRegistry([study("NCT1")], [DAY1]))
    run(store, FakeRegistry([study("NCT1")], [DAY2]))
    assert store.last_timestamp() == DAY2
    assert len(store.files()) == 1


def test_three_versions_compare_with_the_one_before(store):
    for day, measure in ((DAY1, "A"), (DAY2, "B"), (DAY3, "A")):
        run(store, FakeRegistry([study("NCT1", measure)], [day]))
    pairs = [
        (a["outcomes"][0]["measure"], b["outcomes"][0]["measure"]) for a, b in store.version_pairs()
    ]
    assert pairs == [("A", "B"), ("B", "A")]


@pytest.mark.parametrize(
    "fake",
    [
        FakeRegistry([study("NCT1")], [DAY1], total=2),
        FakeRegistry([study("NCT1")], [DAY1, DAY2]),
        FakeRegistry([study("NCT1")], [DAY1], failures=99),
    ],
    ids=["missing trials", "registry changed meanwhile", "registry down"],
)
def test_incomplete_capture_saves_nothing(store, fake):
    with pytest.raises(IncompleteCapture):
        run(store, fake)
    assert store.files() == []
    assert store.last_timestamp() is None


def test_short_outage_is_retried(store):
    assert "saved 1" in run(store, FakeRegistry([study("NCT1")], [DAY1], failures=2))
