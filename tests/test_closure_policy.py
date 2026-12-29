import copy
import json
import re
import subprocess
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'automation'))
from home_calendar import render_calendar
from render_operating_schedule import build_days, regular_closure, validate_operations

OPS = json.loads((ROOT / 'data/operations.json').read_text())
EVENTS = json.loads((ROOT / 'data/events.json').read_text())['events']


class ClosurePolicyTests(unittest.TestCase):
    def test_confirmed_holiday_shifts_and_no_bridge_day(self):
        for sunday, final in [('2026-10-11', '2026-10-12'), ('2026-11-22', '2026-11-23'),
                              ('2027-01-10', '2027-01-11'), ('2027-03-21', '2027-03-22'),
                              ('2027-05-02', '2027-05-05')]:
            self.assertFalse(regular_closure(date.fromisoformat(sunday), OPS), sunday)
            self.assertTrue(regular_closure(date.fromisoformat(final), OPS), final)
        self.assertTrue(regular_closure(date(2027, 2, 21), OPS))
        self.assertFalse(regular_closure(date(2027, 2, 23), OPS))
        self.assertTrue(regular_closure(date(2027, 1, 3), OPS))
        self.assertFalse(regular_closure(date(2026, 10, 4), OPS))

    def test_complete_visible_calendar_and_preserved_events(self):
        original = copy.deepcopy((OPS, EVENTS))
        html = render_calendar(EVENTS, OPS, date(2026, 10, 8), ROOT)
        cells = dict(re.findall(r'<td data-calendar-date="([^"]+)"[^>]*>(.*?)</td>', html))
        rows = {day.isoformat(): value for month in build_days(EVENTS, OPS, date(2026, 10, 8),
                lambda event: event['title']).values() for day, value in month}
        closed = ['2026-10-12', '2026-10-14', '2026-10-18', '2026-10-25', '2026-11-23',
                  '2027-01-03', '2027-01-11', '2027-03-22']
        closed += ['2026-10-19', '2026-10-26', '2026-11-02', '2026-11-09', '2026-11-16', '2026-11-30', '2026-11-17', '2026-11-18', '2026-12-14']
        opened = ['2026-10-27', '2026-10-28', '2027-03-21']
        for value in closed:
            self.assertIn('休業', cells[value])
            self.assertIn('休業', rows[value])
            self.assertNotIn('通常営業', cells[value])
        for value in opened:
            self.assertIn('通常営業', cells[value])
            self.assertIn('通常営業', rows[value])
        for value, title in [('2026-10-11', '鈴木千明'), ('2026-11-22', '荻原亮'),
                             ('2026-12-21', 'FREE IMPROVISATION SESSION'),
                             ('2026-12-27', '那須仁哉'),
                             ('2026-12-28', 'Guitar Trio Live'),
                             ('2027-01-10', 'Marty Holoubek')]:
            self.assertIn(title, cells[value])
            # The test callback intentionally returns the canonical raw title;
            # calendar public display uses the approved alias without modifying that input.
            self.assertIn('マーティーホロベック' if value == '2027-01-10' else title, rows[value])
            self.assertNotIn('休業', cells[value])
        self.assertIn('2027-01-10_marty-holoubek-shota-watanabe-47-prefecture-tour', cells['2027-01-10'])
        self.assertNotIn('中山拓海', cells['2026-12-27'])
        self.assertNotIn('中山拓海', rows['2026-12-27'])
        self.assertEqual(original, (OPS, EVENTS))

    def test_home_calendar_fixed_eight_month_window(self):
        before = {'id': '2026-11-29_window-test', 'date': '2026-11-29',
                  'end_date': '2026-12-01', 'title': 'Window cross-month test', 'status': 'published'}
        end = {'id': '2027-07-31_window-test', 'date': '2027-07-31',
               'end_date': '2027-08-01', 'title': 'Window final event', 'status': 'published'}
        after = {'id': '2027-08-01_window-test', 'date': '2027-08-01',
                 'title': 'Outside the window', 'status': 'published'}
        html = render_calendar([before, end, after], OPS, date(2026, 12, 31), ROOT)
        months = ['2026-12'] + [f'2027-{m:02d}' for m in range(1, 8)]
        self.assertEqual(re.findall(r'data-calendar-month="([^"]+)"', html), months)
        self.assertEqual(re.findall(r'data-calendar-panel="([^"]+)"', html), months)
        self.assertNotIn('data-calendar-date="2026-11-29"', html)
        self.assertNotIn('data-calendar-date="2027-08-01"', html)
        self.assertIn('Window cross-month test', html)
        self.assertIn('Window final event', html)
        self.assertNotIn('Outside the window', html)
        rolled = render_calendar([end, after], OPS, date(2027, 1, 1), ROOT)
        self.assertEqual(re.findall(r'data-calendar-panel="([^"]+)"', rolled), months[1:] + ['2027-08'])
        self.assertIn('Outside the window', rolled)

    def test_home_calendar_keeps_explicit_future_overrides_without_guessing_hours(self):
        ops = copy.deepcopy(OPS)
        last_verified = date.fromisoformat(ops['closure_rule']['holiday_calendar']['valid_through'])
        override = (last_verified + timedelta(days=32)).isoformat()
        ops['overrides'][override] = {'state': 'closed'}
        day = (last_verified + timedelta(days=1)).isoformat()
        html = render_calendar([], ops, last_verified, ROOT)
        cells = dict(re.findall(r'<td data-calendar-date="([^"]+)"[^>]*>(.*?)</td>', html))
        self.assertIn('予定の登録なし', cells[day])
        self.assertNotIn('通常営業', cells[day])
        self.assertIn('休業', cells[override])
        self.assertNotIn('data-calendar-panel="2028-08"', html)

    def test_explicit_open_private_and_closure_priority(self):
        for state, label in [('open', '通常営業'), ('bar', '通常営業'), ('private', '貸切営業'), ('closed', '休業')]:
            ops = copy.deepcopy(OPS)
            ops['overrides']['2026-11-01'] = {'state': state}
            rows = dict(build_days([], ops, date(2026, 11, 1), lambda event: '')['2026-11'])
            self.assertIn(label, rows[date(2026, 11, 1)])
        ops = copy.deepcopy(OPS)
        ops['overrides']['2026-12-27'] = {'state': 'closed'}
        row = dict(build_days(EVENTS, ops, date(2026, 12, 27), lambda event: event['title'])['2026-12'])[date(2026, 12, 27)]
        self.assertIn('休業', row)
        self.assertNotIn('中山拓海', row)

    def test_permanent_monday_closure(self):
        self.assertTrue(regular_closure(date(2028, 1, 3), OPS))
        self.assertEqual(OPS['overrides']['2026-12-28']['state'], 'open')
        for day in ('2026-12-06', '2026-12-09', '2027-01-01', '2027-01-06'):
            self.assertEqual(OPS['overrides'][day]['state'], 'closed')

    def test_no_unverified_holiday_guesses(self):
        validate_operations(OPS)
        with self.assertRaises(ValueError):
            regular_closure(date(2028, 1, 2), OPS)
        ops = copy.deepcopy(OPS)
        ops['closure_rule']['holiday_calendar']['dates'].append('2028-01-01')
        with self.assertRaises(ValueError):
            validate_operations(ops)

    def test_javascript_and_python_match_every_verified_future_day(self):
        days = []
        current = date(2026, 10, 8)
        while current <= date(2027, 12, 31):
            days.append(current.isoformat())
            current += timedelta(days=1)
        program = """
const fs=require('fs'),vm=require('vm');
const context={document:{addEventListener(){}},Intl,Date};vm.createContext(context);
vm.runInContext(fs.readFileSync('script.js','utf8'),context);
const data=JSON.parse(fs.readFileSync(0,'utf8'));
const reservations=require('./reservations.js');
process.stdout.write(JSON.stringify({tonight:data.days.map(day=>context.isRegularClosure(day,data.operations)), reservations:data.days.map(day=>reservations.isRegularClosure(day,data.operations))}));
"""
        js = json.loads(subprocess.check_output(['node', '-e', program], cwd=ROOT,
                        input=json.dumps({'days': days, 'operations': OPS}), text=True))
        expected = [regular_closure(date.fromisoformat(day), OPS) for day in days]
        self.assertEqual(js['tonight'], expected)
        self.assertEqual(js['reservations'], expected)


if __name__ == '__main__':
    unittest.main()
