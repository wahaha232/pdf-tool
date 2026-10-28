"""[雲端] L3 測試：parse_gs_version（地端產生的程式碼）。"""

# >>> [雲端] L3 測試
import unittest

from pdftool._local.gsver import parse_gs_version


class ParseGsVersionTests(unittest.TestCase):
    def test_examples_from_spec(self):
        self.assertEqual(parse_gs_version("10.08.0"), (10, 8, 0))
        self.assertEqual(
            parse_gs_version("GPL Ghostscript 10.08.0 (2026-09-30)\nCopyright (C) 2026 Artifex"),
            (10, 8, 0),
        )
        self.assertEqual(parse_gs_version("9.56"), (9, 56, 0))
        self.assertEqual(parse_gs_version("  10.02.1\r\n"), (10, 2, 1))

    def test_missing_version_raises_value_error(self):
        with self.assertRaises(ValueError):
            parse_gs_version("no version")

    def test_not_str_raises_type_error(self):
        for value in (None, 10, b"10.08.0"):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    parse_gs_version(value)


if __name__ == "__main__":
    unittest.main()
# <<< [雲端]
