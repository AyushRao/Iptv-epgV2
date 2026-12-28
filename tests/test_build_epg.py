#!/usr/bin/env python3
"""Unit tests for scripts/build_epg.py."""

from __future__ import annotations

import datetime as dt
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build_epg as be  # noqa: E402


class TestHelpers(unittest.TestCase):
    def test_normalize_name(self) -> None:
        self.assertEqual(be.normalize_name("Colors HD"), "colorshd")
        self.assertEqual(be.normalize_name("CNBC-TV18 Prime!"), "cnbctv18prime")
        self.assertEqual(be.normalize_name("  Star  Plus+ "), "starplus")

    def test_clean_open_epg_name(self) -> None:
        self.assertEqual(be.clean_open_epg_name("10 TV.in"), "10 TV")
        self.assertEqual(be.clean_open_epg_name("Star Plus.IN"), "Star Plus")
        self.assertEqual(be.clean_open_epg_name("BBC One.uk"), "BBC One")
        self.assertEqual(be.clean_open_epg_name("ZDF.de"), "ZDF")
        self.assertEqual(be.clean_open_epg_name("Example.com"), "Example.com")
        self.assertEqual(be.clean_open_epg_name("BBC World"), "BBC World")
        self.assertEqual(be.clean_open_epg_name(".in"), ".in")

    def test_upgrade_jio_url(self) -> None:
        self.assertEqual(
            be.upgrade_jio_url("http://jiotv.catchup.cdn.jio.com/dare_images/images/a.png"),
            "https://jiotv.catchup.cdn.jio.com/dare_images/images/a.png",
        )
        self.assertEqual(
            be.upgrade_jio_url("https://example.com/logo.png"),
            "https://example.com/logo.png",
        )

    def test_parse_xmltv_time(self) -> None:
        ist = be.parse_xmltv_time("20261223000000 +0530")
        self.assertEqual(ist, dt.datetime(2026, 12, 22, 18, 30, 0, tzinfo=dt.timezone.utc))

        utc = be.parse_xmltv_time("20261223120000 +0000")
        self.assertEqual(utc, dt.datetime(2026, 12, 23, 12, 0, 0, tzinfo=dt.timezone.utc))

        naive = be.parse_xmltv_time("20261223120000")
        self.assertEqual(naive, dt.datetime(2026, 12, 23, 12, 0, 0, tzinfo=dt.timezone.utc))

        self.assertIsNone(be.parse_xmltv_time(""))
        self.assertIsNone(be.parse_xmltv_time("not-a-date"))

    def test_clean_category(self) -> None:
        self.assertEqual(be.clean_category("178", "Business News"), "Business News")
        self.assertEqual(be.clean_category("178"), "")
        self.assertEqual(be.clean_category("Drama", "Fallback"), "Drama")
        self.assertEqual(be.clean_category(None, "Sports"), "Sports")

    def test_parse_xml_bytes_strips_bom(self) -> None:
        raw = b'\xef\xbb\xbf<?xml version="1.0" encoding="UTF-8"?><tv><channel id="1"/></tv>'
        root = be.parse_xml_bytes(raw)
        self.assertEqual(root.tag, "tv")
        self.assertEqual(len(root.findall("channel")), 1)


class TestIdMappingAndDedupe(unittest.TestCase):
    def test_jio_id_lookups_and_mapping(self) -> None:
        jiodata = [
            {
                "channel_id": 144,
                "channel_name": "Colors HD",
                "channelCategoryId": "Entertainment",
                "logoUrl": "https://jiotv.catchup.cdn.jio.com/dare_images/images/Colors_HD.png",
            }
        ]
        iptv_xml = (
            b'<site><channel site_id="143" xmltv_id="">CNBC Tv18 Prime HD</channel></site>'
        )
        mitthu_root = ET.fromstring(
            '<tv><channel id="3188"><display-name>Shesh Khabar</display-name></channel></tv>'
        )
        by_logo, by_name, id_cat = be.build_jio_id_lookups(jiodata, iptv_xml, mitthu_root)

        self.assertEqual(id_cat["144"], "Entertainment")
        self.assertEqual(
            be.map_in1_channel_to_jio_id(
                "Colors Renamed",
                ["https://jiotv.catchup.cdn.jio.com/dare_images/images/Colors_HD.png"],
                by_logo,
                by_name,
            ),
            "144",
        )
        self.assertEqual(
            be.map_in1_channel_to_jio_id("CNBC TV18 Prime HD", [], by_logo, by_name),
            "143",
        )
        self.assertEqual(
            be.map_in1_channel_to_jio_id("Shesh Khabar", [], by_logo, by_name),
            "3188",
        )
        self.assertIsNone(
            be.map_in1_channel_to_jio_id("Unknown Channel", [], by_logo, by_name)
        )

    def test_filter_and_dedupe_merges_richest_fields(self) -> None:
        now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
        t0 = dt.datetime(2026, 12, 23, 11, 0, tzinfo=dt.timezone.utc)
        t1 = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
        stale_start = now - dt.timedelta(days=5)
        stale_stop = now - dt.timedelta(days=4)
        far_start = now + dt.timedelta(days=10)
        far_stop = now + dt.timedelta(days=10, hours=1)

        progs = [
            be.ProgrammeEntry("144", t0, t1, "Show A", desc="Short", category=""),
            be.ProgrammeEntry(
                "144",
                t0,
                t1,
                "Show A",
                desc="A much richer description",
                category="Drama",
                icon="https://img/a.jpg",
                catchup_id="261223144001",
            ),
            be.ProgrammeEntry("144", stale_start, stale_stop, "Old Show"),
            be.ProgrammeEntry("144", far_start, far_stop, "Far Show"),
            be.ProgrammeEntry("144", t1, t0, "Inverted Show"),
        ]
        result = be.filter_and_dedupe_programmes(
            progs, now_utc=now, days_past=1, days_future=7
        )
        self.assertEqual(len(result), 1)
        merged = result[0]
        self.assertEqual(merged.desc, "A much richer description")
        self.assertEqual(merged.category, "Drama")
        self.assertEqual(merged.icon, "https://img/a.jpg")
        self.assertEqual(merged.catchup_id, "261223144001")

    def test_render_xmltv_valid_and_sorted(self) -> None:
        channels = {
            "200": be.ChannelEntry("200", "B & C", ["https://x/1.png", "https://x/1.png"]),
            "10": be.ChannelEntry("10", "A <TV>", ["https://x/2.png"]),
        }
        t0 = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
        t1 = dt.datetime(2026, 12, 23, 12, 30, tzinfo=dt.timezone.utc)
        progs = [
            be.ProgrammeEntry("200", t0, t1, "News & Views", desc="Live", category="News"),
            be.ProgrammeEntry("10", t0, t1, "Movie", catchup_id="999"),
        ]
        xml_bytes = be.render_xmltv(
            channels,
            progs,
            generator_name="TestGen",
            generated_date="20261223",
            include_lang=True,
        )
        root = ET.fromstring(xml_bytes)
        self.assertEqual([c.get("id") for c in root.findall("channel")], ["10", "200"])
        # Duplicate icon removed
        self.assertEqual(len(root.findall("channel")[1].findall("icon")), 1)
        p_elems = root.findall("programme")
        self.assertEqual([p.get("channel") for p in p_elems], ["10", "200"])
        self.assertEqual(p_elems[0].get("catchup-id"), "999")
        self.assertEqual(p_elems[1].findtext("title"), "News & Views")
        self.assertEqual(p_elems[1].find("title").get("lang"), "en")


class TestWorldwideMerge(unittest.TestCase):
    def test_merge_preserves_dtd_order_and_dedupes(self) -> None:
        import gzip
        import tempfile

        now = dt.datetime(2026, 12, 23, 12, 0, tzinfo=dt.timezone.utc)
        feed_a = (
            b'<tv>'
            b'<channel id="BBCOne.uk"><display-name>BBC One.uk</display-name>'
            b'<icon src="http://dtil.tmsimg.com/assets/bbc.png"/></channel>'
            b'<channel id="Empty.uk"><display-name>Empty.uk</display-name></channel>'
            b'<programme channel="BBCOne.uk" start="20261223120000 +0000" stop="20261223130000 +0000">'
            b'<title>News</title></programme>'
            b'<programme channel="BBCOne.uk" start="20261220120000 +0000" stop="20261220130000 +0000">'
            b'<title>Old News</title></programme>'
            b'</tv>'
        )
        feed_b = (
            b'<tv>'
            b'<channel id="BBCOne.uk"><display-name>Duplicate</display-name></channel>'
            b'<channel id="AajTak.in"><display-name>Aaj Tak.in</display-name></channel>'
            b'<programme channel="AajTak.in" start="20261223130000 +0000" stop="20261223140000 +0000">'
            b'<title>Headlines</title></programme>'
            b'</tv>'
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_gz = Path(tmp) / "worldwide.xml.gz"
            stats = be.build_worldwide_xmltv_from_bytes(
                [("UK", feed_a), ("IN", feed_b)],
                out_gz,
                now_utc=now,
                days_past=0,
                days_future=3,
                generated_date="20261223",
            )
            self.assertEqual(stats["channels"], 2)
            self.assertEqual(stats["programmes"], 2)
            with gzip.open(out_gz, "rb") as f:
                root = ET.fromstring(f.read())
            tags = [el.tag for el in root]
            # Strict XMLTV DTD order: all channels before all programmes
            self.assertEqual(tags, ["channel", "channel", "programme", "programme"])
            ids = [el.get("id") for el in root.findall("channel")]
            self.assertEqual(ids, ["BBCOne.uk", "AajTak.in"])
            self.assertEqual(root.findall("channel")[0].findtext("display-name"), "BBC One")
            self.assertEqual(
                root.findall("channel")[0].find("icon").get("src"),
                "https://dtil.tmsimg.com/assets/bbc.png",
            )


class TestIptvOrgCategory(unittest.TestCase):
    def test_parse_iptv_org_m3u_and_normalize(self) -> None:
        m3u = (
            '#EXTM3U x-tvg-url="https://epg.kanya.io/us/guide.xml.gz"\n'
            '#EXTINF:-1 tvg-id="AajTak.in@SD" tvg-logo="https://img/aaj.png" group-title="News",Aaj Tak (720p) [Geo-blocked]\n'
            "https://example.com/aaj.m3u8\n"
            '#EXTINF:-1 tvg-id="BBCOne.uk@HD" tvg-logo="https://img/bbc.png" group-title="General",BBC One HD (1080p)\n'
            "https://example.com/bbc.m3u8\n"
        )
        meta, by_cc = be.parse_iptv_org_m3u(m3u)
        self.assertEqual(meta["AajTak.in@SD"], ("Aaj Tak", "https://img/aaj.png"))
        self.assertEqual(meta["BBCOne.uk@HD"], ("BBC One HD", "https://img/bbc.png"))
        self.assertIn("AajTak.in@SD", by_cc[("in", "aajtak")])
        self.assertIn("BBCOne.uk@HD", by_cc[("uk", "bbcone")])
        self.assertEqual(be.normalize_m3u_match_name("BBC One HD (1080p) [Geo-blocked]"), "bbcone")

    def test_build_mjh_mappings(self) -> None:
        guides = [
            {"site": "i.mjh.nz", "channel": "ABCKids.au", "feed": "Sydney", "site_id": "au/Sydney/epg#mjh-abc-kids"},
            {"site": "i.mjh.nz", "channel": "NotInM3u.us", "feed": "SD", "site_id": "Plex/us#123"},
            {"site": "other.tv", "channel": "ABCKids.au", "feed": "Sydney", "site_id": "x#y"},
        ]
        res = be.build_mjh_mappings(guides, {"ABCKids.au@Sydney"})
        self.assertEqual(res, {"au/Sydney/epg": {"mjh-abc-kids": ["ABCKids.au@Sydney"]}})

    def test_emit_remapped_from_root(self) -> None:
        import io

        now = dt.datetime(2026, 12, 28, 12, 0, tzinfo=dt.timezone.utc)
        root = ET.fromstring(
            '<tv>'
            '<channel id="mjh-bbc"><display-name>BBC One</display-name>'
            '<icon src="http://dtil.tmsimg.com/assets/bbc.png"/></channel>'
            '<channel id="mjh-dup"><display-name>Already Covered</display-name></channel>'
            '<programme channel="mjh-bbc" start="20261228130000 +0000" stop="20261228140000 +0000">'
            '<title>News</title></programme>'
            '<programme channel="mjh-dup" start="20261228130000 +0000" stop="20261228140000 +0000">'
            '<title>Skip Me</title></programme>'
            '</tv>'
        )
        m3u_meta = {
            "BBCOne.uk@HD": ("BBC One HD", ""),
            "Dup.uk@SD": ("Dup", ""),
        }
        covered = {"Dup.uk@SD"}
        ch_buf, pr_buf = io.BytesIO(), io.BytesIO()
        ach, apr, ms, me = be._emit_remapped_from_root(
            root,
            lambda sid, _dn: ["BBCOne.uk@HD"] if sid == "mjh-bbc" else ["Dup.uk@SD"],
            m3u_meta,
            covered,
            ch_buf,
            pr_buf,
            now_utc=now,
            days_past=0,
            days_future=2,
        )
        self.assertEqual((ach, apr), (1, 1))
        self.assertIn("BBCOne.uk@HD", covered)
        self.assertIn(b'https://dtil.tmsimg.com/assets/bbc.png', ch_buf.getvalue())
        self.assertIn(b'channel="BBCOne.uk@HD"', pr_buf.getvalue())
        self.assertNotIn(b"Skip Me", pr_buf.getvalue())
        self.assertIsNotNone(ms)
        self.assertIsNotNone(me)


if __name__ == "__main__":
    unittest.main()
