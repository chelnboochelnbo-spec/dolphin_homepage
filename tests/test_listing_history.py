import copy
import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
import render_artists as artists
import render_archive as archive
import render_event_pages as pages
from event_utils import current_jst_date

DAY = date(2026, 12, 30)
ARTIST = {"id": "sample-artist", "artist_name": "Sample Artist", "artist_name_en": "Sample Artist",
          "instrument": "Piano", "profile": "Test profile", "photo": "", "website": "", "instagram": "", "youtube": "", "appearances": []}

def event(day, title, **updates):
    return dict({"id": day + "_" + title.lower().replace(" ", "-"), "date": day, "title": title,
       "status": "published", "event_type": "live", "start": "20:00",
       "charge": "¥2,000", "performers": [{"instrument": "Pf", "name": "Sample Artist", "artist_id": "sample-artist"}],
       "flyer": {"status": "missing"}}, **updates)

class ListingHistoryTests(unittest.TestCase):
    def test_jst_date_boundary(self):
        self.assertEqual(current_jst_date(datetime(2026, 12, 29, 15, tzinfo=timezone.utc)), DAY)

    def test_past_today_future_and_multiday(self):
        events = [event("2026-12-29", "Yesterday"), event("2026-12-30", "Today"),
                  event("2026-12-31", "Tomorrow"), event("2026-12-28", "Cross Day", end_date="2026-12-30")]
        html = artists.render_artist_detail(ARTIST, events, DAY)
        upcoming, past = html.split("Past Listings", 1)
        self.assertIn("Today", upcoming)
        self.assertIn("Tomorrow", upcoming)
        self.assertIn("Cross Day", upcoming)
        self.assertNotIn("Yesterday", upcoming)
        self.assertIn("Yesterday", past)
        self.assertNotIn("Today", past)
        self.assertIn("実際の開催・出演を確認した記録とは限りません。", past)
        for e in events:
            self.assertEqual(html.count("/events/" + e["id"] + "/"), 1)

    def test_legacy_preserves_external_url_and_resolves_end_date(self):
        e = event("2026-12-29", "Cross Day", end_date="2026-12-31")
        artist = dict(ARTIST, appearances=[{"date": e["date"], "event_title": e["title"], "event_url": ""},
              {"date": "2025-07-12", "event_title": "External listing", "event_url": "https://example.org/event/"}])
        original = copy.deepcopy(artist)
        result = artists.merged_appearances(artist, [e])
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]["end_date"], "2026-12-31")
        self.assertEqual(result[0]["event_url"], "/events/" + e["id"] + "/")
        self.assertEqual(result[1]["event_url"], "https://example.org/event/")
        self.assertEqual(artist, original)

    def test_cancelled_tombstoned_and_draft_legacy_cannot_return(self):
        cancelled = event("2026-12-29", "Cancelled", status="cancelled")
        draft = event("2026-12-29", "Draft", status="draft")
        tomb = event("2026-12-29", "Removed")
        artist = dict(ARTIST, appearances=[{"date": e["date"], "event_title": e["title"], "event_url": "/events/" + e["id"] + "/"} for e in [cancelled, draft, tomb]])
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            (base / "data").mkdir()
            (base / "data/publication_tombstones.json").write_text(json.dumps({"events":[{"event_id": tomb["id"], "date": tomb["date"], "title": tomb["title"]}]}))
            with patch.object(artists, "ROOT", base), patch.object(archive, "ROOT", base):
                self.assertEqual(artists.merged_appearances(artist, [cancelled, draft, tomb]), [])
                self.assertEqual(artists.merged_appearances(artist, [cancelled, draft]), [])
                html = archive.render_archive([cancelled, draft, tomb], DAY)
                for e in (cancelled, draft, tomb):
                    self.assertNotIn(e["id"], html)

    def test_conflicting_explicit_id_not_matched_by_name(self):
        e = event("2026-12-29", "Wrong Identity", performers=[{"name":"Sample Artist","artist_id":"other-id"}])
        self.assertEqual(artists.merged_appearances(ARTIST, [e]), [])

    def test_archive_and_event_page_wording_and_links(self):
        past = event("2026-12-29", "Yesterday")
        future = event("2026-12-30", "Today")
        with patch.object(archive, "verified_flyer_path", return_value=""), patch.object(pages, "verified_flyer_path", return_value=""):
            html = archive.render_archive([past, future], DAY)
            self.assertIn(past["id"], html)
            self.assertNotIn(future["id"], html)
            self.assertNotIn("開催してきた", html)
            self.assertIn("予定日を過ぎた", html)
            old = pages.render(past, {ARTIST["id"]: ARTIST}, DAY)
            new = pages.render(future, {ARTIST["id"]: ARTIST}, DAY)
            self.assertIn("PAST LISTING", old)
            self.assertIn("実際の開催・出演を確認した記録とは限りません。", old)
            self.assertNotIn("で開催した", old)
            self.assertIn("Back to Live Archive", old)
            self.assertIn("UPCOMING", new)
            self.assertIn("で開催予定の「Today」。", new)
            self.assertNotIn("過去の公演掲載情報", new)
            self.assertIn("#reservation", new)
            self.assertIn('/artists/sample-artist/', old)
            self.assertIn('¥2,000', old)

if __name__ == "__main__":
    unittest.main()
