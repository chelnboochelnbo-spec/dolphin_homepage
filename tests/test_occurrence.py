import json
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
from event_utils import occurrence_status, actual_artist_ids, validate_occurrences
import render_artists as artists
import render_archive as archive
import render_event_pages as pages
from render_search import render_sitemap, SITEMAP_NS

DAY = date(2026, 12, 30)
BASE = "https://www.bardolphin-kanazawa.com"


def event(day="2026-12-29", **updates):
    result = {"id": day + "_synthetic", "date": day, "title": "Synthetic concert",
              "event_type": "live", "status": "published", "start": "20:00",
              "charge": "¥2,000", "performers": [{"name": "Listed artist", "artist_id": "listed"}],
              "flyer": {"status": "missing"}}
    return dict(result, **updates)


def artist(id_, name):
    return {"id": id_, "artist_name": name, "artist_name_en": "", "instrument": "Piano",
            "photo": "", "profile": "", "website": "", "instagram": "", "youtube": "", "appearances": []}


class ActualOccurrenceTests(unittest.TestCase):
    def test_unknown_explicit_unknown_or_no_record(self):
        self.assertEqual(occurrence_status(event(), DAY), "unknown")
        self.assertEqual(occurrence_status(event(occurrence={"status":"unknown"}), DAY), "unknown")
        self.assertEqual(actual_artist_ids(event(), DAY), ())
        self.assertEqual(actual_artist_ids(event(occurrence={"status":"held"}), DAY), ())

    def test_date_validation_including_multiday_end(self):
        for e in [event("2026-12-30"), event("2026-12-31"), event(end_date="2026-12-30")]:
            for status in ["held", "cancelled"]:
                with self.subTest(e=e, status=status), self.assertRaises(ValueError):
                    occurrence_status(dict(e, occurrence={"status":status}), DAY)
        self.assertEqual(occurrence_status(event(end_date="2026-12-29", occurrence={"status":"held"}), DAY), "held")

    def test_strict_public_contract(self):
        for value in [None, {}, {"status":"wrong"}, {"status":"held","evidence":"internal"},
                      {"status":"unknown","actual_artist_ids":[]}, {"status":"cancelled","actual_artist_ids":["listed"]},
                      {"status":"held","actual_artist_ids":["listed","listed"]},
                      {"status":"held","actual_artist_ids":["../not-public"]},
                      {"status":"held","actual_artist_ids":"listed"}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                occurrence_status(event(occurrence=value), DAY)
        for status in ["draft","ready","cancelled"]:
            with self.subTest(status=status), self.assertRaises(ValueError):
                occurrence_status(event(status=status, occurrence={"status":"held"}), DAY)

    def test_current_artist_roster_and_tombstone_guard(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"data").mkdir()
            held = event(occurrence={"status":"held","actual_artist_ids":["actual"]})
            validate_occurrences([held], root, DAY)
            (root/"data/publication_tombstones.json").write_text(json.dumps({"events":[{"event_id":held["id"],"date":held["date"],"title":held["title"]}]}))
            with self.assertRaises(ValueError):
                validate_occurrences([held], root, DAY)

    def test_opt_in_past_sitemap_only_held(self):
        ops = json.loads((ROOT/"data/operations.json").read_text(encoding="utf-8"))
        events = [
          event(id="2026-12-29_held", occurrence={"status":"held"}),
          event(id="2026-12-29_unknown", occurrence={"status":"unknown"}),
          event(id="2026-12-29_missing"),
          event(id="2026-12-29_cancelled", occurrence={"status":"cancelled"}),
          event(id="2026-12-29_noncanonical", occurrence={"status":"held"}),
          event(id="2026-12-29_stale", occurrence={"status":"held"}),
          event(id="2026-12-29_noindex", occurrence={"status":"held"}),
          event(id="2026-12-29_no-page", occurrence={"status":"held"}),
          event("2027-01-10"),
        ]
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            for e in events:
                if e["id"].endswith("no-page"):
                    continue
                page=root/"events"/e["id"]/"index.html"
                page.parent.mkdir(parents=True)
                canonical = "wrong" if e["id"].endswith("noncanonical") else e["id"]
                badge = "PAST LISTING" if e["id"].endswith("stale") else "VERIFIED HELD"
                noindex = '<meta name="robots" content="noindex">' if e["id"].endswith("noindex") else ""
                page.write_text(f'<!-- GENERATED: DOLPHIN EVENT --><link rel="canonical" href="{BASE}/events/{canonical}/">{noindex}{badge}')
            xml=ET.fromstring(render_sitemap(events,ops,DAY,root))
            urls=[e.text for e in xml.findall(f".//{{{SITEMAP_NS}}}loc")]
            self.assertEqual({u for u in urls if "/events/" in u},
              {BASE+"/events/2026-12-29_held/", BASE+"/events/2027-01-10_synthetic/"})

    def test_event_detail_independent_artist_verification(self):
        a,b=artist("listed","Listed artist"), artist("actual","Actual artist")
        roster={"listed":a,"actual":b}
        e=event(occurrence={"status":"held","actual_artist_ids":["actual"]})
        with patch.object(pages,"verified_flyer_path",return_value=""):
            html=pages.render(e,roster,DAY)
            self.assertIn("開催確認済",html)
            self.assertIn("¥2,000",html)
            self.assertIn("Listed performers",html)
            actual=html.split("Verified Performers",1)[1]
            self.assertIn("Actual artist",actual); self.assertNotIn("Listed artist",actual)
            schema=json.loads(pages.json_ld(e,roster,DAY))
            self.assertEqual([p["name"] for p in schema["performer"]],["Actual artist"])
            empty=event(occurrence={"status":"held"})
            self.assertNotIn("performer",json.loads(pages.json_ld(empty,roster,DAY)))
            self.assertIn("公開可能な確認済み出演者情報はありません",pages.render(empty,roster,DAY))
            unknown=pages.render(event(),roster,DAY)
            self.assertNotIn("Verified Performers",unknown)
            cancelled=event(occurrence={"status":"cancelled"})
            self.assertIn("中止確認済",pages.render(cancelled,roster,DAY))
            self.assertNotIn("performer",json.loads(pages.json_ld(cancelled,roster,DAY)))
            self.assertTrue(json.loads(pages.json_ld(cancelled,roster,DAY))["eventStatus"].endswith("EventCancelled"))
            future=pages.render(event("2027-01-10"),roster,DAY)
            self.assertIn("#reservation",future); self.assertIn("Reserve in English",future)
            self.assertNotIn("Verified Performers",future)

    def test_artist_verified_performance_only_exact_explicit_id(self):
        a,b=artist("listed","Listed artist"), artist("actual","Actual artist")
        held=event(occurrence={"status":"held","actual_artist_ids":["actual"]})
        with patch.object(artists,"ROOT",Path("/nonexistent")):
            listed=artists.render_artist_detail(a,[held],DAY)
            actual=artists.render_artist_detail(b,[held],DAY)
            self.assertIn("Past Listings",listed)
            self.assertNotIn("Verified Performances",listed)
            self.assertIn("Verified Performances",actual)
            self.assertIn("/events/"+held["id"]+"/",actual.split("Verified Performances",1)[1])
            self.assertNotIn("Verified Performances",artists.render_artist_detail(a,[event(occurrence={"status":"cancelled"})],DAY))

    def test_profile_optout_preserves_fact_but_not_public_claim_or_link(self):
        removed=event(occurrence={"status":"held","actual_artist_ids":["removed-profile"]})
        before=json.dumps(removed,sort_keys=True)
        with tempfile.TemporaryDirectory() as folder:
            validate_occurrences([removed], Path(folder), DAY)
        with patch.object(pages,"verified_flyer_path",return_value=""):
            html=pages.render(removed, {"listed":artist("listed","Listed artist")}, DAY)
            self.assertIn("開催確認済",html)
            self.assertNotIn("removed-profile",html)
            self.assertIn("公開可能な確認済み出演者情報はありません",html)
            self.assertNotIn("performer",json.loads(pages.json_ld(removed,{},DAY)))
        self.assertEqual(json.dumps(removed,sort_keys=True),before)

    def test_archive_keeps_historical_fees_and_labels(self):
        with patch.object(archive,"verified_flyer_path",return_value=""):
            for status in ("held","cancelled"):
                html=archive.render_archive([event(occurrence={"status":status})],DAY)
                self.assertIn("Verified "+status,html)
                self.assertIn("¥2,000",html)
                self.assertIn("Listed performers",html)
            self.assertNotIn("Verified held",archive.render_archive([event()],DAY))


if __name__ == "__main__":
    unittest.main()
