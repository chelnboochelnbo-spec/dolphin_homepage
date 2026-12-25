import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
from publication_guard import event_publishable, public_cancellation_notice, website_decision
from render_event_pages import render, render_cancelled_notice
from audit_rendered_publication import Media
from render_events import sync_reservation_options
from render_search import public_events

WORKSHOP = "2026-12-27_nakayama-takumi-2days-workshop"
SATURDAY = "2026-12-26_nakayama-takumi-2days-live-session"
NASU = "2026-12-27_nasu-jinya-live-session"


class CancellationNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.events = json.loads((ROOT / "data/events.json").read_text(encoding="utf-8"))["events"]
        cls.by_id = {e["id"]: e for e in cls.events}

    def test_cancelled_workshop_is_not_active_even_with_old_flyer(self):
        event = self.by_id[WORKSHOP]
        self.assertEqual(event["status"], "cancelled")
        self.assertIsNone(event["reservation_url"])
        self.assertFalse(event_publishable(event, ROOT))
        self.assertFalse(website_decision(event, ROOT).allowed)
        self.assertFalse(event_publishable(dict(event, status="published"), ROOT))
        self.assertIsNone(public_cancellation_notice(dict(event, status="published"), ROOT))
        self.assertIsNone(public_cancellation_notice(dict(event, title="different"), ROOT))
        for target in [SATURDAY, NASU]:
            self.assertTrue(event_publishable(self.by_id[target], ROOT))
        self.assertEqual(self.by_id[SATURDAY]["start"], "20:30")
        self.assertEqual(self.by_id[NASU]["start"], "20:00")

    def test_persistent_notice_has_no_flyer_offers_or_booking(self):
        event = self.by_id[WORKSHOP]
        notice = public_cancellation_notice(event, ROOT)
        self.assertIsNotNone(notice)
        html = render_cancelled_notice(event, notice)
        self.assertIn(notice["ja"], html)
        self.assertIn("lang=\"en\"", html)
        self.assertIn("has been cancelled", html)
        self.assertNotIn("#reservation", html)
        self.assertNotIn(event["flyer"]["github_path"], html)
        parsed = Media(); parsed.feed(html)
        schema = json.loads(parsed.json_ld[0])
        self.assertEqual(schema["eventStatus"], "https://schema.org/EventCancelled")
        self.assertEqual(schema["startDate"], "2026-12-27T13:00:00+09:00")
        self.assertNotIn("offers", schema)
        self.assertNotIn("image", schema)
        self.assertEqual([], parsed.images)
        self.assertEqual([], parsed.og)

    def test_saturday_notice_does_not_cancel_other_events(self):
        with patch("render_event_pages.event_is_past", return_value=False):
            saturday = render(self.by_id[SATURDAY], {})
            sunday = render(self.by_id[NASU], {})
        self.assertIn("START 20:30", saturday)
        self.assertIn(SATURDAY + "#reservation", saturday)
        self.assertIn(WORKSHOP, saturday)
        self.assertNotIn(self.by_id[WORKSHOP]["flyer"]["github_path"], saturday)
        self.assertIn("START 20:00", sunday)
        self.assertIn(NASU + "#reservation", sunday)
        self.assertNotIn(WORKSHOP, sunday)
        self.assertNotIn("EventCancelled", saturday)
        self.assertNotIn("EventCancelled", sunday)

    def test_booking_and_active_search_filter_only_workshop(self):
        ids = {e["id"] for e in public_events(self.events, ROOT)}
        self.assertNotIn(WORKSHOP, ids)
        self.assertTrue({SATURDAY, NASU}.issubset(ids))
        with patch("event_utils.current_jst_date", return_value=date(2026, 12, 25)):
            html = sync_reservation_options('<select id="event"></select>', self.events)
        self.assertNotIn(WORKSHOP, html)
        self.assertIn(SATURDAY, html)
        self.assertIn(NASU, html)


if __name__ == "__main__":
    unittest.main()
