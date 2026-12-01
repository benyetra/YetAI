"""One resilient NFL schedule loader. `nfl_data_py.import_schedules` reads habitatring.com,
which is down (404, seen 2026-12-01); nflverse publishes the same games table as a release
parquet. Try the library first, then the release file; every attempt has a timeout and the
log says which source served."""

from __future__ import annotations

import io
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Iterable

import pandas as pd

logger = logging.getLogger(__name__)

SCHEDULES_URL = "https://github.com/nflverse/nflverse-data/releases/download/schedules/games.parquet"


def _with_timeout(fn, timeout: float):
    # ponytail: a hung library call is abandoned, not killed (its thread keeps running).
    pool = ThreadPoolExecutor(max_workers=1)
    try:
        return pool.submit(fn).result(timeout=timeout)
    finally:
        pool.shutdown(wait=False)


def _fetch_release_bytes(timeout: float) -> bytes:
    import urllib.request

    with urllib.request.urlopen(SCHEDULES_URL, timeout=timeout) as resp:  # noqa: S310
        return resp.read()


def load_schedules(seasons: Iterable[int], timeout: float = 20):
    """Schedule DataFrame for `seasons` (same columns as import_schedules), or None when
    every source is down. A library result is returned as-is, even if empty."""
    wanted = [int(s) for s in seasons]
    try:
        import nfl_data_py as nfl

        frame = _with_timeout(lambda: nfl.import_schedules(wanted), timeout)
        logger.info("schedules: served by nfl_data_py")
        return frame
    except Exception as exc:
        logger.warning(
            "schedules: nfl_data_py failed (%s); trying nflverse release", exc
        )
    try:
        raw = _with_timeout(lambda: _fetch_release_bytes(timeout), timeout + 5)
        frame = pd.read_parquet(io.BytesIO(raw))
        logger.info("schedules: served by nflverse release games.parquet")
        return frame[frame["season"].isin(wanted)].reset_index(drop=True)
    except Exception as exc:
        logger.error("schedules: nflverse release failed too (%s)", exc)
        return None


def load_schedules_or_raise(seasons: Iterable[int], timeout: float = 20):
    """For callers that used to let import_schedules raise."""
    frame = load_schedules(seasons, timeout)
    if frame is None:
        raise RuntimeError("NFL schedule unavailable from every source")
    return frame
