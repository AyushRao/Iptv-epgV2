<div align="center">

<img src="docs/og-preview.jpg" alt="Iptv-epgV2 Banner" width="760" />

# 📺 Iptv-epgV2

**Free, auto-updated XMLTV TV guides for Indian IPTV — ready for JioTV Go and Open-EPG.**

[![Website](https://img.shields.io/badge/website-ayushrao.github.io-06b6d4)](https://ayushrao.github.io/Iptv-epgV2/)
[![Update EPG Releases](https://github.com/AyushRao/Iptv-epgV2/actions/workflows/update-epg.yml/badge.svg)](https://github.com/AyushRao/Iptv-epgV2/actions/workflows/update-epg.yml)
[![Latest Release](https://img.shields.io/github/v/release/AyushRao/Iptv-epgV2?label=latest&color=blue)](https://github.com/AyushRao/Iptv-epgV2/releases)
[![Refresh Schedule](https://img.shields.io/badge/updates-every%2012h-success)](#how-it-works)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

*One-click copy page: **[ayushrao.github.io/Iptv-epgV2](https://ayushrao.github.io/Iptv-epgV2/)** · AI index: [`llms.txt`](https://ayushrao.github.io/Iptv-epgV2/llms.txt)*

*Paste one link into your IPTV player and get schedules, descriptions, categories, logos, and catch-up metadata — refreshed automatically at **05:30 IST** and **17:30 IST**.*

</div>

---

## 🔗 Copy-Paste EPG Links

### 1. JioTV Go (Recommended for JioTV / Numeric IDs)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/EpgForGo/epg.xml.gz
```

### 2. Open-EPG India (Compressed — Fastest)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml.gz
```

### 3. Open-EPG India (Uncompressed XML)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml
```

### 4. Legacy `Epgv1` Link (Kept for Backwards Compatibility)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/Epgv1/guide.xml
```
*(A compressed `guide.xml.gz` is also attached to the `Epgv1` release.)*

---

## 📊 Feed Comparison

| Feed | Release Tag | Channel ID Format | Coverage | Typical Size | Best For |
| --- | --- | --- | --- | ---: | --- |
| **JioTV Go** | [`EpgForGo`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/EpgForGo) | Numeric (`144`, `146`, `291`) | ~1,143 channels · 112k+ programmes · 4–5 days | ~2.9 MB `.gz` | JioTV Go, TiviMate, OTT Navigator |
| **Open-EPG India** | [`OpenEPG`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/OpenEPG) | Domain (`10TV.in`, `AajTak.in`) | ~836 channels · 69k+ programmes · 3–4 days | ~1.3 MB `.gz` / ~18 MB `.xml` | General Indian M3U playlists, Kodi, TiviMate |
| **Legacy `guide.xml`** | [`Epgv1`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/Epgv1) | Domain (`10TV.in`, `AajTak.in`) | Mirror of Open-EPG India | ~1.3 MB `.gz` / ~18 MB `.xml` | Existing setups using the old `Epgv1` URL |

Every release includes a **`manifest.json`** file with the build timestamp, exact channel/programme counts, UTC date range, file sizes, and SHA-256 checksums.

---

## 🚀 Setup Guide

### M3U Playlist Header
Add `x-tvg-url` to the first line of your `.m3u` playlist and match each channel's `tvg-id`:

```m3u
#EXTM3U x-tvg-url="https://github.com/AyushRao/Iptv-epgV2/releases/download/EpgForGo/epg.xml.gz"
#EXTINF:-1 tvg-id="144" group-title="Entertainment",Colors HD
http://localhost:5001/live/144.m3u8
```

For Open-EPG:

```m3u
#EXTM3U x-tvg-url="https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml.gz"
#EXTINF:-1 tvg-id="AajTak.in" group-title="News",Aaj Tak
https://example.com/stream.m3u8
```

### App Instructions
- **JioTV Go:** Uses numeric JioTV channel IDs (`144`, `146`, `291`). Download or point your IPTV client to the `EpgForGo/epg.xml.gz` URL alongside your JioTV Go playlist.
- **TiviMate:** *Settings → EPG → EPG sources → Add source* → paste the `.xml.gz` URL → set **Update interval** to `12 hours`.
- **OTT Navigator:** *Settings → Provider / EPG → Add EPG source* → paste the `.xml.gz` URL → reload guide.
- **Kodi (PVR IPTV Simple Client):** *Add-ons → My add-ons → PVR clients → PVR IPTV Simple Client → Configure → EPG* → set **Location** to `Remote path` and paste the `.xml.gz` URL.

> **Tip:** Always prefer `.xml.gz` over `.xml` on TV sticks and phones — it downloads ~10–15× faster and uses far less memory.

---

## ⚙️ How It Works

The entire pipeline lives in [`scripts/build_epg.py`](scripts/build_epg.py) (pure Python 3 standard library — zero `pip` installs) and runs every **12 hours** (`00:00` and `12:00` UTC) via [`.github/workflows/update-epg.yml`](.github/workflows/update-epg.yml):

1. **JioTV Go (`epg.xml.gz`)**
   - In `--jiotv-mode auto` (default), it first tries the direct **JioTV Go API** (`jiotv.data.cdn.jio.com` v3.1 channels + v1.3 EPG). Configure the optional `JIO_PROXY` secret/env var to pull directly through an Indian proxy.
   - When JioTV returns **HTTP `450`** (geo-blocked outside India, including default GitHub Actions runners), it automatically merges:
     - **`epgshare01` IN1** (4-day JioTV schedule) remapped to exact numeric JioTV channel IDs via `jiodata.json`, `iptv-org/epg`'s `jiotv.com.channels.xml`, and `mitthu786/tvepg`
     - **`mitthu786/tvepg` JioTV EPG** (adds extra channels and `catchup-id` attributes)
2. **Open-EPG India (`open-epg.xml.gz` / `open-epg.xml` / `guide.xml`)**
   - Fetches `https://www.open-epg.com/files/india.xml.gz`, normalizes timestamps to UTC (`+0000`), cleans trailing `.in` suffixes from `<display-name>` while keeping original `<channel id>` intact, and prunes empty channels.
3. **Quality & Safety Checks**
   - Normalizes all timestamps to UTC (`+0000`), upgrades `http://jiotv.catchup.cdn.jio.com/` icon URLs to `https://`, strips duplicate `<icon>` tags and numeric-only bogus `<category>` codes, deduplicates `(channel, start)` keeping the richest metadata, writes files atomically, and validates the generated XMLTV before publishing.

### What Improved Over V2.0
- **Automated 12-hour releases** via GitHub Actions (replaces manual uploads).
- **8× smaller `guide.xml` / Open-EPG** (~18 MB XML / ~1.3 MB `.gz` vs the old 143 MB multi-language dump).
- **Richer JioTV Go guide** (1,143 channels & 4–5 days vs 1,049 channels & 2 days, plus `catchup-id` support).
- **Tested & reproducible** (`tests/test_build_epg.py` + SHA-256 checksums in `manifest.json`).

---

## 🛠️ Run Locally

Requires **Python 3.10+**. No extra packages needed.

```bash
# Run unit tests
python3 -m unittest discover -s tests -v

# Build both JioTV Go and Open-EPG guides into ./dist
python3 scripts/build_epg.py --source both --out-dir dist

# Build JioTV Go using an Indian HTTP proxy
JIO_PROXY=http://your-proxy:port python3 scripts/build_epg.py --source jiotv --jiotv-mode auto

# Build Open-EPG India only (compressed)
python3 scripts/build_epg.py --source open-epg --skip-uncompressed

# Also emit guide.xml / guide.xml.gz aliases for Epgv1
python3 scripts/build_epg.py --source open-epg --emit-guide-alias
```

---

## ❓ Troubleshooting

- **Shows appear empty ("No information"):** Confirm your playlist `tvg-id` matches the feed format — numeric IDs (`144`) for `EpgForGo`, domain IDs (`AajTak.in`) for `OpenEPG` / `Epgv1`.
- **Guide times look shifted:** All timestamps are normalized to **UTC (`+0000`)**. Most apps convert automatically; if not, set your app's EPG time offset (e.g. `+05:30` for IST).
- **Using VLC?** VLC plays M3U streams but does not render an XMLTV EPG grid — use **TiviMate**, **OTT Navigator**, or **Kodi**.
- **Stale schedule?** Ensure your IPTV app refreshes EPG every **12–24 hours**.

---

## ⚖️ Disclaimer & Credits

This repository only aggregates publicly available Electronic Program Guide (TV schedule metadata) and does **not** host, proxy, or distribute any video streams.

Upstream schedule & mapping sources: [JioTV Go](https://github.com/JioTV-Go/jiotv_go), [Open-EPG](https://www.open-epg.com/), [epgshare01](https://epgshare01.online/), [mitthu786/tvepg](https://github.com/mitthu786/tvepg), and [iptv-org/epg](https://github.com/iptv-org/epg).
