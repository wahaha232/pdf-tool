"""[雲端] L1 測試：estimate_image_dpi。"""

# >>> [雲端] L1 測試
import unittest

from pdftool._local.dpi import estimate_image_dpi


class EstimateImageDpiTests(unittest.TestCase):
    def test_examples_from_spec(self):
        self.assertEqual(estimate_image_dpi(900, 1200, 612, 792), 105.9)
        self.assertEqual(estimate_image_dpi(2550, 3300, 612, 792), 300.0)
        self.assertEqual(estimate_image_dpi(100, 100, 72, 144), 50.0)

    def test_returns_float(self):
        self.assertIsInstance(estimate_image_dpi(2550, 3300, 612, 792), float)

    def test_non_positive_raises_value_error(self):
        for args in ((0, 10, 72, 72), (10, -1, 72, 72), (10, 10, -72, 72), (10, 10, 72, 0)):
            with self.subTest(args=args):
                with self.assertRaises(ValueError):
                    estimate_image_dpi(*args)

    def test_bool_raises_type_error(self):
        for args in ((True, 10, 72, 72), (10, True, 72, 72), (10, 10, True, 72), (10, 10, 72, False)):
            with self.subTest(args=args):
                with self.assertRaises(TypeError):
                    estimate_image_dpi(*args)

    def test_non_number_raises_type_error(self):
        with self.assertRaises(TypeError):
            estimate_image_dpi("900", 10, 72, 72)


if __name__ == "__main__":
    unittest.main()
# <<< [雲端]
