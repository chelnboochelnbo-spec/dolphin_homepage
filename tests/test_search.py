import json
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
from render_search import (public_events, relevant_events, schema_business,
                           static_event_list, render_sitemap, static_week, static_tonight,
                           operating_snapshot, event_lastmods, SITEMAP_NS)

class SearchDiscoveryTests(unittest.TestCase):
    def test_metadata_uses_calendar_and_filters_unpublished_events(self):
        ops = json.loads((ROOT / "data/operations.json").read_text(encoding="utf-8"))
        today = date(2026, 12, 19)
        base = {"date": "2026-12-21", "status": "published", "title": "Jazz & <Session>",
                "charge": "Charge ¥2,000 2Drink Order", "open": "19:00", "start": "20:00"}
        events = [
            dict(base, id="2026-12-21_fixture"),
            dict(base, id="2026-12-21_draft", status="draft"),
            dict(base, id="2026-12-21_cancelled", cancelled=True),
            dict(base, id="2027-01-01_closed", date="2027-01-01"),
            dict(base, id="2026-12-21_tombstoned", title="Removed"),
        ]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "data/publication_tombstones.json").write_text(json.dumps(
                {"events": [{"event_id": events[-1]["id"], "date": base["date"], "title": "Removed"}]}))
            for e in events:
                page = root / "events" / e["id"] / "index.html"
                page.parent.mkdir(parents=True)
                page.touch()
            published = public_events(events, root)
            self.assertEqual([e["id"] for e in published], [events[0]["id"], events[3]["id"]])
            self.assertEqual(relevant_events(published, ops, today, root), [events[0]])
            schema = schema_business("en", ops, published, today)
            self.assertEqual(schema["openingHoursSpecification"][0]["dayOfWeek"],
                             ["Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"])
            special = {s["validFrom"]: s for s in schema["specialOpeningHoursSpecification"]}
            self.assertEqual(special["2026-12-21"]["opens"], "19:00")
            self.assertEqual(special["2027-01-01"]["opens"], "00:00")
            self.assertNotIn("2027-01-29", special)
            static = static_event_list(published, ops, today, root)
            self.assertIn("Jazz &amp; &lt;Session&gt;", static)
            self.assertIn("2-drink minimum", static)
            self.assertNotIn("2027-01-01_closed", static)
            xml = ET.fromstring(render_sitemap(published, ops, today, root))
            urls = [node.text for node in xml.findall(f".//{{{SITEMAP_NS}}}loc")]
            self.assertEqual(len(urls), len(set(urls)))
            self.assertEqual(len([url for url in urls if "/events/" in url]), 1)
            self.assertIn("/events/2026-12-21_fixture/", "\n".join(urls))

    def test_sitemap_only_includes_current_canonical_generated_artist_pages(self):
        ops = json.loads((ROOT / "data/operations.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "data/artists.json").write_text(json.dumps({"artists": [
                {"id": "active"}, {"id": "missing"}, {"id": "wrong-canonical"},
                {"id": "noindex"}, {"id": "not-generated"}, {"id": "googlebot"}]}))
            for artist_id in ("active", "wrong-canonical", "noindex", "not-generated", "stale", "googlebot"):
                page = root / "artists" / artist_id / "index.html"
                page.parent.mkdir(parents=True)
                canonical_id = "active" if artist_id == "wrong-canonical" else artist_id
                marker = "" if artist_id == "not-generated" else "<!-- GENERATED: DOLPHIN ARTIST -->"
                robots = '<meta name="robots" content="noindex">' if artist_id == "noindex" else ""
                if artist_id == "active":
                    robots = '<meta name="description" content="None of the above">'
                if artist_id == "googlebot":
                    robots = "<meta content='none' name='googlebot'>"
                page.write_text(f'{marker}<link rel="canonical" href="https://www.bardolphin-kanazawa.com/artists/{canonical_id}/">{robots}')
            xml = ET.fromstring(render_sitemap([], ops, date(2026, 12, 30), root))
            artist_urls = [entry.text for entry in xml.findall(f".//{{{SITEMAP_NS}}}loc")
                           if "/artists/" in entry.text]
            self.assertEqual(artist_urls, ["https://www.bardolphin-kanazawa.com/artists/active/"])


    def test_snapshots_and_lastmod(self):
        ops = json.loads((ROOT / "data/operations.json").read_text(encoding="utf-8"))
        today = date(2026, 12, 27)
        event = {"id": "2026-12-27_fixture", "date": today.isoformat(),
                 "status": "published", "title": "Jazz & <Session>",
                 "open": "19:00", "start": "20:00", "charge": "Charge ¥2,000 2 Order Minimum"}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "data").mkdir()
            (root / "data/search_sitemap_state.json").write_text('{"version":1,"initialized":false,"events":{}}')
            page = root / "events" / event["id"] / "index.html"
            page.parent.mkdir(parents=True)
            page.touch()
            pub = public_events([event, dict(event, id="draft", status="draft", title="Never show draft"),
                                 dict(event, id="cancelled", cancelled=True, title="Never show cancelled")], root)
            en = static_week(pub, ops, today, root, True)
            self.assertEqual(en.count('class="card night-card"'), 7)
            self.assertIn("Jazz &amp; &lt;Session&gt;", en)
            self.assertIn("Doors 19:00 / Starts 20:00", en)
            self.assertIn("2-item minimum", en)
            self.assertIn('data-date="2027-01-01" data-state="closed"', en)
            self.assertNotIn("Never show", en)
            self.assertIn("2026-12-27", static_week(pub, ops, today, root))
            # A synthetic professional hold keeps this test independent of confirmed show dates.
            pending_ops = dict(ops, pro_coming_soon=["2027-02-06"])
            self.assertEqual(operating_snapshot(date(2027, 2, 6), [], pending_ops, root), ("coming-soon", []))
            self.assertEqual(operating_snapshot(date(2027, 1, 1), [], ops, root), ("closed", []))
            html = (ROOT / "index.html").read_text(encoding="utf-8")
            html = static_tonight(html, pub, ops, today, root)
            self.assertIn('data-snapshot-date="2026-12-27"', html)
            self.assertIn('Jazz &amp; &lt;Session&gt;</h2>', html)
            self.assertIn("¥2,000", html)
            self.assertEqual(html, static_tonight(html, pub, ops, today, root))
            self.assertEqual(event_lastmods(pub, ops, today, root), {})
            route = "/events/" + event["id"] + "/"
            changed = [dict(event, charge="Charge ¥2,500")]
            mods = event_lastmods(changed, ops, today, root)
            self.assertEqual(mods, {route: today.isoformat()})
            self.assertEqual(event_lastmods(changed, ops, today, root), mods)
            xml = ET.fromstring(render_sitemap(changed, ops, today, root, mods))
            self.assertEqual([n.text for n in xml.findall(f".//{{{SITEMAP_NS}}}lastmod")], [today.isoformat()])
            self.assertEqual(event_lastmods([], ops, date(2026, 12, 28), root), {})


if __name__ == "__main__":
    unittest.main()
