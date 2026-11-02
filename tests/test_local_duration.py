"""[雲端] L5 測試：format_duration。"""

# >>> [雲端] L5 測試
import unittest

from pdftool._local.duration import format_duration


class FormatDurationTests(unittest.TestCase):
    def test_examples_from_spec(self):
        self.assertEqual(format_duration(0), "0 s")
        self.assertEqual(format_duration(0.75), "0.75 s")
        self.assertEqual(format_duration(5.0), "5 s")
        self.assertEqual(format_duration(59.996), "1 min 00 s")
        self.assertEqual(format_duration(65), "1 min 05 s")
        self.assertEqual(format_duration(3599.6), "1 h 00 min")
        self.assertEqual(format_duration(3725), "1 h 02 min")

    def test_negative_raises_value_error(self):
        for value in (-1, -0.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    format_duration(value)

    def test_bool_and_non_number_raise_type_error(self):
        for value in (True, False, "65", None, [65]):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    format_duration(value)

    def test_minutes_padding_and_hours(self):
        self.assertEqual(format_duration(61), "1 min 01 s")
        self.assertEqual(format_duration(600), "10 min 00 s")
        self.assertEqual(format_duration(3600), "1 h 00 min")
        self.assertEqual(format_duration(5400), "1 h 30 min")
        self.assertEqual(format_duration(7200), "2 h 00 min")

    def test_rounding_edges(self):
        self.assertEqual(format_duration(0.004), "0 s")
        self.assertEqual(format_duration(1.234), "1.23 s")
        self.assertEqual(format_duration(9.999), "10 s")


if __name__ == "__main__":
    unittest.main()
# <<< [雲端]
