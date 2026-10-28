import json
import os
import sys
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool.config import DEFAULT_GS_PATH, load_config, normalize_level


class LoadConfigTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _write(self, payload):
        path = os.path.join(self.tmp.name, "config.json")
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(payload)
        return path

    def test_missing_file_uses_defaults(self):
        config = load_config(os.path.join(self.tmp.name, "none.json"))
        self.assertEqual(config["default_level"], "recommended")
        self.assertEqual(config["timeout_seconds"], 300)
        self.assertEqual(config["ghostscript_path"], DEFAULT_GS_PATH)
        self.assertFalse(config["ghostscript_available"])
        self.assertTrue(config["warnings"])

    def test_partial_config_keeps_defaults(self):
        path = self._write(json.dumps({"default_level": "ebook"}))
        config = load_config(path)
        self.assertEqual(config["default_level"], "recommended")
        self.assertEqual(config["timeout_seconds"], 300)
        self.assertFalse(config["ghostscript_available"])

    def test_valid_ghostscript_path_marked_available(self):
        path = self._write(
            json.dumps(
                {
                    "ghostscript_path": sys.executable,
                    "timeout_seconds": 60,
                    "default_level": "screen",
                }
            )
        )
        config = load_config(path)
        self.assertTrue(config["ghostscript_available"])
        self.assertEqual(config["timeout_seconds"], 60)
        self.assertEqual(config["default_level"], "extreme")
        self.assertEqual(config["ghostscript_path"], sys.executable)

    def test_invalid_ghostscript_path_marked_unavailable(self):
        path = self._write(
            json.dumps({"ghostscript_path": os.path.join(self.tmp.name, "nope.exe")})
        )
        config = load_config(path)
        self.assertFalse(config["ghostscript_available"])

    def test_invalid_level_and_timeout_fall_back(self):
        path = self._write(
            json.dumps({"default_level": "ultra", "timeout_seconds": "soon"})
        )
        config = load_config(path)
        self.assertEqual(config["default_level"], "recommended")
        self.assertEqual(config["timeout_seconds"], 300)
        self.assertGreaterEqual(len(config["warnings"]), 2)

    def test_negative_timeout_falls_back(self):
        path = self._write(json.dumps({"timeout_seconds": -5}))
        self.assertEqual(load_config(path)["timeout_seconds"], 300)

    def test_broken_json_falls_back(self):
        path = self._write("{not valid json")
        config = load_config(path)
        self.assertEqual(config["default_level"], "recommended")
        self.assertTrue(config["warnings"])

    def test_non_object_json_falls_back(self):
        path = self._write("[1, 2, 3]")
        config = load_config(path)
        self.assertEqual(config["default_level"], "recommended")
        self.assertTrue(config["warnings"])


class NormalizeLevelTests(unittest.TestCase):
    def test_aliases(self):
        self.assertEqual(normalize_level("screen"), "extreme")
        self.assertEqual(normalize_level("EBOOK"), "recommended")
        self.assertEqual(normalize_level("建議"), "recommended")
        self.assertEqual(normalize_level("printer"), "low")
        self.assertEqual(normalize_level("低"), "low")

    def test_invalid_raises(self):
        with self.assertRaises(ValueError):
            normalize_level("ultra")
        with self.assertRaises(ValueError):
            normalize_level("")
        with self.assertRaises(ValueError):
            normalize_level(None)


if __name__ == "__main__":
    unittest.main()
