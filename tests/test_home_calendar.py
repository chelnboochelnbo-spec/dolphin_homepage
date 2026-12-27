import copy
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'automation'))
from home_calendar import render_calendar, rebuild_home_calendar, month_shift
from render_operating_schedule import build_days, render_schedule, MONTH_IDS

ROOT = Path(__file__).resolve().parents[1]
OPS = {'timezone': 'Asia/Tokyo', 'closed_policy': 'irregular',
       'standard_hours': {'open': '19:00', 'close': '01:00'}, 'overrides': {}}


class HomeCalendarTests(unittest.TestCase):
    def test_year_boundary_multiday_and_order(self):
        events = [{'id': 'test', 'date': '2026-12-31', 'end_date': '2027-01-02',
                   'title': 'Test & Live', 'status': 'published'}]
        html = render_calendar(events, OPS, date(2026, 12, 3), ROOT)
        self.assertEqual(html.count('href="/events/test/"'), 3)
        self.assertIn('Test &amp; Live', html)
        self.assertLess(html.index('data-calendar-month="2026-12"'), html.index('data-calendar-month="2027-01"'))
        self.assertEqual(month_shift(date(2026, 12, 31), 1), date(2027, 1, 1))

    def test_closure_priority_cancelled_draft_and_no_input_changes(self):
        ops = copy.deepcopy(OPS)
        ops['overrides']['2026-10-14'] = {'state': 'closed', 'note': '<closed>'}
        events = [{'id': str(i), 'date': '2026-10-14', 'title': 'hidden', 'status': status}
                  for i, status in enumerate(['published', 'cancelled', 'draft'])]
        original = copy.deepcopy((events, ops))
        html = render_calendar(events, ops, date(2026, 10, 7), ROOT)
        self.assertNotIn('hidden</a>', html)
        self.assertIn('休業', html)
        self.assertIn('&lt;closed&gt;', html)
        self.assertIn('通常営業', html)
        self.assertIn('19:00–翌01:00', html)
        self.assertEqual(original, (events, ops))

    def test_no_future_events_keeps_eight_months_and_leap_day(self):
        html = render_calendar([], OPS, date(2028, 2, 10), ROOT)
        self.assertIn('data-calendar-date="2028-02-29"', html)
        self.assertIn('予定の登録なし', html)
        self.assertEqual(html.count('<th scope="col">'), 56)
        self.assertIn('data-calendar-panel="2028-02"', html)
        self.assertIn('data-calendar-panel="2028-09"', html)
        self.assertNotIn('data-calendar-panel="2028-01"', html)
        self.assertNotIn('data-calendar-panel="2028-10"', html)
        september = html.split('data-calendar-panel="2028-09"')[1]
        self.assertIn('予定の登録なし', september)
        self.assertNotIn('通常営業', september)

    def test_previews_distinguish_pro_and_keep_confirmed_events_and_closures(self):
        ops = copy.deepcopy(OPS)
        ops['coming_soon'] = ['2027-01-29']
        ops['pro_coming_soon'] = ['2027-02-06', '2027-02-07', '2027-05-14']
        ops['overrides']['2027-02-07'] = {'state': 'closed'}
        events = [{'id': 'official', 'date': '2027-05-14', 'title': 'Confirmed', 'status': 'published'}]
        today = date(2027, 1, 1)
        html = render_calendar(events, ops, today, ROOT)
        cell = lambda day: html.split(f'data-calendar-date="{day}"')[1].split('</td>')[0]
        self.assertIn('>Coming Soon<', cell('2027-01-29'))
        self.assertIn('>プロ企画｜Coming Soon<', cell('2027-02-06'))
        self.assertNotIn('Coming Soon', cell('2027-02-07'))
        self.assertIn('Confirmed', cell('2027-05-14'))
        self.assertNotIn('Coming Soon', cell('2027-05-14'))
        days = dict(row for month in build_days(events, ops, today, lambda event: event['title']).values() for row in month)
        self.assertIn('>Coming Soon<', days[date(2027, 1, 29)])
        self.assertIn('>プロ企画｜Coming Soon<', days[date(2027, 2, 6)])
        self.assertIn('休業', days[date(2027, 2, 7)])
        self.assertEqual(days[date(2027, 5, 14)], 'Confirmed')

    def test_tentative_notice_has_no_reservation_and_keeps_a_published_event(self):
        ops = copy.deepcopy(OPS)
        ops['schedule_notices'] = [{'start': '2027-09-17', 'end': '2027-09-20',
                                    'title': 'Jazz Street Jam Session｜Coming Soon',
                                    'note': '開催日調整中。20:00 / ¥3,000（予定）'}]
        ev = [{'id': 'regular', 'date': '2027-09-18', 'title': 'Saturday Jam Session 2', 'status': 'published'}]
        source = '<head></head><!-- Month Navigation --><nav class="month-nav"></nav>' + ''.join(
            f'<section id="{m}" class="lineup-month-group"></section>' for m in MONTH_IDS)
        page = render_schedule(source, ev, ops, date(2027, 9, 1), lambda event: event['title'])
        self.assertEqual(page.count('Jazz Street Jam Session｜Coming Soon'), 1)
        self.assertIn('Saturday Jam Session 2', page)
        self.assertIn('<aside class="operating-schedule-note"><strong>Jazz Street Jam Session', page)
        self.assertNotIn('reservation', page)

    def test_idempotent_and_other_content_unchanged(self):
        source = '<head></head><body>BEFORE<!-- Top 3 Upcoming Schedule Items --><div>old</div><div style="text-align: center;">AFTER</div></body>'
        a = rebuild_home_calendar(source, [], OPS, date(2026, 10, 7), ROOT)
        self.assertEqual(a, rebuild_home_calendar(a, [], OPS, date(2026, 10, 7), ROOT))
        self.assertIn('BEFORE', a)
        self.assertIn('AFTER', a)
        self.assertNotIn('<img', a)


if __name__ == '__main__':
    unittest.main()
