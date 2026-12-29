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

    def test_tour_performers_have_verified_artist_ids(self):
        import json
        events = json.loads((ROOT / "data" / "events.json").read_text(encoding="utf-8-sig"))["events"]
        event = next(e for e in events if e["id"] == "2027-01-10_marty-holoubek-shota-watanabe-47-prefecture-tour")
        # Link through artist display identity without mutating the reviewed event facts.
        self.assertEqual(event["performers"][1], {"name": "渡辺翔太"})
        from publication_guard import verified_flyer_path
        self.assertTrue(verified_flyer_path(event, ROOT).endswith("flyer_20270110_watanabe-holoubek-new-year-special.jpg"))
        self.assertEqual([performer_public_artist_id(p) for p in event["performers"]],
                         ["artist-appearance-20270110-27", "artist-appearance-20270110-28"])
        self.assertEqual([performer_display_name(p) for p in event["performers"]],
                         ["Marty Holoubek", "渡辺翔太"])
        self.assertEqual(event_public_title(event), "Marty Holoubek&渡辺翔太47都道府県ツアー")

    def test_reviewed_artist_order_is_preserved_in_rendered_cards(self):
        from render_artists import load_artists, render_artists_index
        import re
        artists = load_artists()
        reviewed_prefix = ["sugadairo","mikiko-nagami","akemi-uogashi","jun-furuya","aaron-choulai","ryo-ogihara","takashi-sugawara","taiko-kikuchi","hikaru-toho","masatsugu-hattori","masayasu-tsuboguchi","artist-f75b1b53f49","ko-omura","artist-3f37659e395","genki-hashimoto","hibiki-komuro","artist-c7a8d6fbd78","artist-96887b114e1","yuya-wakai","artist-appearance-20261229-17","artist-appearance-20261229-19","artist-appearance-20270514-23","artist-appearance-20270206-26","artist-appearance-20270110-27","artist-appearance-20270110-28","artist-appearance-20270326-29","artist-appearance-20261226-30","kota-kaihori"]
        available = [artist["id"] for artist in artists]
        self.assertEqual(available[:len(reviewed_prefix)], reviewed_prefix)
        self.assertEqual(len(available), len(set(available)))
        html = render_artists_index(artists, [])
        cards = re.findall(r'class="artist-card-link" href="/artists/([^/]+)/"', html)
        self.assertEqual(cards, available)
        self.assertIn('data-artist-filter="PIANO"', html)
        self.assertIn('data-search=', html)
        self.assertNotIn('data-artist-rank=', html)
