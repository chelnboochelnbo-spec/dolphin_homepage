import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
from event_utils import performer_display_name, performer_public_artist_id, event_public_title


class ArtistDisplayNameTests(unittest.TestCase):
    def test_reviewed_historical_alias_is_display_only(self):
        performer = {"instrument": "Pf", "name": "西田楓"}
        self.assertEqual(performer_display_name(performer), "Kaede Nishita")
        self.assertEqual(performer_public_artist_id(performer), "artist-635027df27a")
        self.assertEqual(performer, {"instrument": "Pf", "name": "西田楓"})

    def test_confirmed_artist_id_retains_identity(self):
        performer = {"instrument": "Pf", "name": "Kaede Nishita", "artist_id": "artist-635027df27a"}
        self.assertEqual(performer_display_name(performer), "Kaede Nishita")
        self.assertEqual(performer_public_artist_id(performer), "artist-635027df27a")

    def test_unrelated_and_conflicting_explicit_id_unchanged(self):
        performer = {"instrument": "Dr", "name": "永見拓也", "artist_id": "takuya-nagami"}
        self.assertEqual(performer_display_name(performer), "永見拓也")
        self.assertEqual(performer_public_artist_id(performer), "takuya-nagami")
        conflicting = {"name": "西田楓", "artist_id": "unrelated"}
        self.assertEqual(performer_display_name(conflicting), "西田楓")
        self.assertEqual(performer_public_artist_id(conflicting), "unrelated")

    def test_marty_public_title_does_not_modify_canonical_booking_key(self):
        event = {"id": "2027-01-10_marty-holoubek-shota-watanabe-47-prefecture-tour", "title": "マーティーホロベック&渡辺翔太47都道府県ツアー", "performers": [{"name": "マーティーホロベック"}, {"name": "渡辺翔太"}]}
        self.assertEqual(event_public_title(event), "Marty Holoubek&渡辺翔太47都道府県ツアー")
        self.assertEqual(event["title"], "マーティーホロベック&渡辺翔太47都道府県ツアー")
        self.assertEqual(performer_display_name(event["performers"][0]), "Marty Holoubek")
        self.assertEqual(performer_public_artist_id(event["performers"][0]), "artist-appearance-20270110-27")
