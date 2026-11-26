import unittest
from datetime import date
from jobcan_reminder.domain import State
from jobcan_reminder.providers import PlaywrightProvider


class ParserTests(unittest.TestCase):
    def setUp(self):
        self.p=PlaywrightProvider.__new__(PlaywrightProvider)
        self.p.config={"date_format":"%Y/%m/%d", "state_text":{
            "not_started":"未出勤", "working":"勤務中", "finished":"退勤済", "leave":"休暇"},
            "day_type_text":{"workday":"所定労働日", "day_off":"休日", "leave":"有給休暇"}}

    def test_approved_leave_overrides_not_started(self):
        self.assertEqual(self.p.parse("2026/11/26","未出勤","有給休暇").state,State.LEAVE)

    def test_day_off_overrides_state(self):
        self.assertEqual(self.p.parse("2026/11/26","未出勤","休日").state,State.LEAVE)

    def test_workday_maps_exact_state(self):
        a=self.p.parse(" 2026/11/26 "," 勤務中 ","所定労働日")
        self.assertEqual((a.day,a.state),(date(2026,11,26),State.WORKING))

    def test_unknown_or_half_day_suppressed(self):
        for value in ("不明", "午前半休", ""):
            self.assertEqual(self.p.parse("2026/11/26","未出勤",value).state,State.UNKNOWN)
        self.assertEqual(self.p.parse("2026/11/26","勤務中？","所定労働日").state,State.UNKNOWN)

    def test_ambiguous_date_rejected(self):
        with self.assertRaises(ValueError): self.p.parse("11/26","未出勤","所定労働日")
