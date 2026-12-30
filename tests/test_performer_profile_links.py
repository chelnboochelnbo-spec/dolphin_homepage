import copy
import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))
from event_utils import performer_profile_id
import render_event_pages as pages

DAY = date(2026, 12, 30)
ROSTER = {
    "artist-a": {"artist_name": "音楽 太郎", "artist_name_en": "Taro Music", "event_name_aliases": ["TaroM", "ＴＡＲＯＭ"]},
    "artist-b": {"artist_name": "音楽 次郎", "artist_name_en": "Jiro Music", "event_name_aliases": ["Jiro"]},
}

def event(day, **updates):
    return dict({"id": day + "_test", "date": day, "title": "Test", "status": "published",
        "event_type": "live", "start": "20:00", "charge": "¥2,000",
        "performers": [{"instrument":"Pf", "name":" Taro Music "}, {"instrument":"Ba", "name":"unknown artist"}],
        "flyer":{"status":"missing"}}, **updates)

class PerformerProfileLinkTests(unittest.TestCase):
    def test_exact_normalized_names_and_multiple_aliases(self):
        for name in ["音楽太郎", "音楽　太郎", "taro music", "ＴＡＲＯＭ", "TaroM"]:
            self.assertEqual(performer_profile_id({"name":name}, ROSTER), "artist-a")
        for name in ["Taro", "音楽太", "Taro Musiq", "", "????"]:
            self.assertIsNone(performer_profile_id({"name":name}, ROSTER))

    def test_ambiguous_name_not_resolved_even_if_only_one_page_exists(self):
        ambiguous = dict(ROSTER, duplicate={"artist_name":"Another artist","event_name_aliases":["TaroM"]})
        self.assertIsNone(performer_profile_id({"name":"TaroM"}, ambiguous))
        self.assertIsNone(performer_profile_id({"name":"TaroM"}, ambiguous, {"artist-a"}))
        self.assertEqual(performer_profile_id({"name":"TaroM","artist_id":"artist-a"}, ambiguous), "artist-a")

    def test_explicit_id_precedes_name_and_optout_never_falls_back(self):
        self.assertEqual(performer_profile_id({"name":"TaroM","artist_id":"artist-b"}, ROSTER), "artist-b")
        self.assertIsNone(performer_profile_id({"name":"TaroM","artist_id":"opted-out"}, ROSTER))
        self.assertIsNone(performer_profile_id({"name":"opted-out"}, ROSTER))
        self.assertIsNone(performer_profile_id({"name":"TaroM","artist_id":"artist-a"}, ROSTER, {"artist-b"}))

    def test_current_page_must_exist_and_match_canonical(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for artist_id, canonical in [("artist-a","artist-a"),("artist-b","wrong"),("opted-out","opted-out")]:
                target = root/"artists"/artist_id/"index.html"
                target.parent.mkdir(parents=True)
                target.write_text(f'<!-- GENERATED: DOLPHIN ARTIST --><link rel="canonical" href="{pages.BASE_URL}/artists/{canonical}/">')
            self.assertEqual(pages.existing_artist_profile_ids(ROSTER,root), {"artist-a"})
            (root/"artists/artist-a/index.html").unlink()
            self.assertEqual(pages.existing_artist_profile_ids(ROSTER,root), set())

    def test_render_links_and_schema_preserve_scheduled_facts(self):
        e=event("2027-01-10")
        original=copy.deepcopy(e)
        with patch.object(pages,"verified_flyer_path",return_value=""):
            html=pages.render(e,ROSTER,DAY,{"artist-a"})
            schema=json.loads(pages.json_ld(e,ROSTER,DAY,{"artist-a"}))
            self.assertIn('<a href="/artists/artist-a/">Pf  Taro Music</a>',html)
            self.assertIn('<li>Ba unknown artist</li>',html)
            self.assertIn("¥2,000",html)
            self.assertIn("#reservation",html)
            self.assertEqual(schema["performer"][0]["url"],pages.BASE_URL+"/artists/artist-a/")
            self.assertNotIn("url",schema["performer"][1])
            self.assertEqual(e,original)
            absent=pages.render(e,ROSTER,DAY,set())
            self.assertNotIn("/artists/artist-a/",absent)

    def test_actual_occurrence_does_not_infer_performers_from_named_lineup(self):
        e=event("2026-12-29",occurrence={"status":"held","actual_artist_ids":["artist-b","opted-out"]})
        with patch.object(pages,"verified_flyer_path",return_value=""):
            html=pages.render(e,ROSTER,DAY,{"artist-a"})
            self.assertIn("公演掲載時の出演者",html)
            self.assertIn('/artists/artist-a/',html.split("Verified Performers")[0])
            verified=html.split("Verified Performers")[1]
            self.assertIn("音楽 次郎",verified)
            self.assertNotIn("/artists/artist-b/",verified)
            self.assertNotIn("opted-out",verified)
            schema=json.loads(pages.json_ld(e,ROSTER,DAY,{"artist-a"}))
            self.assertEqual(schema["performer"],[{"@type":"Person","name":"音楽 次郎"}])
            cancelled=event("2026-12-29",occurrence={"status":"cancelled"})
            self.assertNotIn("performer",json.loads(pages.json_ld(cancelled,ROSTER,DAY,{"artist-a"})))
            old=pages.render(event("2026-12-29"),ROSTER,DAY,{"artist-a"})
            self.assertIn("PAST LISTING",old)
            self.assertNotIn("Verified Performers",old)
            self.assertNotIn("#reservation",old)

if __name__=="__main__":
    unittest.main()
