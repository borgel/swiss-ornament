import json
from pathlib import Path

import pytest

from jlcexport.catalog import CSV_NAME, META_NAME, URL, load_catalog

SAMPLE = (Path(__file__).parent / "fixtures" / "basic-preferred-sample.csv").read_bytes()
DAY = 86400.0
T0 = 1_795_000_000.0  # 2026-11-18


class Fetch:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, url, etag):
        self.calls.append((url, etag))
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def seed(d: Path, fetched: float, body: bytes = SAMPLE, etag: str = '"v1"'):
    d.mkdir(parents=True, exist_ok=True)
    (d / CSV_NAME).write_bytes(body)
    (d / META_NAME).write_text(json.dumps({"etag": etag, "fetched": fetched}))


def test_first_use_downloads_and_caches(tmp_path):
    fetch = Fetch((200, SAMPLE, '"v1"'))
    res = load_catalog(tmp_path / "c", fetch=fetch, now=lambda: T0)
    assert fetch.calls == [(URL, "")]
    assert len(res.entries) == 8 and not res.warnings and res.date == "2026-11-18"
    assert (tmp_path / "c" / CSV_NAME).read_bytes() == SAMPLE
    assert json.loads((tmp_path / "c" / META_NAME).read_text()) == {"etag": '"v1"', "fetched": T0}


def test_fresh_cache_is_not_refetched(tmp_path):
    seed(tmp_path, T0)
    fetch = Fetch()
    res = load_catalog(tmp_path, fetch=fetch, now=lambda: T0 + 6 * DAY)
    assert not fetch.calls and len(res.entries) == 8 and res.date == "2026-11-18"


def test_stale_cache_revalidates_with_etag(tmp_path):
    seed(tmp_path, T0)
    fetch = Fetch((304, b"", '"v1"'))
    res = load_catalog(tmp_path, fetch=fetch, now=lambda: T0 + 8 * DAY)
    assert fetch.calls == [(URL, '"v1"')] and len(res.entries) == 8 and not res.warnings
    assert json.loads((tmp_path / META_NAME).read_text())["fetched"] == T0 + 8 * DAY
    assert res.date == "2026-11-26"


def test_stale_cache_and_failed_refresh_uses_old_copy(tmp_path):
    seed(tmp_path, T0)
    res = load_catalog(tmp_path, fetch=Fetch(OSError("offline")), now=lambda: T0 + 8 * DAY)
    assert len(res.entries) == 8 and res.date == "2026-11-18"
    assert any("could not refresh" in w.lower() and "offline" in w for w in res.warnings)


def test_no_cache_and_failed_download(tmp_path):
    res = load_catalog(tmp_path, fetch=Fetch(OSError("offline")), now=lambda: T0)
    assert res.entries == [] and res.warnings and "offline" in res.warnings[0]
    assert not (tmp_path / CSV_NAME).exists()


def test_corrupt_cache_is_refetched(tmp_path):
    seed(tmp_path, T0, body=b"garbage\n")
    fetch = Fetch((200, SAMPLE, '"v2"'))
    res = load_catalog(tmp_path, fetch=fetch, now=lambda: T0 + DAY)
    assert fetch.calls == [(URL, "")] and len(res.entries) == 8


def test_bad_download_keeps_previous_file(tmp_path):
    seed(tmp_path, T0)
    res = load_catalog(tmp_path, fetch=Fetch((200, b"<html>oops</html>", '"x"')), now=lambda: T0 + 8 * DAY)
    assert len(res.entries) == 8 and res.warnings
    assert (tmp_path / CSV_NAME).read_bytes() == SAMPLE


@pytest.mark.parametrize("fetched", [float("inf"), 1e30, T0 + 30 * DAY])
def test_impossible_fetch_time_counts_as_stale(tmp_path, fetched):
    seed(tmp_path, fetched)
    fetch = Fetch((304, b"", '"v1"'))
    res = load_catalog(tmp_path, fetch=fetch, now=lambda: T0)
    assert fetch.calls and len(res.entries) == 8 and res.date == "2026-11-18"


def test_impossible_fetch_time_and_failed_refresh(tmp_path):
    seed(tmp_path, float("inf"))
    res = load_catalog(tmp_path, fetch=Fetch(OSError("offline")), now=lambda: T0)
    assert len(res.entries) == 8 and res.warnings


def test_corrupt_cache_and_failed_download(tmp_path):
    seed(tmp_path, T0, body=b"garbage\n")
    res = load_catalog(tmp_path, fetch=Fetch(OSError("offline")), now=lambda: T0)
    assert res.entries == [] and res.warnings
