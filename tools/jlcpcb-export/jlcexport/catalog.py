"""The community JLCPCB Basic/Preferred parts list, downloaded and cached.

Source: CDFER/jlcpcb-parts-database (MIT), rebuilt daily from yaqwsx/jlcparts. About 1.3 MB.
Bigger sources from the same projects (not used): an in-stock SQLite (about 1 GB, adds
Extended parts) and the full jlcparts dump (about 10 GB, multi-volume zip).
"""
from __future__ import annotations

import json
import os
import ssl
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional, Tuple

from .lcsc import Entry, parse_catalog

URL = "https://cdfer.github.io/jlcpcb-parts-database/jlcpcb-components-basic-preferred.csv"
CSV_NAME = "jlcpcb-basic-preferred.csv"
META_NAME = "jlcpcb-basic-preferred.json"
_MAX_BYTES = 50_000_000


@dataclass
class CatalogResult:
    entries: List[Entry] = field(default_factory=list)
    date: str = ""  # YYYY-MM-DD (UTC) the list was last fetched or confirmed current
    warnings: List[str] = field(default_factory=list)


def _ssl_context() -> ssl.SSLContext:
    # KiCad's bundled Python on macOS has no CA store of its own; it ships certifi.
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        return ssl.create_default_context()


def _fetch(url: str, etag: str, timeout: float = 30) -> Tuple[int, bytes, str]:
    headers = {"User-Agent": "kicad-jlcpcb-export"}
    if etag:
        headers["If-None-Match"] = etag
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as r:
            return r.status, r.read(_MAX_BYTES), r.headers.get("ETag", "")
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, b"", etag
        raise


def _date(t: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(t))


def _read_cache(d: Path) -> Tuple[Optional[List[Entry]], dict]:
    try:
        meta = json.loads((d / META_NAME).read_text())
        meta = meta if isinstance(meta, dict) else {}
    except (OSError, ValueError):
        meta = {}
    try:
        return parse_catalog((d / CSV_NAME).read_text(encoding="utf-8")), meta
    except (OSError, ValueError, UnicodeDecodeError):
        return None, meta


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def load_catalog(cache_dir, fetch=_fetch, now=time.time, max_age_days: float = 7) -> CatalogResult:
    """Cached list, refreshed when older than max_age_days. Never raises for network trouble."""
    d = Path(cache_dir)
    entries, meta = _read_cache(d)
    fetched = meta.get("fetched") if isinstance(meta.get("fetched"), (int, float)) else 0.0
    if not 0 <= fetched <= now():  # inf, nan, or a clock that went backwards: treat as stale
        fetched = 0.0
    etag = meta.get("etag", "") if entries is not None and isinstance(meta.get("etag"), str) else ""
    if entries is not None and now() - fetched <= max_age_days * 86400:
        return CatalogResult(entries, _date(fetched))

    try:
        status, body, new_etag = fetch(URL, etag)
        if status == 304 and entries is not None:
            new = entries
        elif status == 200:
            new = parse_catalog(body.decode("utf-8"))
            d.mkdir(parents=True, exist_ok=True)
            _write(d / CSV_NAME, body)
        else:
            raise OSError(f"HTTP {status}")
        t = now()
        d.mkdir(parents=True, exist_ok=True)
        _write(d / META_NAME, json.dumps({"etag": new_etag or "", "fetched": t}).encode())
        return CatalogResult(new, _date(t))
    except (OSError, ValueError, UnicodeDecodeError) as e:  # URLError and ssl errors are OSErrors
        why = getattr(e, "reason", None) or e
        if entries is not None:
            when = _date(fetched) if fetched else "an unknown date"
            return CatalogResult(entries, when, [
                f"Could not refresh the JLCPCB parts list ({why}); using the copy from {when}"])
        return CatalogResult([], "", [f"Could not download the JLCPCB parts list ({why}); no LCSC suggestions"])
