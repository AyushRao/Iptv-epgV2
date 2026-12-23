# Iptv-epgV2

Automated, clean XMLTV EPG feeds for Indian IPTV channels — supporting both **JioTV Go** (numeric channel IDs) and **Open-EPG India**.

Generated with zero external dependencies using [`scripts/build_epg.py`](scripts/build_epg.py) and automatically refreshed every **12 hours** (`00:00` and `12:00` UTC / `05:30` and `17:30` IST) via GitHub Actions.

---

## Quick Links (Copy & Paste into Your IPTV App)

| Feed | Channel ID Format | Release URL | Recommended For |
| --- | --- | --- | --- |
| **JioTV Go** (`.xml.gz`) | Numeric (`144`, `146`, `291`) | `https://github.com/AyushRao/Iptv-epgV2/releases/download/EpgForGo/epg.xml.gz` | JioTV Go, TiviMate, OTT Navigator |
| **Open-EPG India** (`.xml.gz`) | Domain (`10TV.in`, `AajTak.in`) | `https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml.gz` | TiviMate, Kodi, OTT Navigator (fast/compressed) |
| **Open-EPG India** (`.xml`) | Domain (`10TV.in`, `AajTak.in`) | `https://github.com/AyushRao/Iptv-epgV2/releases/download/OpenEPG/open-epg.xml` | Apps that do not support `.xml.gz` |
| **Legacy `guide.xml`** | Domain (`10TV.in`, `AajTak.in`) | `https://github.com/AyushRao/Iptv-epgV2/releases/download/Epgv1/guide.xml` | Backwards-compatible link for `Epgv1` users (`.gz` also available) |

Each release also includes a `manifest.json` file with build timestamps, channel/programme counts, UTC date coverage, file sizes, and SHA-256 checksums.

---

## Playlist Example

Add `x-tvg-url` to the top line of your `.m3u` playlist:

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

---

## How It Works

### 1. JioTV Go (`epg.xml.gz`)
In `--jiotv-mode auto` (default):
1. Attempts the direct **JioTV Go API** endpoints (`jiotv.data.cdn.jio.com` v3.1 channels + v1.3 EPG). If you run from India or configure the `JIO_PROXY` environment variable / GitHub Actions secret, it pulls straight from JioTV.
2. When JioTV returns HTTP `450` (geo-blocked outside India, including default GitHub Actions runners), it automatically falls back to merging:
   - **`epgshare01` IN1** (4-day JioTV schedule) remapped to exact **numeric JioTV channel IDs** using `jiodata.json`, `iptv-org/epg`'s `jiotv.com.channels.xml`, and `mitthu786/tvepg`
   - **`mitthu786/tvepg` JioTV EPG** (adds extra channels and `catchup-id` attributes)

### 2. Open-EPG India (`open-epg.xml.gz` / `open-epg.xml`)
- Downloads `https://www.open-epg.com/files/india.xml.gz`
- Validates XML, normalizes timestamps to UTC (`+0000`), strips redundant `.in` suffixes from `<display-name>` while keeping original `<channel id>` intact
- Drops stale programmes and deduplicates `(channel, start)` entries

### Optimizations & Improvements Over the Original Releases
- **Automated 12-hour rebuilds** via GitHub Actions (previously manual uploads)
- **Much smaller Open-EPG / `guide.xml` output** (~20 MB XML / ~1.5 MB `.gz` vs the old 143 MB multi-language bloat)
- **More JioTV channels & multi-day coverage** (combines 4-day IN1 feed + mitthu786 catch-up backfill)
- **UTC timestamp normalization**, `https://` icon upgrades, deduplicated icons, and removal of bogus numeric-only `<category>` codes
- **Zero external dependencies** (pure Python 3 stdlib) with unit tests and atomic file writes

---

## Run Locally

Requires Python 3.10+.

```bash
# Run unit tests
python3 -m unittest discover -s tests -v

# Build both EPG feeds into ./dist
python3 scripts/build_epg.py --source both --out-dir dist

# Build only JioTV Go (using an Indian HTTP proxy if needed)
JIO_PROXY=http://your-proxy:port python3 scripts/build_epg.py --source jiotv --jiotv-mode auto

# Build only Open-EPG India (compressed only)
python3 scripts/build_epg.py --source open-epg --skip-uncompressed
```

---

## Disclaimer

This repository only aggregates publicly available Electronic Program Guide (TV schedule metadata) and does **not** host, proxy, or distribute any video streams.
