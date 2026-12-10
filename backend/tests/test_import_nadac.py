"""Finding the current NADAC file in the CMS catalogue.

There is no undated "latest" URL. CMS names each weekly file by its
publication date and moves the catalogue entry, so the URL has to be
discovered. The first version of this importer constructed a plausible alias
instead and 404'd on its first run, which is the whole reason these exist.

All fixtures, no network: these pin the shape-handling, which is the part
that breaks quietly when a catalogue is restructured.
"""

import pytest

from app.import_nadac import (
    DATASET_TITLE,
    discover_latest_url,
    pick_csv_url,
    pick_dataset,
    search_results,
)


def _result(title: str, identifier: str) -> dict:
    return {"title": title, "identifier": identifier}


def test_results_come_back_as_a_dict_or_a_list():
    """DKAN returns `results` keyed by identifier; other versions return a list."""
    as_dict = {"results": {"abc": _result("NADAC 2026", "abc")}}
    as_list = {"results": [_result("NADAC 2026", "abc")]}
    assert search_results(as_dict) == search_results(as_list)
    assert search_results({}) == []
    assert search_results({"results": None}) == []


def test_the_dataset_is_chosen_by_title_not_by_position():
    """The search also returns the comparison file and every other year.

    Taking result zero imports whichever dataset the relevance ranking
    happened to float to the top, which could be 2019.
    """
    results = [
        _result("NADAC Comparison", "wrong-1"),
        _result(f"{DATASET_TITLE} 2024", "wrong-2"),
        _result(f"{DATASET_TITLE} 2026", "right"),
        _result("Some unrelated pricing file 2026", "wrong-3"),
    ]
    assert pick_dataset(results, 2026) == "right"


def test_no_dataset_for_that_year_returns_none_rather_than_a_near_miss():
    results = [_result(f"{DATASET_TITLE} 2024", "old")]
    assert pick_dataset(results, 2026) is None


def test_the_csv_distribution_is_picked_out_of_the_distribution_list():
    dataset = {
        "distribution": [
            {"data": {"mediaType": "application/pdf",
                      "downloadURL": "https://example.gov/methodology.pdf"}},
            {"data": {"mediaType": "text/csv",
                      "downloadURL": "https://download.medicaid.gov/data/nadac-09-23-2026.csv"}},
        ]
    }
    assert pick_csv_url(dataset) == "https://download.medicaid.gov/data/nadac-09-23-2026.csv"


def test_a_distribution_without_the_data_wrapper_still_resolves():
    """The metastore nests distributions under `data`; some responses don't."""
    dataset = {"distribution": [
        {"mediaType": "text/csv", "downloadURL": "https://example.gov/nadac.csv"}
    ]}
    assert pick_csv_url(dataset) == "https://example.gov/nadac.csv"


def test_a_csv_is_recognised_by_extension_when_the_media_type_is_missing():
    dataset = {"distribution": [{"data": {"downloadURL": "https://example.gov/nadac.csv"}}]}
    assert pick_csv_url(dataset) == "https://example.gov/nadac.csv"


def test_no_csv_distribution_returns_none():
    dataset = {"distribution": [{"data": {"mediaType": "application/pdf",
                                          "downloadURL": "https://example.gov/x.pdf"}}]}
    assert pick_csv_url(dataset) is None
    assert pick_csv_url({}) is None


def test_discovery_falls_back_to_last_year(monkeypatch):
    """In early January the new year's dataset may not be published yet.

    Importing last year's final week beats importing nothing, and every row
    carries its effective date, so the screen still says which week it shows.
    """
    calls = []

    def fake_get_json(url, params=None, timeout=60.0):
        calls.append((url, params))
        if "search" in url:
            year = params["fulltext"].split()[-1]
            if year == "2027":
                return {"results": {}}
            return {"results": {"id-2026": _result(f"{DATASET_TITLE} 2026", "id-2026")}}
        return {"distribution": [
            {"data": {"mediaType": "text/csv",
                      "downloadURL": "https://download.medicaid.gov/data/nadac-12-30-2026.csv"}}
        ]}

    monkeypatch.setattr("app.import_nadac.get_json", fake_get_json)
    url = discover_latest_url(2027)
    assert url.endswith("nadac-12-30-2026.csv")
    assert any("2027" in (p or {}).get("fulltext", "") for _, p in calls), "tried this year first"


def test_discovery_raises_with_a_usable_message_when_nothing_matches(monkeypatch):
    """A restructured catalogue must not look like a drug with no price."""
    monkeypatch.setattr(
        "app.import_nadac.get_json", lambda url, params=None, timeout=60.0: {"results": {}}
    )
    with pytest.raises(LookupError, match="pass --file"):
        discover_latest_url(2026)
