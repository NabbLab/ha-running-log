import unittest
from datetime import date

from custom_components.running_log.domain import Invalid, meters_um, centiseconds, local_date, week_start


class PrecisionTests(unittest.TestCase):
    def test_exact_mixed_units(self):
        self.assertEqual(sum(meters_um(v, u) for v, u in [('1', 'mi'), ('1600', 'm'), ('5', 'km')]), 8_209_344_000)
        self.assertEqual(meters_um('0.001', 'mi'), 1_609_344)
        self.assertEqual(sum(meters_um(v, 'm') for v in ('800', '1600', '800')), 3_200_000_000)

    def test_invalid_decimal_and_duration(self):
        for value in ('0', '-1', '0.0001', 'NaN', '1e3', '١', 2.5, ' 1'):
            with self.subTest(value=value), self.assertRaises(Invalid):
                meters_um(value, 'mi')
        for value in ('0:00', '2:60', '-1:00', '1:04:32.123', '1:60:32'):
            with self.subTest(value=value), self.assertRaises(Invalid):
                centiseconds(value)
        self.assertEqual(centiseconds('6:02'), 36200)
        self.assertEqual(centiseconds('2:53.24'), 17324)
        self.assertEqual(centiseconds('1:04:32'), 387200)

    def test_civil_dates(self):
        today = date(2028, 3, 1)
        self.assertEqual(local_date('2027-01-01', today), date(2027, 1, 1))
        self.assertEqual(local_date('2028-02-29', today), date(2028, 2, 29))
        for value in ('2027-02-29', '2028-03-02', '20280301', '2028-3-1'):
            with self.subTest(value=value), self.assertRaises(Invalid):
                local_date(value, today)
        self.assertEqual(week_start(today, 1), date(2028, 2, 28))
        self.assertEqual(week_start(today, 7), date(2028, 2, 27))
