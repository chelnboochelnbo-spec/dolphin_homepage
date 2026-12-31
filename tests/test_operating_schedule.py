import copy
import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'automation'))
from render_operating_schedule import MONTH_IDS, build_days, rename_schedule, render_schedule

OPS = {'timezone': 'Asia/Tokyo', 'closed_policy': 'irregular',
       'standard_hours': {'open': '19:00', 'close': '01:00'}, 'overrides': {}}


def event(day, end=None, status='published'):
    item = {'id': day + '_test', 'date': day, 'title': 'Test Live', 'status': status}
    if end:
        item['end_date'] = end
    return item


def card(item):
    return f'<article class="lineup-item" data-date="{item["date"]}" data-event-id="{item["id"]}"><h3>{item["title"]}</h3></article>'


def fixture():
    return ('<html><head><title>Live Schedule</title></head><body><h1>LIVE SCHEDULE</h1>'
            '<!-- Month Navigation --><nav class="month-nav"></nav>' + ''.join(
                f'<section id="{key}" class="lineup-month-group"><div class="lineup-list"></div></section>'
                for key in MONTH_IDS) + '</body></html>')


class OperatingScheduleTests(unittest.TestCase):
    def test_regular_day_and_hours(self):
        months = build_days([], OPS, date(2026, 10, 5), card)
        self.assertEqual(len(months['2026-10']), 27)
        self.assertIn('通常営業', months['2026-10'][0][1])
        self.assertIn('19:00–翌01:00', months['2026-10'][0][1])
        self.assertNotIn('休業', months['2026-10'][0][1])

    def test_closure_takes_priority_over_event(self):
        ops = copy.deepcopy(OPS)
        ops['overrides']['2026-10-05'] = {'state': 'closed', 'note': '臨時休業'}
        row = build_days([event('2026-10-05')], ops, date(2026, 10, 5), card)['2026-10'][0][1]
        self.assertIn('休業', row)
        self.assertNotIn('Test Live', row)
        self.assertNotIn('通常営業', row)
        self.assertNotIn('19:00', row)

    def test_private_is_not_regular(self):
        ops = copy.deepcopy(OPS)
        ops['overrides']['2026-10-05'] = {'state': 'private'}
        row = build_days([], ops, date(2026, 10, 5), card)['2026-10'][0][1]
        self.assertIn('貸切営業', row)
        self.assertNotIn('通常営業', row)

    def test_multiday_and_cancelled_events(self):
        events = [event('2026-10-05', '2026-10-06'), event('2026-10-07', status='cancelled')]
        days = dict(build_days(events, OPS, date(2026, 10, 5), card)['2026-10'])
        self.assertIn('Test Live', days[date(2026, 10, 5)])
        self.assertIn('Test Live', days[date(2026, 10, 6)])
        self.assertNotIn('通常営業', days[date(2026, 10, 6)])
        self.assertIn('通常営業', days[date(2026, 10, 7)])

    def test_year_boundary_and_no_recreated_january_jam(self):
        months = build_days([event('2027-01-07')], OPS, date(2026, 12, 31), card)
        january = dict(months['2027-01'])
        self.assertIn('2027 1.02', january[date(2027, 1, 2)])
        self.assertIn('通常営業', january[date(2027, 1, 2)])
        self.assertNotIn('Test Live', january[date(2027, 1, 2)])

    def test_separate_same_month_different_years(self):
        events = [event('2026-12-28'), event('2027-12-28')]
        ops = copy.deepcopy(OPS)
        ops['schedule_notices'] = [{'start':'2027-12-01', 'end':'2027-12-31',
                                   'title':'2027-only notice', 'note':'Next year'}]
        today = date(2026, 12, 27)
        months = build_days(events, ops, today, card)
        self.assertEqual(list(months), ['2026-12'] + [f'2027-{m:02d}' for m in range(1, 13)])
        self.assertEqual(len(months['2026-12']), 5)
        self.assertEqual(len(months['2027-12']), 31)
        first = render_schedule(fixture(), events, ops, today, card)
        self.assertIn('id="2026-12" class="lineup-month-group active"', first)
        self.assertIn('id="2027-12" class="lineup-month-group"', first)
        current = first.split('id="2026-12"')[1].split('</section>')[0]
        future = first.split('id="2027-12"')[1].split('</section>')[0]
        self.assertIn('2026-12-28_test', current)
        self.assertNotIn('2027-12-28_test', current)
        self.assertNotIn('2027-only notice', current)
        self.assertIn('2027-12-28_test', future)
        self.assertNotIn('2026-12-28_test', future)
        self.assertIn('2027-only notice', future)
        self.assertEqual(first, render_schedule(first, events, ops, today, card))
        self.assertEqual(first.count('data-month="2026-12"'), 1)
        self.assertEqual(first.count('data-month="2027-12"'), 1)

    def test_confirmed_future_event_outside_verified_holidays(self):
        ops = copy.deepcopy(OPS)
        ops['closed_policy'] = 'sunday_holiday_end'
        ops['closure_rule'] = {'effective_from': '2026-10-08',
                               'holiday_calendar': {'source': 'fixture', 'valid_from': '2026-01-01',
                                                    'valid_through': '2027-12-31', 'dates': []}}
        ops['overrides']['2028-01-01'] = {'state': 'closed'}
        days = dict(build_days([event('2028-01-07')], ops, date(2027, 12, 31), card)['2028-01'])
        self.assertIn('Test Live', days[date(2028, 1, 7)])
        self.assertIn('休業', days[date(2028, 1, 1)])
        self.assertIn('営業日程未確定', days[date(2028, 1, 2)])
        self.assertIn('data-operating-state="unknown"', days[date(2028, 1, 2)])
        self.assertNotIn('通常営業', days[date(2028, 1, 2)])
        self.assertNotIn('休業', days[date(2028, 1, 2)])

    def test_future_closure_extends_visible_window(self):
        ops = copy.deepcopy(OPS)
        ops['overrides']['2027-01-04'] = {'state': 'closed'}
        months = build_days([], ops, date(2026, 12, 30), card)
        self.assertIn('休業', dict(months['2027-01'])[date(2027, 1, 4)])

    def test_idempotent_and_renamed(self):
        events = [event('2026-10-08')]
        first = render_schedule(fixture(), events, OPS, date(2026, 10, 5), card)
        second = render_schedule(first, events, OPS, date(2026, 10, 5), card)
        self.assertEqual(first, second)
        self.assertNotIn('LIVE SCHEDULE', first)
        self.assertNotIn('Live Schedule', first)
        self.assertEqual(first.count('id="operating-schedule-styles"'), 1)
        self.assertNotIn('id="operating-schedule-note"', first)
        legacy = fixture().replace('<!-- Month Navigation -->', '<p id="operating-schedule-note">Old generic note</p><!-- Month Navigation -->')
        self.assertEqual(first, render_schedule(legacy, events, OPS, date(2026, 10, 5), card))
        self.assertEqual(first.count('data-event-id="2026-10-08_test"'), 1)
        self.assertEqual(rename_schedule('ライブスケジュール'), 'スケジュール')

    def test_escaped_note_and_invalid_override(self):
        ops = copy.deepcopy(OPS)
        ops['overrides']['2026-10-05'] = {'state': 'closed', 'note': '<script>alert(1)</script>'}
        row = build_days([], ops, date(2026, 10, 5), card)['2026-10'][0][1]
        self.assertNotIn('<script>', row)
        self.assertIn('&lt;script&gt;', row)
        ops['overrides']['2026-10-05']['state'] = 'unconfirmed'
        with self.assertRaises(ValueError):
            build_days([], ops, date(2026, 10, 5), card)

    def test_no_past_days_and_input_unchanged(self):
        events = [event('2026-10-01', '2026-10-06')]
        original_events, original_ops = copy.deepcopy(events), copy.deepcopy(OPS)
        months = build_days(events, OPS, date(2026, 10, 5), card)
        self.assertEqual(months['2026-10'][0][0], date(2026, 10, 5))
        self.assertEqual(events, original_events)
        self.assertEqual(OPS, original_ops)


    def test_multilingual_hours_copy_has_no_expired_exception(self):
        root = Path(__file__).resolve().parents[1]
        english = (root / 'en/index.html').read_text(encoding='utf-8')
        chinese = (root / 'zh-tw/index.html').read_text(encoding='utf-8')
        self.assertNotIn('open December 28, 2026', english)
        self.assertNotIn('2026年12月28日照常營業', chinese)
        self.assertNotIn('When public holidays follow Sunday consecutively', english)
        self.assertNotIn('若週日後接連續國定假日', chinese)
        self.assertIn('<h2>Hours</h2><p><strong>19:00–01:00</strong></p><p class="small">Check the schedule before visiting.</p>', english)
        self.assertIn('<h2>營業時間</h2><p><strong>19:00–01:00</strong></p><p class="small">來店前請確認日程。</p>', chinese)
        self.assertIn('<dt>Hours</dt><dd>19:00–01:00</dd>', english)
        self.assertIn('<dt>營業時間</dt><dd>19:00–01:00</dd>', chinese)
        self.assertIn('href="/schedule.html"', english)
        self.assertIn('href="/schedule.html"', chinese)


if __name__ == '__main__':
    unittest.main()
