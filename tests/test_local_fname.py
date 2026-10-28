"""[雲端] L4 測試：sanitize_output_name（地端產生的程式碼）。"""

# >>> [雲端] L4 測試
import unittest

from pdftool._local.fname import sanitize_output_name


class SanitizeOutputNameTests(unittest.TestCase):
    def test_examples_from_spec(self):
        self.assertEqual(sanitize_output_name("a:b?.pdf"), "a_b_.pdf")
        self.assertEqual(sanitize_output_name("report. "), "report")
        self.assertEqual(sanitize_output_name("con.pdf"), "_con.pdf")
        self.assertEqual(sanitize_output_name("COM1"), "_COM1")
        self.assertEqual(sanitize_output_name("..."), "output")
        self.assertEqual(sanitize_output_name("中文 檔名.pdf"), "中文 檔名.pdf")

    def test_not_str_raises_type_error(self):
        for value in (None, 3, b"a.pdf"):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    sanitize_output_name(value)


if __name__ == "__main__":
    unittest.main()
# <<< [雲端]
