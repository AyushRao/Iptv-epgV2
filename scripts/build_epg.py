#!/usr/bin/env python3
"""Build fresh XMLTV EPG files for JioTV Go (numeric IDs) and Open-EPG (India).

Zero external dependencies — uses only the Python standard library.

Outputs (written atomically to --out-dir, default: ./dist):
  - epg.xml.gz        JioTV Go EPG with numeric channel IDs (e.g. "144")
  - open-epg.xml.gz   Open-EPG India EPG (compressed)
  - open-epg.xml      Open-EPG India EPG (uncompressed)
  - manifest.json     Build metadata, counts, date ranges, and SHA-256 digests

JioTV strategy (--jiotv-mode auto):
  1. Attempt the direct JioTV Go API endpoints (v3.1 channels + v1.3 EPG).
     Respects optional JIO_PROXY env var (useful when running with an Indian proxy).
  2. If geo-blocked (HTTP 450) or unreachable, automatically fall back to merging:
     - epgshare01 IN1 (JioTV 4-day feed), remapped to numeric JioTV channel IDs
       using jiodata.json, iptv-org's jiotv.com.channels.xml, and mitthu786/tvepg
     - mitthu786/tvepg JioTV EPG (adds missing channels & catch-up IDs)
"""

from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from xml.sax.saxutils import escape, quoteattr

# --- Upstream endpoints -------------------------------------------------------

# Matches JioTV-Go/jiotv_go internal/constants/urls/urls.go
JIO_CHANNELS_URL = (
    "https://jiotv.data.cdn.jio.com/apis/v3.1/getMobileChannelList/get/"
    "?os=android&devicetype=phone&usertype=tvYR7NSNn7rymo3F"
)
JIO_EPG_URL = (
    "https://jiotv.data.cdn.jio.com/apis/v1.3/getepg/get"
    "?offset={offset}&channel_id={channel_id}"
)
JIO_POSTER_BASE = "https://jiotv.catchup.cdn.jio.com/dare_images/shows"
JIO_USER_AGENT = "okhttp/4.12.0"

# Fallback / ID-mapping sources (accessible globally, including GitHub Actions)
EPGSHARE_IN1_URL = "https://epgshare01.online/epgshare01/epg_ripper_IN1.xml.gz"
MITTHU_JIO_EPG_URL = (
    "https://raw.githubusercontent.com/mitthu786/tvepg/main/jiotv/epg.xml.gz"
)
MITTHU_JIO_DATA_URL = (
    "https://raw.githubusercontent.com/mitthu786/tvepg/main/jiotv/jiodata.json"
)
IPTV_ORG_JIO_URL = (
    "https://raw.githubusercontent.com/iptv-org/epg/master/sites/jiotv.com/"
    "jiotv.com.channels.xml"
)

# Open-EPG India feed
OPEN_EPG_INDIA_URL = "https://www.open-epg.com/files/india.xml.gz"

# Curated Worldwide EPG feeds (28 regions across 6 continents, TV-stick friendly).
# Uses epgshare01 US2 (~6.4 MB) instead of Open-EPG US (~43.7 MB / 21k local feeds).
WORLDWIDE_FEEDS: list[tuple[str, str]] = [
    ("US", "https://epgshare01.online/epgshare01/epg_ripper_US2.xml.gz"),
    ("US Sports", "https://epgshare01.online/epgshare01/epg_ripper_US_SPORTS1.xml.gz"),
    ("CA", "https://www.open-epg.com/files/canada.xml.gz"),
    ("UK", "https://www.open-epg.com/files/unitedkingdom.xml.gz"),
    ("IE", "https://www.open-epg.com/files/ireland.xml.gz"),
    ("DE", "https://www.open-epg.com/files/germany.xml.gz"),
    ("FR", "https://www.open-epg.com/files/france.xml.gz"),
    ("ES", "https://www.open-epg.com/files/spain.xml.gz"),
    ("IT", "https://www.open-epg.com/files/italy.xml.gz"),
    ("NL", "https://www.open-epg.com/files/netherlands.xml.gz"),
    ("PT", "https://www.open-epg.com/files/portugal.xml.gz"),
    ("TR", "https://www.open-epg.com/files/turkey.xml.gz"),
    ("IN", "https://www.open-epg.com/files/india.xml.gz"),
    ("PK", "https://www.open-epg.com/files/pakistan.xml.gz"),
    ("AE", "https://www.open-epg.com/files/uae.xml.gz"),
    ("SA", "https://www.open-epg.com/files/saudiarabia.xml.gz"),
    ("QA", "https://www.open-epg.com/files/qatar.xml.gz"),
    ("AU", "https://www.open-epg.com/files/australia.xml.gz"),
    ("NZ", "https://www.open-epg.com/files/newzealand.xml.gz"),
    ("SG", "https://www.open-epg.com/files/singapore.xml.gz"),
    ("MY", "https://www.open-epg.com/files/malaysia.xml.gz"),
    ("ID", "https://www.open-epg.com/files/indonesia.xml.gz"),
    ("JP", "https://www.open-epg.com/files/japan.xml.gz"),
    ("KR", "https://www.open-epg.com/files/korea.xml.gz"),
    ("BR", "https://www.open-epg.com/files/brazil.xml.gz"),
    ("MX", "https://www.open-epg.com/files/mexico.xml.gz"),
    ("AR", "https://www.open-epg.com/files/argentina.xml.gz"),
    ("ZA", "https://www.open-epg.com/files/southafrica.xml.gz"),
]

# iptv-org index.category.m3u exact-tvg-id EPG sources
IPTV_ORG_CATEGORY_M3U_URL = "https://iptv-org.github.io/iptv/index.category.m3u"
IPTV_ORG_GUIDES_API_URL = "https://iptv-org.github.io/api/guides.json"
MJH_RAW_BASE = "https://raw.githubusercontent.com/matthuisman/i.mjh.nz/master"
KANYA_US_EPG_URL = "https://epg.kanya.io/us/guide.xml.gz"

REPO_URL = "https://github.com/AyushRao/Iptv-epgV2"
XMLTV_TIME_FMT = "%Y%m%d%H%M%S +0000"
BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


# --- Data structures ----------------------------------------------------------


@dataclass
class ChannelEntry:
    channel_id: str
    display_name: str
    icons: list[str] = field(default_factory=list)


@dataclass
class ProgrammeEntry:
    channel_id: str
    start_utc: dt.datetime
    stop_utc: dt.datetime
    title: str
    desc: str = ""
    category: str = ""
    icon: str = ""
    catchup_id: str = ""
    lang: str = "en"


# --- Helpers ------------------------------------------------------------------


def normalize_name(name: str) -> str:
    """Lowercase alphanumeric key for resilient channel name matching."""
    return re.sub(r"[^a-z0-9]+", "", name.lower())


def clean_open_epg_name(name: str) -> str:
    """Strip Open-EPG's trailing 2-letter country suffix (e.g. '.in', '.uk') from display names."""
    cleaned = name.strip()
    m = re.match(r"^(.+)\.[a-zA-Z]{2}$", cleaned)
    if m and m.group(1).strip():
        return m.group(1).strip()
    return cleaned


def upgrade_jio_url(url: str) -> str:
    """Upgrade legacy http:// JioTV/TMS CDN URLs to https://."""
    u = url.strip()
    if u.startswith("http://jiotv.catchup.cdn.jio.com/") or u.startswith(
        "http://dtil.tmsimg.com/"
    ):
        return "https://" + u[len("http://") :]
    return u


def parse_xmltv_time(raw: str | None) -> dt.datetime | None:
    """Parse XMLTV timestamp ('YYYYMMDDHHMMSS +0530' or '+0000') to UTC datetime."""
    if not raw:
        return None
    s = raw.strip()
    if len(s) >= 14 and s[:14].isdigit():
        base = s[:14]
        rest = s[14:].strip()
        if not rest:
            return dt.datetime.strptime(base, "%Y%m%d%H%M%S").replace(
                tzinfo=dt.timezone.utc
            )
        if re.match(r"^[+-]\d{4}$", rest):
            return dt.datetime.strptime(f"{base} {rest}", "%Y%m%d%H%M%S %z").astimezone(
                dt.timezone.utc
            )
    return None


def format_xmltv_time(value: dt.datetime) -> str:
    return value.astimezone(dt.timezone.utc).strftime(XMLTV_TIME_FMT)


def clean_category(cat: str | None, fallback: str = "") -> str:
    """Drop bogus numeric-only category codes (e.g. '178' from epgshare01 IN1)."""
    c = (cat or "").strip()
    if not c or c.isdigit():
        return fallback.strip()
    return c


def parse_xml_bytes(raw: bytes) -> ET.Element:
    """Parse XML bytes, stripping any UTF-8 BOM that some feeds emit."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    return ET.fromstring(raw)


def gunzip_if_needed(raw: bytes) -> bytes:
    if raw[:2] == b"\x1f\x8b":
        return gzip.decompress(raw)
    return raw


def build_opener(proxy: str | None = None) -> urllib.request.OpenerDirector:
    if proxy:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
    return urllib.request.build_opener()


def http_get(
    url: str,
    *,
    user_agent: str = BROWSER_UA,
    timeout: int = 30,
    proxy: str | None = None,
    extra_headers: dict[str, str] | None = None,
) -> bytes:
    headers = {"User-Agent": user_agent, "Accept-Encoding": "gzip"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    opener = build_opener(proxy)
    with opener.open(req, timeout=timeout) as resp:
        data = resp.read()
        if resp.headers.get("Content-Encoding", "").lower() == "gzip":
            data = gunzip_if_needed(data)
        return data


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def filter_and_dedupe_programmes(
    programmes: Iterable[ProgrammeEntry],
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
) -> list[ProgrammeEntry]:
    """Filter stale/distant programmes, deduplicate by (channel, start), and sort."""
    min_stop = now_utc - dt.timedelta(days=days_past)
    max_start = now_utc + dt.timedelta(days=days_future)

    by_key: dict[tuple[str, dt.datetime], ProgrammeEntry] = {}
    for p in programmes:
        if not p.channel_id or not p.title:
            continue
        if p.stop_utc <= p.start_utc:
            continue
        if p.stop_utc < min_stop or p.start_utc > max_start:
            continue
        key = (p.channel_id, p.start_utc)
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = p
        else:
            # Prefer the richer record (has catchup_id, longer desc, or icon)
            if not existing.catchup_id and p.catchup_id:
                existing.catchup_id = p.catchup_id
            if len(p.desc) > len(existing.desc):
                existing.desc = p.desc
            if not existing.category and p.category:
                existing.category = p.category
            if not existing.icon and p.icon:
                existing.icon = p.icon

    return sorted(
        by_key.values(),
        key=lambda p: (
            (0, int(p.channel_id)) if p.channel_id.isdigit() else (1, p.channel_id),
            p.start_utc,
        ),
    )


def render_xmltv(
    channels: dict[str, ChannelEntry],
    programmes: list[ProgrammeEntry],
    *,
    generator_name: str,
    generated_date: str,
    include_lang: bool = True,
) -> bytes:
    """Serialize channels and programmes into valid, compact XMLTV UTF-8 bytes."""
    lines: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE tv SYSTEM "xmltv.dtd">',
        (
            f"<tv date={quoteattr(generated_date)} "
            f"generator-info-name={quoteattr(generator_name)} "
            f"generator-info-url={quoteattr(REPO_URL)}>"
        ),
    ]

    def channel_sort_key(cid: str) -> tuple[int, int | str]:
        return (0, int(cid)) if cid.isdigit() else (1, cid.lower())

    for cid in sorted(channels.keys(), key=channel_sort_key):
        ch = channels[cid]
        parts = [f"<channel id={quoteattr(ch.channel_id)}>"]
        parts.append(f"<display-name>{escape(ch.display_name)}</display-name>")
        seen_icons: set[str] = set()
        for ic in ch.icons:
            ic_clean = ic.strip()
            if ic_clean and ic_clean not in seen_icons:
                seen_icons.add(ic_clean)
                parts.append(f"<icon src={quoteattr(ic_clean)}/>")
        parts.append("</channel>")
        lines.append("".join(parts))

    for p in sorted(
        programmes, key=lambda item: (channel_sort_key(item.channel_id), item.start_utc)
    ):
        attrs = [
            f"start={quoteattr(format_xmltv_time(p.start_utc))}",
            f"stop={quoteattr(format_xmltv_time(p.stop_utc))}",
            f"channel={quoteattr(p.channel_id)}",
        ]
        if p.catchup_id:
            attrs.append(f"catchup-id={quoteattr(p.catchup_id)}")
        parts = [f"<programme {' '.join(attrs)}>"]
        lang_attr = f" lang={quoteattr(p.lang)}" if include_lang and p.lang else ""
        parts.append(f"<title{lang_attr}>{escape(p.title)}</title>")
        if p.desc:
            parts.append(f"<desc{lang_attr}>{escape(p.desc)}</desc>")
        if p.category:
            parts.append(f"<category{lang_attr}>{escape(p.category)}</category>")
        if p.icon:
            parts.append(f"<icon src={quoteattr(p.icon)}/>")
        parts.append("</programme>")
        lines.append("".join(parts))

    lines.append("</tv>")
    lines.append("")
    return "\n".join(lines).encode("utf-8")


def summarize_dataset(
    name: str,
    channels: dict[str, ChannelEntry],
    programmes: list[ProgrammeEntry],
    sources: list[str],
    files: list[Path],
) -> dict:
    start_range = (
        [format_xmltv_time(programmes[0].start_utc), format_xmltv_time(programmes[-1].start_utc)]
        if programmes
        else []
    )
    if programmes:
        min_start = min(p.start_utc for p in programmes)
        max_stop = max(p.stop_utc for p in programmes)
        start_range = [format_xmltv_time(min_start), format_xmltv_time(max_stop)]
    return {
        "name": name,
        "sources": sources,
        "channels": len(channels),
        "programmes": len(programmes),
        "coverage_utc": start_range,
        "files": [
            {
                "name": f.name,
                "size_bytes": f.stat().st_size,
                "sha256": sha256_file(f),
            }
            for f in files
        ],
    }


def write_xmltv_outputs(
    out_dir: Path,
    stem: str,
    xml_bytes: bytes,
    *,
    write_plain: bool,
    write_gz: bool,
) -> list[Path]:
    written: list[Path] = []
    if write_plain:
        xml_path = out_dir / f"{stem}.xml"
        atomic_write_bytes(xml_path, xml_bytes)
        written.append(xml_path)
    if write_gz:
        gz_path = out_dir / f"{stem}.xml.gz"
        gz_bytes = gzip.compress(xml_bytes, compresslevel=9, mtime=0)
        atomic_write_bytes(gz_path, gz_bytes)
        written.append(gz_path)
    return written


# --- JioTV direct API fetcher (for Indian IPs / proxy) ------------------------


def fetch_jiotv_direct(
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
    workers: int,
    proxy: str | None,
) -> tuple[dict[str, ChannelEntry], list[ProgrammeEntry]]:
    """Fetch JioTV EPG directly using the same endpoints as JioTV-Go/jiotv_go."""
    print("[JioTV] Attempting direct JioTV Go API fetch...")
    raw_channels = http_get(
        JIO_CHANNELS_URL,
        user_agent=JIO_USER_AGENT,
        timeout=20,
        proxy=proxy,
        extra_headers={
            "devicetype": "phone",
            "os": "android",
            "versionCode": "422",
        },
    )
    payload = json.loads(raw_channels)
    raw_list = payload.get("result") or []
    if not raw_list:
        raise RuntimeError("JioTV channel list returned empty result")

    channels: dict[str, ChannelEntry] = {}
    for item in raw_list:
        cid = str(item.get("channel_id", "")).strip()
        cname = str(item.get("channel_name", "")).strip()
        logo = str(item.get("logoUrl", "")).strip()
        if not cid.isdigit() or not cname:
            continue
        icons: list[str] = []
        if logo:
            icons.append(
                upgrade_jio_url(
                    logo
                    if logo.startswith("http")
                    else f"https://jiotv.catchup.cdn.jio.com/dare_images/images/{logo}"
                )
            )
        channels[cid] = ChannelEntry(channel_id=cid, display_name=cname, icons=icons)

    print(f"[JioTV] Fetched {len(channels)} channels; downloading EPG with {workers} workers...")

    def fetch_one(cid: str) -> list[ProgrammeEntry]:
        items: list[ProgrammeEntry] = []
        for offset in (0, 1):
            url = JIO_EPG_URL.format(offset=offset, channel_id=cid)
            try:
                body = http_get(url, user_agent=JIO_USER_AGENT, timeout=15, proxy=proxy)
                data = json.loads(body)
            except Exception:
                continue
            for prog in data.get("epg") or []:
                s_ms = prog.get("startEpoch")
                e_ms = prog.get("endEpoch")
                title = str(prog.get("showname", "")).strip()
                if not s_ms or not e_ms or not title:
                    continue
                start_utc = dt.datetime.fromtimestamp(int(s_ms) / 1000, tz=dt.timezone.utc)
                stop_utc = dt.datetime.fromtimestamp(int(e_ms) / 1000, tz=dt.timezone.utc)
                poster = str(prog.get("episodePoster", "")).strip()
                icon = f"{JIO_POSTER_BASE}/{poster}" if poster else ""
                items.append(
                    ProgrammeEntry(
                        channel_id=cid,
                        start_utc=start_utc,
                        stop_utc=stop_utc,
                        title=title,
                        desc=str(prog.get("description", "")).strip(),
                        category=clean_category(prog.get("showCategory")),
                        icon=icon,
                    )
                )
        return items

    all_progs: list[ProgrammeEntry] = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(fetch_one, channels.keys()):
            all_progs.extend(res)

    programmes = filter_and_dedupe_programmes(
        all_progs, now_utc=now_utc, days_past=days_past, days_future=days_future
    )
    active_ids = {p.channel_id for p in programmes}
    channels = {cid: ch for cid, ch in channels.items() if cid in active_ids}
    if not programmes:
        raise RuntimeError("Direct JioTV API returned 0 programmes")
    return channels, programmes


# --- JioTV fallback merger (works globally, incl. GitHub Actions) -------------


def build_jio_id_lookups(
    jiodata: list[dict],
    iptv_org_xml: bytes | None,
    mitthu_root: ET.Element | None,
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """Build (logo_basename->id, norm_name->id, id->category) lookup tables."""
    by_logo: dict[str, str] = {}
    by_name: dict[str, str] = {}
    id_to_category: dict[str, str] = {}

    for item in jiodata:
        cid = str(item.get("channel_id", "")).strip()
        cname = str(item.get("channel_name", "")).strip()
        logo = str(item.get("logoUrl", "")).strip()
        cat = str(item.get("channelCategoryId", "")).strip()
        if not cid.isdigit():
            continue
        if cat and not cat.isdigit():
            id_to_category[cid] = cat
        if logo:
            by_logo[os.path.basename(logo).lower()] = cid
        if cname:
            by_name.setdefault(normalize_name(cname), cid)

    if iptv_org_xml:
        try:
            root = parse_xml_bytes(iptv_org_xml)
            for ch in root.findall("channel"):
                sid = (ch.get("site_id") or "").strip()
                cname = (ch.text or "").strip()
                if sid.isdigit() and cname:
                    by_name.setdefault(normalize_name(cname), sid)
        except ET.ParseError as exc:
            print(f"[JioTV] Warning: failed to parse iptv-org mapping XML: {exc}")

    if mitthu_root is not None:
        for ch in mitthu_root.findall("channel"):
            cid = (ch.get("id") or "").strip()
            cname = (ch.findtext("display-name") or "").strip()
            if cid.isdigit() and cname:
                by_name.setdefault(normalize_name(cname), cid)

    return by_logo, by_name, id_to_category


def map_in1_channel_to_jio_id(
    display_name: str,
    icon_urls: list[str],
    by_logo: dict[str, str],
    by_name: dict[str, str],
) -> str | None:
    """Resolve an epgshare01 IN1 channel to its numeric JioTV channel_id."""
    for ic in icon_urls:
        base = os.path.basename(ic).lower()
        if base in by_logo:
            return by_logo[base]
    norm = normalize_name(display_name)
    if norm in by_name:
        return by_name[norm]
    return None


def fetch_jiotv_fallback(
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
) -> tuple[dict[str, ChannelEntry], list[ProgrammeEntry], list[str]]:
    """Build numeric-ID JioTV EPG from globally reachable mirrors."""
    sources_used: list[str] = []

    print("[JioTV] Loading JioTV numeric ID mappings...")
    jiodata: list[dict] = []
    try:
        jiodata = json.loads(http_get(MITTHU_JIO_DATA_URL, timeout=30))
        sources_used.append(MITTHU_JIO_DATA_URL)
    except Exception as exc:
        print(f"[JioTV] Warning: failed to fetch jiodata.json: {exc}")

    iptv_org_xml: bytes | None = None
    try:
        iptv_org_xml = http_get(IPTV_ORG_JIO_URL, timeout=30)
        sources_used.append(IPTV_ORG_JIO_URL)
    except Exception as exc:
        print(f"[JioTV] Warning: failed to fetch iptv-org jiotv mapping: {exc}")

    mitthu_root: ET.Element | None = None
    try:
        print("[JioTV] Downloading mitthu786/tvepg JioTV EPG...")
        mitthu_raw = gunzip_if_needed(http_get(MITTHU_JIO_EPG_URL, timeout=60))
        mitthu_root = parse_xml_bytes(mitthu_raw)
        sources_used.append(MITTHU_JIO_EPG_URL)
    except Exception as exc:
        print(f"[JioTV] Warning: failed to fetch mitthu786 JioTV EPG: {exc}")

    in1_root: ET.Element | None = None
    try:
        print("[JioTV] Downloading epgshare01 IN1 (JioTV 4-day feed)...")
        in1_raw = gunzip_if_needed(http_get(EPGSHARE_IN1_URL, timeout=60))
        in1_root = parse_xml_bytes(in1_raw)
        sources_used.append(EPGSHARE_IN1_URL)
    except Exception as exc:
        print(f"[JioTV] Warning: failed to fetch epgshare01 IN1: {exc}")

    if in1_root is None and mitthu_root is None:
        raise RuntimeError("All JioTV fallback EPG sources failed")

    by_logo, by_name, id_to_category = build_jio_id_lookups(
        jiodata, iptv_org_xml, mitthu_root
    )

    channels: dict[str, ChannelEntry] = {}
    programmes: list[ProgrammeEntry] = []

    # 1. Primary fallback: epgshare01 IN1 (4 full days ahead) remapped to numeric IDs
    if in1_root is not None:
        in1_id_map: dict[str, str] = {}
        mapped_count = 0
        unmapped_count = 0
        for ch in in1_root.findall("channel"):
            orig_id = (ch.get("id") or "").strip()
            dn = (ch.findtext("display-name") or "").strip()
            icons = [upgrade_jio_url(ic.get("src", "")) for ic in ch.findall("icon") if ic.get("src")]
            # Dedupe icons while preserving order
            dedup_icons = list(dict.fromkeys(icons))
            numeric_id = map_in1_channel_to_jio_id(dn, dedup_icons, by_logo, by_name)
            if not numeric_id:
                unmapped_count += 1
                continue
            if numeric_id in channels:
                # Guard against colliding mappings
                continue
            in1_id_map[orig_id] = numeric_id
            channels[numeric_id] = ChannelEntry(
                channel_id=numeric_id,
                display_name=dn,
                icons=dedup_icons[:1],
            )
            mapped_count += 1

        for p in in1_root.findall("programme"):
            orig_cid = (p.get("channel") or "").strip()
            numeric_id = in1_id_map.get(orig_cid)
            if not numeric_id:
                continue
            start_utc = parse_xmltv_time(p.get("start"))
            stop_utc = parse_xmltv_time(p.get("stop"))
            title = (p.findtext("title") or "").strip()
            if not start_utc or not stop_utc or not title:
                continue
            icon_el = p.find("icon")
            icon_url = upgrade_jio_url(icon_el.get("src", "")) if icon_el is not None else ""
            programmes.append(
                ProgrammeEntry(
                    channel_id=numeric_id,
                    start_utc=start_utc,
                    stop_utc=stop_utc,
                    title=title,
                    desc=(p.findtext("desc") or "").strip(),
                    category=clean_category(
                        p.findtext("category"), id_to_category.get(numeric_id, "")
                    ),
                    icon=icon_url,
                )
            )
        print(f"[JioTV] IN1 remapped {mapped_count} numeric channels ({unmapped_count} unmatched skipped)")

    # 2. Secondary fallback: mitthu786/tvepg (fills missing channels & catch-up IDs)
    if mitthu_root is not None:
        added_channels = 0
        for ch in mitthu_root.findall("channel"):
            cid = (ch.get("id") or "").strip()
            dn = (ch.findtext("display-name") or "").strip()
            if not cid.isdigit() or not dn:
                continue
            if cid not in channels:
                icons = [
                    upgrade_jio_url(ic.get("src", ""))
                    for ic in ch.findall("icon")
                    if ic.get("src")
                ]
                channels[cid] = ChannelEntry(
                    channel_id=cid,
                    display_name=dn,
                    icons=list(dict.fromkeys(icons))[:1],
                )
                added_channels += 1

        for p in mitthu_root.findall("programme"):
            cid = (p.get("channel") or "").strip()
            if not cid.isdigit():
                continue
            start_utc = parse_xmltv_time(p.get("start"))
            stop_utc = parse_xmltv_time(p.get("stop"))
            title = (p.findtext("title") or "").strip()
            if not start_utc or not stop_utc or not title:
                continue
            icon_el = p.find("icon")
            icon_url = upgrade_jio_url(icon_el.get("src", "")) if icon_el is not None else ""
            programmes.append(
                ProgrammeEntry(
                    channel_id=cid,
                    start_utc=start_utc,
                    stop_utc=stop_utc,
                    title=title,
                    desc=(p.findtext("desc") or "").strip(),
                    category=clean_category(
                        p.findtext("category"), id_to_category.get(cid, "")
                    ),
                    icon=icon_url,
                    catchup_id=(p.get("catchup-id") or "").strip(),
                )
            )
        print(f"[JioTV] mitthu786 added {added_channels} extra numeric channels + catch-up IDs")

    filtered = filter_and_dedupe_programmes(
        programmes, now_utc=now_utc, days_past=days_past, days_future=days_future
    )
    active_ids = {p.channel_id for p in filtered}
    channels = {cid: ch for cid, ch in channels.items() if cid in active_ids}
    return channels, filtered, sources_used


# --- Open-EPG India fetcher ---------------------------------------------------


def fetch_open_epg_india(
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
) -> tuple[dict[str, ChannelEntry], list[ProgrammeEntry], list[str]]:
    print("[Open-EPG] Downloading India XMLTV guide...")
    raw = gunzip_if_needed(http_get(OPEN_EPG_INDIA_URL, timeout=60))
    root = parse_xml_bytes(raw)

    channels: dict[str, ChannelEntry] = {}
    for ch in root.findall("channel"):
        cid = (ch.get("id") or "").strip()
        dn = clean_open_epg_name(ch.findtext("display-name") or cid)
        if not cid:
            continue
        icons = [ic.get("src", "").strip() for ic in ch.findall("icon") if ic.get("src")]
        channels[cid] = ChannelEntry(
            channel_id=cid,
            display_name=dn,
            icons=list(dict.fromkeys(icons))[:1],
        )

    programmes: list[ProgrammeEntry] = []
    for p in root.findall("programme"):
        cid = (p.get("channel") or "").strip()
        start_utc = parse_xmltv_time(p.get("start"))
        stop_utc = parse_xmltv_time(p.get("stop"))
        title = (p.findtext("title") or "").strip()
        if not cid or not start_utc or not stop_utc or not title:
            continue
        icon_el = p.find("icon")
        icon_url = icon_el.get("src", "").strip() if icon_el is not None else ""
        programmes.append(
            ProgrammeEntry(
                channel_id=cid,
                start_utc=start_utc,
                stop_utc=stop_utc,
                title=title,
                desc=(p.findtext("desc") or "").strip(),
                category=clean_category(p.findtext("category")),
                icon=icon_url,
            )
        )

    filtered = filter_and_dedupe_programmes(
        programmes, now_utc=now_utc, days_past=days_past, days_future=days_future
    )
    active_ids = {p.channel_id for p in filtered}
    channels = {cid: ch for cid, ch in channels.items() if cid in active_ids}
    return channels, filtered, [OPEN_EPG_INDIA_URL]


# --- Worldwide EPG streaming merger -------------------------------------------


def _serialize_channel(ch: ChannelEntry) -> bytes:
    parts = [f"<channel id={quoteattr(ch.channel_id)}>"]
    parts.append(f"<display-name>{escape(ch.display_name)}</display-name>")
    seen_icons: set[str] = set()
    for ic in ch.icons:
        ic_clean = ic.strip()
        if ic_clean and ic_clean not in seen_icons:
            seen_icons.add(ic_clean)
            parts.append(f"<icon src={quoteattr(ic_clean)}/>")
    parts.append("</channel>\n")
    return "".join(parts).encode("utf-8")


def _serialize_programme(p: ProgrammeEntry) -> bytes:
    attrs = [
        f"start={quoteattr(format_xmltv_time(p.start_utc))}",
        f"stop={quoteattr(format_xmltv_time(p.stop_utc))}",
        f"channel={quoteattr(p.channel_id)}",
    ]
    if p.catchup_id:
        attrs.append(f"catchup-id={quoteattr(p.catchup_id)}")
    parts = [f"<programme {' '.join(attrs)}>"]
    parts.append(f"<title>{escape(p.title)}</title>")
    if p.desc:
        parts.append(f"<desc>{escape(p.desc)}</desc>")
    if p.category:
        parts.append(f"<category>{escape(p.category)}</category>")
    if p.icon:
        parts.append(f"<icon src={quoteattr(p.icon)}/>")
    parts.append("</programme>\n")
    return "".join(parts).encode("utf-8")


def build_worldwide_xmltv_from_bytes(
    feeds: list[tuple[str, bytes]],
    out_gz: Path,
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
    generated_date: str,
) -> dict:
    """Merge multiple XMLTV feeds with low memory, preserving XMLTV DTD ordering."""
    import tempfile

    out_gz.parent.mkdir(parents=True, exist_ok=True)
    seen_channel_ids: set[str] = set()
    total_channels = 0
    total_programmes = 0
    min_start: dt.datetime | None = None
    max_stop: dt.datetime | None = None

    with tempfile.NamedTemporaryFile(delete=False) as ch_tmp, tempfile.NamedTemporaryFile(
        delete=False
    ) as pr_tmp:
        ch_path = Path(ch_tmp.name)
        pr_path = Path(pr_tmp.name)

        try:
            for label, raw_xml in feeds:
                try:
                    root = parse_xml_bytes(raw_xml)
                except ET.ParseError as exc:
                    print(f"[Worldwide] Warning: failed to parse {label}: {exc}")
                    continue

                feed_channels: dict[str, ChannelEntry] = {}
                for ch in root.findall("channel"):
                    cid = (ch.get("id") or "").strip()
                    if not cid or cid in seen_channel_ids or cid in feed_channels:
                        continue
                    dn = clean_open_epg_name(ch.findtext("display-name") or cid)
                    icons = [
                        upgrade_jio_url(ic.get("src", ""))
                        for ic in ch.findall("icon")
                        if ic.get("src")
                    ]
                    feed_channels[cid] = ChannelEntry(
                        channel_id=cid,
                        display_name=dn,
                        icons=list(dict.fromkeys(icons))[:1],
                    )

                raw_progs: list[ProgrammeEntry] = []
                for p in root.findall("programme"):
                    cid = (p.get("channel") or "").strip()
                    if cid not in feed_channels:
                        continue
                    start_utc = parse_xmltv_time(p.get("start"))
                    stop_utc = parse_xmltv_time(p.get("stop"))
                    title = (p.findtext("title") or "").strip()
                    if not start_utc or not stop_utc or not title:
                        continue
                    icon_el = p.find("icon")
                    icon_url = (
                        upgrade_jio_url(icon_el.get("src", ""))
                        if icon_el is not None and icon_el.get("src")
                        else ""
                    )
                    raw_progs.append(
                        ProgrammeEntry(
                            channel_id=cid,
                            start_utc=start_utc,
                            stop_utc=stop_utc,
                            title=title,
                            desc=(p.findtext("desc") or "").strip(),
                            category=clean_category(p.findtext("category")),
                            icon=icon_url,
                        )
                    )

                filtered = filter_and_dedupe_programmes(
                    raw_progs,
                    now_utc=now_utc,
                    days_past=days_past,
                    days_future=days_future,
                )
                active_ids = {p.channel_id for p in filtered}
                if not active_ids:
                    print(f"[Worldwide] Skipped {label}: 0 active programmes in window")
                    continue

                for cid in sorted(active_ids, key=str.lower):
                    seen_channel_ids.add(cid)
                    ch_tmp.write(_serialize_channel(feed_channels[cid]))
                    total_channels += 1

                for p in filtered:
                    pr_tmp.write(_serialize_programme(p))
                    total_programmes += 1
                    if min_start is None or p.start_utc < min_start:
                        min_start = p.start_utc
                    if max_stop is None or p.stop_utc > max_stop:
                        max_stop = p.stop_utc

                print(f"[Worldwide] {label}: +{len(active_ids)} channels, +{len(filtered)} programmes")
                # Free parsed DOM promptly before next feed
                root.clear()
                del root, feed_channels, raw_progs, filtered

            ch_tmp.flush()
            pr_tmp.flush()
        except Exception:
            ch_path.unlink(missing_ok=True)
            pr_path.unlink(missing_ok=True)
            raise

    tmp_gz = out_gz.with_suffix(out_gz.suffix + ".tmp")
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE tv SYSTEM "xmltv.dtd">\n'
        f'<tv date={quoteattr(generated_date)} '
        'generator-info-name="Iptv-epgV2 (Worldwide)" '
        f'generator-info-url={quoteattr(REPO_URL)}>\n'
    ).encode("utf-8")
    try:
        with gzip.open(tmp_gz, "wb", compresslevel=6) as gz:
            gz.write(header)
            for src in (ch_path, pr_path):
                with src.open("rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        gz.write(chunk)
            gz.write(b"</tv>\n")
        os.replace(tmp_gz, out_gz)
    finally:
        ch_path.unlink(missing_ok=True)
        pr_path.unlink(missing_ok=True)

    return {
        "channels": total_channels,
        "programmes": total_programmes,
        "coverage_utc": (
            [format_xmltv_time(min_start), format_xmltv_time(max_stop)]
            if min_start and max_stop
            else []
        ),
    }


def _emit_remapped_from_root(
    root: ET.Element,
    target_for_channel,
    m3u_meta: dict[str, tuple[str, str]],
    covered_ids: set[str],
    ch_tmp,
    pr_tmp,
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
) -> tuple[int, int, dt.datetime | None, dt.datetime | None]:
    """Remap matching uncovered channels from an already-parsed XMLTV root."""
    src_to_targets: dict[str, list[str]] = {}
    src_icons: dict[str, str] = {}

    for ch in root.findall("channel"):
        src_id = (ch.get("id") or "").strip()
        if not src_id:
            continue
        dn = (ch.findtext("display-name") or "").strip()
        ic = ch.find("icon")
        if ic is not None and ic.get("src"):
            src_icons[src_id] = upgrade_jio_url(ic.get("src", ""))
        targets = [t for t in target_for_channel(src_id, dn) if t not in covered_ids]
        if targets:
            src_to_targets[src_id] = list(dict.fromkeys(targets))

    if not src_to_targets:
        return 0, 0, None, None

    remapped_progs: list[ProgrammeEntry] = []
    for p in root.findall("programme"):
        src_id = (p.get("channel") or "").strip()
        targets = src_to_targets.get(src_id)
        if not targets:
            continue
        start_utc = parse_xmltv_time(p.get("start"))
        stop_utc = parse_xmltv_time(p.get("stop"))
        title = (p.findtext("title") or "").strip()
        if not start_utc or not stop_utc or not title:
            continue
        desc = (p.findtext("desc") or "").strip()
        cat = clean_category(p.findtext("category"))
        ic = p.find("icon")
        icon_url = upgrade_jio_url(ic.get("src", "")) if ic is not None and ic.get("src") else ""
        for tid in targets:
            remapped_progs.append(
                ProgrammeEntry(
                    channel_id=tid,
                    start_utc=start_utc,
                    stop_utc=stop_utc,
                    title=title,
                    desc=desc,
                    category=cat,
                    icon=icon_url,
                )
            )

    filtered = filter_and_dedupe_programmes(
        remapped_progs, now_utc=now_utc, days_past=days_past, days_future=days_future
    )
    active_targets = {p.channel_id for p in filtered}
    if not active_targets:
        return 0, 0, None, None

    target_src_icon: dict[str, str] = {}
    for src_id, targets in src_to_targets.items():
        if src_id in src_icons:
            for tid in targets:
                target_src_icon.setdefault(tid, src_icons[src_id])

    added_ch = 0
    for tid in sorted(active_targets):
        if tid in covered_ids:
            continue
        covered_ids.add(tid)
        dn, logo = m3u_meta.get(tid, (tid, ""))
        if logo:
            icons = [upgrade_jio_url(logo)]
        elif tid in target_src_icon:
            icons = [target_src_icon[tid]]
        else:
            icons = []
        ch_tmp.write(_serialize_channel(ChannelEntry(channel_id=tid, display_name=dn, icons=icons)))
        added_ch += 1

    min_s: dt.datetime | None = None
    max_e: dt.datetime | None = None
    for p in filtered:
        pr_tmp.write(_serialize_programme(p))
        if min_s is None or p.start_utc < min_s:
            min_s = p.start_utc
        if max_e is None or p.stop_utc > max_e:
            max_e = p.stop_utc

    return added_ch, len(filtered), min_s, max_e


def build_worldwide_epg(
    out_dir: Path,
    *,
    now_utc: dt.datetime,
    days_past: int,
    days_future: int,
    generated_date: str,
) -> tuple[dict, int]:
    """Download global feeds sequentially into worldwide.xml.gz with exact @feed IDs."""
    import tempfile

    # Best-effort load of exact playlist IDs and official i.mjh.nz mappings.
    m3u_meta: dict[str, tuple[str, str]] = {}
    by_cc_norm: dict[tuple[str, str], list[str]] = {}
    target_ids: set[str] = set()
    mjh_map: dict[str, dict[str, list[str]]] = {}
    try:
        m3u_text = http_get(IPTV_ORG_CATEGORY_M3U_URL, timeout=30).decode("utf-8", errors="replace")
        m3u_meta, by_cc_norm = parse_iptv_org_m3u(m3u_text)
        target_ids = set(m3u_meta.keys())
        guides = json.loads(http_get(IPTV_ORG_GUIDES_API_URL, timeout=45))
        mjh_map = build_mjh_mappings(guides, target_ids)
        del guides
        print(
            f"[Worldwide] Feed-ID index loaded: {len(target_ids)} targets, "
            f"{len(mjh_map)} i.mjh.nz feeds",
            flush=True,
        )
    except Exception as exc:
        print(
            f"[Worldwide] Warning: feed-ID index unavailable ({exc}); "
            "building base 28 regions only",
            flush=True,
        )

    sources_used: list[str] = []
    regions_succeeded = 0
    extra_sources_succeeded = 0
    out_gz = out_dir / "worldwide.xml.gz"
    seen_channel_ids: set[str] = set()
    total_channels = 0
    total_programmes = 0
    min_start: dt.datetime | None = None
    max_stop: dt.datetime | None = None
    # Keep extra exact-matched aliases slightly tighter so the gzip stays TV-stick friendly.
    alias_days_future = min(days_future, 2)

    def _update_window(ms: dt.datetime | None, me: dt.datetime | None) -> None:
        nonlocal min_start, max_stop
        if ms and (min_start is None or ms < min_start):
            min_start = ms
        if me and (max_stop is None or me > max_stop):
            max_stop = me

    with tempfile.NamedTemporaryFile(delete=False) as ch_tmp, tempfile.NamedTemporaryFile(
        delete=False
    ) as pr_tmp:
        ch_path = Path(ch_tmp.name)
        pr_path = Path(pr_tmp.name)
        try:
            # 1. Exact-mapped i.mjh.nz feeds (highest precision, run before fuzzy region fills)
            mjh_ch_total = 0
            for prefix, id_map in sorted(mjh_map.items(), key=lambda kv: -len(kv[1])):
                url = f"{MJH_RAW_BASE}/{prefix}.xml.gz"
                try:
                    raw = gunzip_if_needed(http_get(url, timeout=25))
                    root = parse_xml_bytes(raw)
                    del raw
                    ach, apr, ms, me = _emit_remapped_from_root(
                        root,
                        lambda sid, _dn, m=id_map: m.get(sid, []),
                        m3u_meta,
                        seen_channel_ids,
                        ch_tmp,
                        pr_tmp,
                        now_utc=now_utc,
                        days_past=days_past,
                        days_future=alias_days_future,
                    )
                    root.clear()
                    del root
                    if ach:
                        mjh_ch_total += ach
                        total_channels += ach
                        total_programmes += apr
                        extra_sources_succeeded += 1
                        sources_used.append(url)
                        _update_window(ms, me)
                        print(f"[Worldwide] mjh {prefix}: +{ach} ch, +{apr} pr", flush=True)
                except Exception as exc:
                    print(f"[Worldwide] Warning: skipped mjh {prefix} ({exc})", flush=True)
            if mjh_map:
                print(f"[Worldwide] i.mjh.nz total: +{mjh_ch_total} exact channels", flush=True)

            # 2. epg.kanya.io US exact tvg-id matches
            if target_ids:
                try:
                    raw = gunzip_if_needed(http_get(KANYA_US_EPG_URL, timeout=30))
                    root = parse_xml_bytes(raw)
                    del raw
                    ach, apr, ms, me = _emit_remapped_from_root(
                        root,
                        lambda sid, _dn: [sid] if sid in target_ids else [],
                        m3u_meta,
                        seen_channel_ids,
                        ch_tmp,
                        pr_tmp,
                        now_utc=now_utc,
                        days_past=days_past,
                        days_future=alias_days_future,
                    )
                    root.clear()
                    del root
                    if ach:
                        total_channels += ach
                        total_programmes += apr
                        extra_sources_succeeded += 1
                        sources_used.append(KANYA_US_EPG_URL)
                        _update_window(ms, me)
                        print(f"[Worldwide] kanya US: +{ach} ch, +{apr} pr", flush=True)
                except Exception as exc:
                    print(f"[Worldwide] Warning: skipped kanya US ({exc})", flush=True)

            # 3. 28 regional Worldwide feeds (single download & parse: base IDs + exact @feed fill)
            alias_ww_total = 0
            for label, url in WORLDWIDE_FEEDS:
                try:
                    raw = gunzip_if_needed(http_get(url, timeout=30))
                    root = parse_xml_bytes(raw)
                    del raw
                except Exception as exc:
                    print(f"[Worldwide] Warning: skipped {label} ({exc})", flush=True)
                    continue

                feed_channels: dict[str, ChannelEntry] = {}
                for ch in root.findall("channel"):
                    cid = (ch.get("id") or "").strip()
                    if not cid or cid in seen_channel_ids or cid in feed_channels:
                        continue
                    dn = clean_open_epg_name(ch.findtext("display-name") or cid)
                    icons = [
                        upgrade_jio_url(ic.get("src", ""))
                        for ic in ch.findall("icon")
                        if ic.get("src")
                    ]
                    feed_channels[cid] = ChannelEntry(
                        channel_id=cid,
                        display_name=dn,
                        icons=list(dict.fromkeys(icons))[:1],
                    )

                raw_progs: list[ProgrammeEntry] = []
                for p in root.findall("programme"):
                    cid = (p.get("channel") or "").strip()
                    if cid not in feed_channels:
                        continue
                    start_utc = parse_xmltv_time(p.get("start"))
                    stop_utc = parse_xmltv_time(p.get("stop"))
                    title = (p.findtext("title") or "").strip()
                    if not start_utc or not stop_utc or not title:
                        continue
                    icon_el = p.find("icon")
                    icon_url = (
                        upgrade_jio_url(icon_el.get("src", ""))
                        if icon_el is not None and icon_el.get("src")
                        else ""
                    )
                    raw_progs.append(
                        ProgrammeEntry(
                            channel_id=cid,
                            start_utc=start_utc,
                            stop_utc=stop_utc,
                            title=title,
                            desc=(p.findtext("desc") or "").strip(),
                            category=clean_category(p.findtext("category")),
                            icon=icon_url,
                        )
                    )

                filtered = filter_and_dedupe_programmes(
                    raw_progs,
                    now_utc=now_utc,
                    days_past=days_past,
                    days_future=days_future,
                )
                active_ids = {p.channel_id for p in filtered}
                if active_ids:
                    regions_succeeded += 1
                    sources_used.append(url)
                    for cid in sorted(active_ids, key=str.lower):
                        seen_channel_ids.add(cid)
                        ch_tmp.write(_serialize_channel(feed_channels[cid]))
                        total_channels += 1
                    for p in filtered:
                        pr_tmp.write(_serialize_programme(p))
                        total_programmes += 1
                        _update_window(p.start_utc, p.stop_utc)
                    print(
                        f"[Worldwide] {label}: +{len(active_ids)} channels, +{len(filtered)} programmes",
                        flush=True,
                    )
                else:
                    print(f"[Worldwide] {label}: 0 active programmes in window", flush=True)

                # Reuse the same parsed DOM to fill uncovered exact @feed IDs.
                if by_cc_norm:
                    def _match_ww(src_id: str, dn: str) -> list[str]:
                        cc = src_id.rsplit(".", 1)[1].lower() if "." in src_id else ""
                        if cc == "us2":
                            cc = "us"
                        stem = src_id.rsplit(".", 1)[0] if "." in src_id else src_id
                        hits: list[str] = []
                        for key in (
                            (cc, normalize_m3u_match_name(dn)),
                            (cc, normalize_m3u_match_name(stem)),
                        ):
                            if key[1] and key in by_cc_norm:
                                hits.extend(by_cc_norm[key])
                        return hits

                    ach, apr, ms, me = _emit_remapped_from_root(
                        root,
                        _match_ww,
                        m3u_meta,
                        seen_channel_ids,
                        ch_tmp,
                        pr_tmp,
                        now_utc=now_utc,
                        days_past=days_past,
                        days_future=alias_days_future,
                    )
                    if ach:
                        alias_ww_total += ach
                        total_channels += ach
                        total_programmes += apr
                        _update_window(ms, me)
                        print(f"[Worldwide] {label} @feed fill: +{ach} ch, +{apr} pr", flush=True)

                root.clear()
                del root, feed_channels, raw_progs, filtered

            if target_ids:
                matched_now = len(seen_channel_ids & target_ids)
                print(
                    f"[Worldwide] Exact @feed coverage: {matched_now}/{len(target_ids)} "
                    f"({round(matched_now / len(target_ids) * 100, 1)}%, "
                    f"+{alias_ww_total} from 28-region fill)",
                    flush=True,
                )

            ch_tmp.flush()
            pr_tmp.flush()
        except Exception:
            ch_path.unlink(missing_ok=True)
            pr_path.unlink(missing_ok=True)
            raise

    tmp_gz = out_gz.with_suffix(out_gz.suffix + ".tmp")
    header = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<!DOCTYPE tv SYSTEM "xmltv.dtd">\n'
        f'<tv date={quoteattr(generated_date)} '
        'generator-info-name="Iptv-epgV2 (Worldwide)" '
        f'generator-info-url={quoteattr(REPO_URL)}>\n'
    ).encode("utf-8")
    try:
        with gzip.open(tmp_gz, "wb", compresslevel=6) as gz:
            gz.write(header)
            for src in (ch_path, pr_path):
                with src.open("rb") as f:
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        gz.write(chunk)
            gz.write(b"</tv>\n")
        os.replace(tmp_gz, out_gz)
    finally:
        ch_path.unlink(missing_ok=True)
        pr_path.unlink(missing_ok=True)

    matched_targets = len(seen_channel_ids & target_ids) if target_ids else 0
    matched_pct = round(matched_targets / len(target_ids) * 100, 1) if target_ids else 0.0
    summary = {
        "name": "Worldwide EPG (28 regions + exact @feed IDs)",
        "sources": sources_used,
        "regions_succeeded": regions_succeeded,
        "regions_configured": len(WORLDWIDE_FEEDS),
        "extra_sources_succeeded": extra_sources_succeeded,
        "channels": total_channels,
        "programmes": total_programmes,
        "exact_feed_matched": matched_targets,
        "exact_feed_total": len(target_ids),
        "exact_feed_pct": matched_pct,
        "coverage_utc": (
            [format_xmltv_time(min_start), format_xmltv_time(max_stop)]
            if min_start and max_stop
            else []
        ),
        "files": [
            {
                "name": out_gz.name,
                "size_bytes": out_gz.stat().st_size,
                "sha256": sha256_file(out_gz),
            }
        ],
    }
    return summary, total_channels


# --- iptv-org index.category.m3u EPG builder ----------------------------------


def normalize_m3u_match_name(name: str) -> str:
    """Normalize display name or base channel ID for cross-provider matching."""
    s = re.sub(r"\(\d+p\)|\[[^\]]*\]", "", name)
    s = re.sub(r"\b(hd|sd|fhd|uhd|4k)\b", "", s, flags=re.IGNORECASE)
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def parse_iptv_org_m3u(
    m3u_text: str,
) -> tuple[dict[str, tuple[str, str]], dict[tuple[str, str], list[str]]]:
    """Parse an iptv-org M3U playlist into channel metadata and (cc, norm_name) lookup."""
    channels: dict[str, tuple[str, str]] = {}
    by_cc_norm: dict[tuple[str, str], list[str]] = {}

    for line in m3u_text.splitlines():
        if not line.startswith("#EXTINF"):
            continue
        m_id = re.search(r'tvg-id="([^"]+)"', line)
        if not m_id:
            continue
        tid = m_id.group(1).strip()
        if not tid or tid in channels:
            continue
        m_logo = re.search(r'tvg-logo="([^"]*)"', line)
        logo = m_logo.group(1).strip() if m_logo else ""
        raw_name = line.rsplit(",", 1)[-1].strip()
        display_name = re.sub(r"\s*\(\d+p\)|\s*\[[^\]]*\]", "", raw_name).strip() or tid
        channels[tid] = (display_name, logo)

        base = tid.split("@", 1)[0]
        if "." in base:
            stem, cc = base.rsplit(".", 1)
            cc = cc.lower()
            for key_name in {
                normalize_m3u_match_name(raw_name),
                normalize_m3u_match_name(stem),
            }:
                if key_name:
                    by_cc_norm.setdefault((cc, key_name), []).append(tid)

    return channels, by_cc_norm


def build_mjh_mappings(
    guides: list[dict], target_ids: set[str]
) -> dict[str, dict[str, list[str]]]:
    """Build {mjh_prefix: {raw_site_id: [exact_target_tvg_id, ...]}} from iptv-org guides.json."""
    mapping: dict[str, dict[str, list[str]]] = {}
    for g in guides:
        if g.get("site") != "i.mjh.nz":
            continue
        ch = (g.get("channel") or "").strip()
        if not ch:
            continue
        feed = (g.get("feed") or "").strip()
        target_id = f"{ch}@{feed}" if feed else ch
        if target_id not in target_ids:
            continue
        sid = (g.get("site_id") or "").strip()
        if "#" not in sid:
            continue
        prefix, raw_sid = sid.split("#", 1)
        prefix = prefix.strip()
        raw_sid = raw_sid.strip()
        if not prefix or not raw_sid:
            continue
        bucket = mapping.setdefault(prefix, {}).setdefault(raw_sid, [])
        if target_id not in bucket:
            bucket.append(target_id)
    return mapping


# --- CLI entry point ----------------------------------------------------------


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Build fresh XMLTV EPG files for JioTV Go, Open-EPG (India), and Worldwide."
    )
    parser.add_argument(
        "--source",
        choices=("both", "jiotv", "open-epg", "worldwide", "all"),
        default="both",
        help="Which EPG dataset(s) to build (default: both = JioTV + Open-EPG India; all includes worldwide).",
    )
    parser.add_argument(
        "--jiotv-mode",
        choices=("auto", "direct", "fallback"),
        default="auto",
        help="JioTV fetch strategy (default: auto tries direct API, then fallback mirrors).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("dist"),
        help="Output directory (default: ./dist).",
    )
    parser.add_argument(
        "--days-past",
        type=int,
        default=1,
        help="Keep programmes that ended within the last N days (default: 1).",
    )
    parser.add_argument(
        "--days-future",
        type=int,
        default=7,
        help="Keep programmes starting within the next N days (default: 7).",
    )
    parser.add_argument(
        "--worldwide-days-past",
        type=int,
        default=0,
        help="Keep worldwide programmes ending within the last N days (default: 0).",
    )
    parser.add_argument(
        "--worldwide-days-future",
        type=int,
        default=3,
        help="Keep worldwide programmes starting within the next N days (default: 3).",
    )
    parser.add_argument(
        "--direct-workers",
        type=int,
        default=20,
        help="Concurrency for direct JioTV API requests (default: 20).",
    )
    parser.add_argument(
        "--min-channels",
        type=int,
        default=100,
        help="Minimum required active channels per dataset (default: 100).",
    )
    parser.add_argument(
        "--skip-uncompressed",
        action="store_true",
        help="Skip writing uncompressed open-epg.xml (still writes .xml.gz).",
    )
    parser.add_argument(
        "--emit-guide-alias",
        action="store_true",
        help="Also emit guide.xml / guide.xml.gz copies of Open-EPG for Epgv1 compatibility.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    now_utc = dt.datetime.now(dt.timezone.utc)
    generated_date = now_utc.strftime("%Y%m%d")
    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    proxy = os.environ.get("JIO_PROXY") or None

    manifest: dict = {
        "generated_at_utc": now_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "days_past": args.days_past,
        "days_future": args.days_future,
        "datasets": {},
    }

    if args.source in ("both", "all", "jiotv"):
        jio_channels: dict[str, ChannelEntry] | None = None
        jio_programmes: list[ProgrammeEntry] = []
        jio_sources: list[str] = []

        if args.jiotv_mode in ("auto", "direct"):
            try:
                jio_channels, jio_programmes = fetch_jiotv_direct(
                    now_utc=now_utc,
                    days_past=args.days_past,
                    days_future=args.days_future,
                    workers=args.direct_workers,
                    proxy=proxy,
                )
                jio_sources = [JIO_CHANNELS_URL, JIO_EPG_URL]
            except urllib.error.HTTPError as exc:
                if args.jiotv_mode == "direct":
                    raise
                print(
                    f"[JioTV] Direct API returned HTTP {exc.code} "
                    f"({'likely geo-blocked outside India' if exc.code == 450 else exc.reason}); "
                    "falling back to mirrors..."
                )
            except Exception as exc:
                if args.jiotv_mode == "direct":
                    raise
                print(f"[JioTV] Direct API unavailable ({exc}); falling back to mirrors...")

        if jio_channels is None:
            jio_channels, jio_programmes, jio_sources = fetch_jiotv_fallback(
                now_utc=now_utc,
                days_past=args.days_past,
                days_future=args.days_future,
            )

        if len(jio_channels) < args.min_channels:
            print(
                f"[ERROR] JioTV produced only {len(jio_channels)} channels "
                f"(minimum {args.min_channels})",
                file=sys.stderr,
            )
            return 1

        jio_xml = render_xmltv(
            jio_channels,
            jio_programmes,
            generator_name="Iptv-epgV2 (JioTV Go)",
            generated_date=generated_date,
            include_lang=True,
        )
        jio_files = write_xmltv_outputs(
            out_dir, "epg", jio_xml, write_plain=False, write_gz=True
        )
        manifest["datasets"]["jiotv"] = summarize_dataset(
            "JioTV Go (numeric IDs)", jio_channels, jio_programmes, jio_sources, jio_files
        )
        print(
            f"[JioTV] Done: {len(jio_channels)} channels, {len(jio_programmes)} programmes "
            f"-> {', '.join(f.name for f in jio_files)}"
        )

    if args.source in ("both", "all", "open-epg"):
        open_channels, open_programmes, open_sources = fetch_open_epg_india(
            now_utc=now_utc,
            days_past=args.days_past,
            days_future=args.days_future,
        )
        if len(open_channels) < args.min_channels:
            print(
                f"[ERROR] Open-EPG produced only {len(open_channels)} channels "
                f"(minimum {args.min_channels})",
                file=sys.stderr,
            )
            return 1

        open_xml = render_xmltv(
            open_channels,
            open_programmes,
            generator_name="Iptv-epgV2 (Open-EPG India)",
            generated_date=generated_date,
            include_lang=False,
        )
        open_files = write_xmltv_outputs(
            out_dir,
            "open-epg",
            open_xml,
            write_plain=not args.skip_uncompressed,
            write_gz=True,
        )
        if args.emit_guide_alias:
            open_files.extend(
                write_xmltv_outputs(
                    out_dir,
                    "guide",
                    open_xml,
                    write_plain=not args.skip_uncompressed,
                    write_gz=True,
                )
            )
        manifest["datasets"]["open_epg"] = summarize_dataset(
            "Open-EPG India", open_channels, open_programmes, open_sources, open_files
        )
        print(
            f"[Open-EPG] Done: {len(open_channels)} channels, {len(open_programmes)} programmes "
            f"-> {', '.join(f.name for f in open_files)}"
        )

    if args.source in ("all", "worldwide"):
        world_summary, world_count = build_worldwide_epg(
            out_dir,
            now_utc=now_utc,
            days_past=args.worldwide_days_past,
            days_future=args.worldwide_days_future,
            generated_date=generated_date,
        )
        if world_count < args.min_channels:
            print(
                f"[ERROR] Worldwide produced only {world_count} channels "
                f"(minimum {args.min_channels})",
                file=sys.stderr,
            )
            return 1
        manifest["datasets"]["worldwide"] = world_summary
        print(
            f"[Worldwide] Done: {world_summary['channels']} channels, "
            f"{world_summary['programmes']} programmes "
            f"({world_summary['regions_succeeded']}/{world_summary['regions_configured']} regions, "
            f"{world_summary['exact_feed_matched']}/{world_summary['exact_feed_total']} exact @feed IDs) "
            "-> worldwide.xml.gz"
        )


    manifest_path = out_dir / "manifest.json"
    atomic_write_bytes(manifest_path, (json.dumps(manifest, indent=2) + "\n").encode("utf-8"))
    print(f"[Manifest] Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
