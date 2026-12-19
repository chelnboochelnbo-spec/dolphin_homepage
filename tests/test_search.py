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
                           static_event_list, render_sitemap, SITEMAP_NS)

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

if __name__ == "__main__":
    unittest.main()
