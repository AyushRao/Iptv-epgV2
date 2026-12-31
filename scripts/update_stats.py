#!/usr/bin/env python3
"""Snapshot GitHub Release EPG download counts before --clobber resets them.

Zero external dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import tempfile
import urllib.request
from pathlib import Path

# Maps (release_tag, asset_name) -> stable key in docs/stats.json.
# manifest.json is intentionally excluded so only real EPG file fetches count.
TRACKED_ASSETS: dict[tuple[str, str], str] = {
    ("EpgForGo", "epg.xml.gz"): "jiotv",
    ("OpenEPG", "open-epg.xml.gz"): "open_epg_gz",
    ("OpenEPG", "open-epg.xml"): "open_epg_xml",
    ("Worldwide", "worldwide.xml.gz"): "worldwide",
    ("Epgv1", "guide.xml"): "legacy_xml",
    ("Epgv1", "guide.xml.gz"): "legacy_gz",
}

MAX_HISTORY = 60


def _parse_iso(ts: str | None) -> dt.datetime | None:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def _fmt_iso(ts: dt.datetime) -> str:
    return ts.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def empty_stats(now_utc: dt.datetime) -> dict:
    return {
        "schema_version": 1,
        "started_at_utc": _fmt_iso(now_utc),
        "updated_at_utc": _fmt_iso(now_utc),
        "total_fetches": 0,
        "totals": {k: 0 for k in TRACKED_ASSETS.values()},
        "last_snapshot": {
            k: {"updated_at": "", "count": 0} for k in TRACKED_ASSETS.values()
        },
        "history": [],
    }


def merge_release_stats(
    existing: dict | None,
    releases: list[dict],
    now_utc: dt.datetime,
) -> dict:
    """Fold current GitHub Release asset download counts into cumulative stats.

    Handles both normal --clobber cycles (updated_at changes -> add full count)
    and same-cycle reruns (updated_at unchanged -> add positive delta only).
    """
    base = existing if isinstance(existing, dict) else empty_stats(now_utc)
    totals: dict[str, int] = {
        k: int(base.get("totals", {}).get(k, 0)) for k in TRACKED_ASSETS.values()
    }
    last_snapshot: dict[str, dict] = {
        k: {
            "updated_at": str(base.get("last_snapshot", {}).get(k, {}).get("updated_at", "")),
            "count": int(base.get("last_snapshot", {}).get(k, {}).get("count", 0)),
        }
        for k in TRACKED_ASSETS.values()
    }
    history: list[dict] = list(base.get("history", []))

    started_dt = _parse_iso(base.get("started_at_utc"))
    prev_updated_dt = _parse_iso(base.get("updated_at_utc"))
    earliest_asset_dt: dt.datetime | None = None

    delta_by_feed: dict[str, int] = {}
    delta_total = 0

    for rel in releases:
        tag = str(rel.get("tag_name") or "")
        for asset in rel.get("assets") or []:
            name = str(asset.get("name") or "")
            key = TRACKED_ASSETS.get((tag, name))
            if not key:
                continue
            updated_at = str(asset.get("updated_at") or "")
            asset_dt = _parse_iso(updated_at)
            if asset_dt and (earliest_asset_dt is None or asset_dt < earliest_asset_dt):
                earliest_asset_dt = asset_dt

            count = max(0, int(asset.get("download_count") or 0))
            prev = last_snapshot[key]
            if updated_at and updated_at == prev["updated_at"]:
                delta = max(0, count - prev["count"])
            else:
                delta = count

            totals[key] += delta
            last_snapshot[key] = {"updated_at": updated_at, "count": count}
            if delta > 0:
                delta_by_feed[key] = delta_by_feed.get(key, 0) + delta
                delta_total += delta

    # On very first seed run, align started_at_utc with the live assets' creation time
    # so the initial fetch-rate window reflects actual elapsed hours.
    if existing is None and earliest_asset_dt is not None:
        started_dt = earliest_asset_dt
        elapsed_hours = max(0.5, (now_utc - earliest_asset_dt).total_seconds() / 3600.0)
    elif prev_updated_dt is not None:
        elapsed_hours = max(0.0, (now_utc - prev_updated_dt).total_seconds() / 3600.0)
    else:
        elapsed_hours = 0.0

    if delta_total > 0 or (existing is not None and elapsed_hours >= 1.0):
        history.append(
            {
                "at": _fmt_iso(now_utc),
                "elapsed_hours": round(elapsed_hours, 2),
                "delta_total": delta_total,
                "by_feed": delta_by_feed,
            }
        )
        history = history[-MAX_HISTORY:]

    return {
        "schema_version": 1,
        "started_at_utc": _fmt_iso(started_dt or now_utc),
        "updated_at_utc": _fmt_iso(now_utc),
        "total_fetches": sum(totals.values()),
        "totals": totals,
        "last_snapshot": last_snapshot,
        "history": history,
    }


def fetch_releases(repo: str, token: str | None = None) -> list[dict]:
    url = f"https://api.github.com/repos/{repo}/releases?per_page=10"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "Iptv-epgV2-stats/1.0",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def atomic_write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = (json.dumps(data, indent=2) + "\n").encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(payload)
        tmp_path = Path(tmp.name)
    os.replace(tmp_path, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Update cumulative EPG download stats.")
    parser.add_argument("--repo", default="AyushRao/Iptv-epgV2")
    parser.add_argument("--stats-path", type=Path, default=Path("docs/stats.json"))
    args = parser.parse_args(argv)

    existing: dict | None = None
    if args.stats_path.exists():
        existing = json.loads(args.stats_path.read_text(encoding="utf-8"))

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or None
    releases = fetch_releases(args.repo, token=token)
    now_utc = dt.datetime.now(dt.timezone.utc)
    updated = merge_release_stats(existing, releases, now_utc)
    atomic_write_json(args.stats_path, updated)
    print(
        f"[Stats] Updated {args.stats_path}: total_fetches={updated['total_fetches']} "
        f"totals={updated['totals']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
