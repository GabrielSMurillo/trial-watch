"""Read trials from the public ClinicalTrials.gov API v2."""

import time

import httpx

API = "https://clinicaltrials.gov/api/v2"
# One fixed rule: trials still running, or that finished recently enough to still be edited.
SCOPE = "AREA[StudyType]INTERVENTIONAL AND AREA[PrimaryCompletionDate]RANGE[2024-01-01,MAX]"
FIELDS = (
    "NCTId,BriefTitle,OverallStatus,StartDate,PrimaryCompletionDate,LastUpdatePostDate,"
    "LeadSponsorName,LeadSponsorClass,Phase,PrimaryOutcome"
)
RETRY_STATUS = {429, 500, 502, 503, 504}


class IncompleteCapture(RuntimeError):
    """The registry did not return a complete, consistent answer. Nothing may be saved."""


def _get(client: httpx.Client, path: str, params: dict | None = None, attempts: int = 5) -> dict:
    for attempt in range(attempts):
        try:
            response = client.get(f"{API}/{path}", params=params)
            if response.status_code not in RETRY_STATUS:
                response.raise_for_status()
                return response.json()
            problem = f"HTTP {response.status_code}"
        except httpx.TransportError as error:
            problem = repr(error)
        if attempt < attempts - 1:
            time.sleep(2**attempt)
    raise IncompleteCapture(f"{path} failed {attempts} times, last problem: {problem}")


def data_timestamp(client: httpx.Client) -> str:
    return _get(client, "version")["dataTimestamp"]


def parse(study: dict) -> dict:
    section = study["protocolSection"]
    status = section.get("statusModule", {})
    sponsor = section.get("sponsorCollaboratorsModule", {}).get("leadSponsor", {})
    start = status.get("startDateStruct", {})
    completion = status.get("primaryCompletionDateStruct", {})
    outcomes = section.get("outcomesModule", {}).get("primaryOutcomes", [])
    return {
        "nct_id": section["identificationModule"]["nctId"],
        "title": section["identificationModule"].get("briefTitle"),
        "status": status.get("overallStatus"),
        "start_date": start.get("date"),
        "start_date_type": start.get("type"),
        "completion_date": completion.get("date"),
        "completion_date_type": completion.get("type"),
        "posted_date": status.get("lastUpdatePostDateStruct", {}).get("date"),
        "sponsor": sponsor.get("name"),
        "sponsor_class": sponsor.get("class"),
        "phases": section.get("designModule", {}).get("phases", []),
        "outcomes": [
            {
                "measure": o.get("measure", ""),
                "time_frame": o.get("timeFrame", ""),
                "description": o.get("description", ""),
            }
            for o in outcomes
        ],
    }


def fetch(
    client: httpx.Client, since: str | None = None, page_size: int = 1000, pause: float = 0.2
) -> list[dict]:
    """Every trial in scope, or only those updated on or after `since` (YYYY-MM-DD)."""
    query = SCOPE
    if since:
        query += f" AND AREA[LastUpdatePostDate]RANGE[{since},MAX]"
    params = {
        "filter.advanced": query,
        "fields": FIELDS,
        "pageSize": page_size,
        "countTotal": "true",
    }
    trials: dict[str, dict] = {}
    total = None
    while True:
        page = _get(client, "studies", params)
        if total is None:
            total = page["totalCount"]
        for study in page["studies"]:
            trial = parse(study)
            trials[trial["nct_id"]] = trial
        if not page.get("nextPageToken"):
            break
        params["pageToken"] = page["nextPageToken"]
        time.sleep(pause)
    if len(trials) != total:
        raise IncompleteCapture(f"expected {total} trials, received {len(trials)}")
    return list(trials.values())
