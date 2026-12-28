<div align="center">

<img src="docs/og-preview.jpg" alt="Iptv-epgV2 Banner" width="760" />

# 📺 Iptv-epgV2

**Free, auto-updated XMLTV TV guides for Indian & Worldwide IPTV — JioTV Go, Open-EPG India, and 28 global regions.**

[![Website](https://img.shields.io/badge/website-ayushrao.github.io-007a82)](https://ayushrao.github.io/Iptv-epgV2/)
[![Update EPG Releases](https://github.com/AyushRao/Iptv-epgV2/actions/workflows/update-epg.yml/badge.svg)](https://github.com/AyushRao/Iptv-epgV2/actions/workflows/update-epg.yml)
[![Latest Release](https://img.shields.io/github/v/release/AyushRao/Iptv-epgV2?label=latest&color=007a82)](https://github.com/AyushRao/Iptv-epgV2/releases)
[![Refresh Schedule](https://img.shields.io/badge/updates-every%2012h-success)](#how-it-works)
[![License: MIT](https://img.shields.io/badge/license-MIT-yellow.svg)](LICENSE)

*One-click copy page: **[ayushrao.github.io/Iptv-epgV2](https://ayushrao.github.io/Iptv-epgV2/)** · AI index: [`llms.txt`](https://ayushrao.github.io/Iptv-epgV2/llms.txt)*

*Paste one link into your IPTV player and get schedules, descriptions, categories, logos, and catch-up metadata — refreshed automatically at **05:30 IST** and **17:30 IST**.*

</div>

---

## 🔗 Copy-Paste EPG Links

### 1. JioTV Go (Numeric IDs + Catch-Up)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/EpgForGo/epg.xml.gz
```

### 2. Open-EPG India (Compressed — Fastest)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml.gz
```

### 3. Worldwide EPG (28 Regions · 6 Continents)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/Worldwide/worldwide.xml.gz
```

### 4. Open-EPG India (Uncompressed XML)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml
```

### 5. Legacy `Epgv1` Link (Kept for Backwards Compatibility)
```text
https://github.com/AyushRao/Iptv-epgV2/releases/download/Epgv1/guide.xml
```
*(A compressed `guide.xml.gz` is also attached to the `Epgv1` release.)*

---

## 📊 Feed Comparison

| Feed | Release Tag | Channel ID Format | Coverage | Typical Size | Best For |
| --- | --- | --- | --- | ---: | --- |
| **JioTV Go** | [`EpgForGo`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/EpgForGo) | Numeric (`144`, `146`, `291`) | ~1,143 channels · 112k+ programmes · 4–5 days | ~2.9 MB `.gz` | JioTV Go, TiviMate, OTT Navigator |
| **Open-EPG India** | [`OpenEPG`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/OpenEPG) | Domain (`10TV.in`, `AajTak.in`) | ~836 channels · 69k+ programmes · 3–4 days | ~1.3 MB `.gz` / ~18 MB `.xml` | Indian M3U playlists, Kodi, TiviMate |
| **Worldwide (28 regions)** | [`Worldwide`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/Worldwide) | Domain + `@SD`/`@HD` (`.us2`, `.uk`, `.in`, `@SD`, `@HD`) | ~12,607 channels · 598k+ programmes · 2–3 days | ~22.2 MB `.gz` | Global M3U playlists, international sports, FAST & news |
| **Legacy `guide.xml`** | [`Epgv1`](https://github.com/AyushRao/Iptv-epgV2/releases/tag/Epgv1) | Domain (`10TV.in`, `AajTak.in`) | Mirror of Open-EPG India | ~1.3 MB `.gz` / ~18 MB `.xml` | Existing setups using the old `Epgv1` URL |

Every release includes a **`manifest.json`** file with the build timestamp, exact channel/programme counts, UTC date range, file sizes, and SHA-256 checksums.

### Worldwide EPG Coverage (28 Regions + Exact `@feed` IDs)
- **North America:** United States (`US2` national channels + `US Sports` — skips the bloated 43 MB local-affiliate dump), Canada
- **Europe:** UK, Ireland, Germany, France, Spain, Italy, Netherlands, Portugal, Turkey
- **South Asia:** India, Pakistan
- **Middle East:** UAE, Saudi Arabia, Qatar
- **Asia-Pacific:** Australia, New Zealand, Singapore, Malaysia, Indonesia, Japan, South Korea
- **Latin America & Africa:** Brazil, Mexico, Argentina, South Africa
- **Exact `@feed` IDs (`@SD`, `@HD`, `@Sydney`, etc.):** Automatically enriched with 28 `i.mjh.nz` feeds (PlutoTV, Plex, Roku, SamsungTVPlus, SkyGo, AU regions, MeTV), `epg.kanya.io` US, and single-pass normalized matching across the 28 regional feeds (**2,343 / 11,124** exact matches = **21.1%** on category-style global playlists — up from 4.2% with US-only guides).

---

## 🚀 Setup Guide

### M3U Playlist Header
Add `x-tvg-url` to the first line of your `.m3u` playlist and match each channel's `tvg-id`:

```m3u
#EXTM3U x-tvg-url="https://github.com/AyushRao/Iptv-epgV2/releases/download/EpgForGo/epg.xml.gz"
#EXTINF:-1 tvg-id="144" group-title="Entertainment",Colors HD
http://localhost:5001/live/144.m3u8
```

For Worldwide:

```m3u
#EXTM3U x-tvg-url="https://github.com/AyushRao/Iptv-epgV2/releases/download/Worldwide/worldwide.xml.gz"
#EXTINF:-1 tvg-id="BBCOne.uk" group-title="UK",BBC One
https://example.com/stream.m3u8
```

### App Instructions
- **JioTV Go:** Uses numeric JioTV channel IDs (`144`, `146`, `291`). Point your IPTV client to `EpgForGo/epg.xml.gz`.
- **TiviMate:** *Settings → EPG → EPG sources → Add source* → paste the `.xml.gz` URL → set **Update interval** to `12 hours`.
- **OTT Navigator:** *Settings → Provider / EPG → Add EPG source* → paste the `.xml.gz` URL → reload guide.
- **Kodi (PVR IPTV Simple Client):** *Add-ons → My add-ons → PVR clients → PVR IPTV Simple Client → Configure → EPG* → set **Location** to `Remote path` and paste the `.xml.gz` URL.

> **Tip:** Always prefer `.xml.gz` over `.xml` on TV sticks and phones — it downloads ~10–15× faster and uses far less memory.

---

## ⚙️ How It Works

The entire pipeline lives in [`scripts/build_epg.py`](scripts/build_epg.py) (pure Python 3 standard library — zero `pip` installs) and runs every **12 hours** (`00:00` and `12:00` UTC) via [`.github/workflows/update-epg.yml`](.github/workflows/update-epg.yml):

1. **JioTV Go (`epg.xml.gz`):** Tries direct JioTV Go API (v3.1/v1.3, optional `JIO_PROXY`) first; falls back automatically when HTTP `450` geo-blocked to `epgshare01` IN1 (remapped to numeric JioTV IDs) + `mitthu786/tvepg` (extra channels + `catchup-id`).
2. **Open-EPG India (`open-epg.xml.gz` / `open-epg.xml` / `guide.xml`):** Fetches `open-epg.com/files/india.xml.gz`, normalizes timestamps to UTC, cleans trailing `.in` suffixes from `<display-name>`, and prunes empty channels.
3. **Worldwide (`worldwide.xml.gz`):** Streams 28 global feeds plus 28 `i.mjh.nz` feeds and `epg.kanya.io` US one at a time to keep peak memory small, preserves strict XMLTV DTD ordering (all `<channel>` before all `<programme>`), adds exact `@SD`/`@HD` feed-ID aliases in a single pass, upgrades legacy `http://` Jio/TMS icons to `https://`, and keeps output lean (~22.2 MB `.gz`).

---

## 🛠️ Run Locally

Requires **Python 3.10+**. No extra packages needed.

```bash
# Run unit tests
python3 -m unittest discover -s tests -v

# Build all three feeds (JioTV Go + Open-EPG India + Worldwide)
python3 scripts/build_epg.py --source all --out-dir dist

# Build JioTV Go + Open-EPG India only
python3 scripts/build_epg.py --source both --out-dir dist

# Build Worldwide only (customize window)
python3 scripts/build_epg.py --source worldwide --worldwide-days-past 0 --worldwide-days-future 3

# Build JioTV Go using an Indian HTTP proxy
JIO_PROXY=http://your-proxy:port python3 scripts/build_epg.py --source jiotv --jiotv-mode auto
```

---

## ☕ Support

These EPG feeds are free with no ads. If they saved you time and you'd like to chip in:

- **UPI (India):** `ayushmastagar-1@okaxis` · [Copy UPI ID / open UPI app](https://ayushrao.github.io/Iptv-epgV2/#support)

---

## ⚖️ Disclaimer & Credits

This repository only aggregates publicly available Electronic Program Guide (TV schedule metadata) and does **not** host, proxy, or distribute any video streams.

Upstream schedule & mapping sources: [JioTV Go](https://github.com/JioTV-Go/jiotv_go), [Open-EPG](https://www.open-epg.com/), [epgshare01](https://epgshare01.online/), [mitthu786/tvepg](https://github.com/mitthu786/tvepg), and [iptv-org/epg](https://github.com/iptv-org/epg).
