"""[雲端] L2 測試：rank_levels_by_size。"""

# >>> [雲端] L2 測試
import unittest

from pdftool._local.rank import rank_levels_by_size


class RankLevelsBySizeTests(unittest.TestCase):
    def test_examples_from_spec(self):
        self.assertEqual(
            rank_levels_by_size({"screen": 929227, "ebook": 532912, "printer": 3252170}),
            ["ebook", "screen", "printer"],
        )
        self.assertEqual(
            rank_levels_by_size({"screen": None, "ebook": 100, "printer": None}),
            ["ebook", "screen", "printer"],
        )
        self.assertEqual(
            rank_levels_by_size({"printer": 5, "screen": 5}), ["screen", "printer"]
        )
        self.assertEqual(rank_levels_by_size({}), [])

    def test_negative_raises_value_error(self):
        with self.assertRaises(ValueError):
            rank_levels_by_size({"screen": -1})

    def test_not_dict_raises_type_error(self):
        for value in ([], (), "screen", 3, None):
            with self.subTest(value=value):
                with self.assertRaises(TypeError):
                    rank_levels_by_size(value)

    def test_unknown_names_after_known_names_alphabetically(self):
        self.assertEqual(
            rank_levels_by_size({"zeta": 1, "alpha": 1, "screen": 1}),
            ["screen", "alpha", "zeta"],
        )
        self.assertEqual(
            rank_levels_by_size({"zeta": None, "alpha": None}), ["alpha", "zeta"]
        )
        self.assertEqual(rank_levels_by_size({"zzz": 5, "ebook": 5}), ["ebook", "zzz"])

    def test_all_none_uses_fixed_order(self):
        self.assertEqual(
            rank_levels_by_size({"printer": None, "ebook": None, "screen": None}),
            ["screen", "ebook", "printer"],
        )


if __name__ == "__main__":
    unittest.main()
# <<< [雲端]
