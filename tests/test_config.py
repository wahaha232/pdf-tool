import json
import os
import sys
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool.config import load_config as _load_config, normalize_level


def load_config(path, found=None):
    """Never search the real machine: Ghostscript is "found" only when a test says so."""
    return _load_config(path, finder=lambda: found, ocr_finder=None)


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
        self.assertEqual(config["ghostscript_path"], "")
        self.assertFalse(config["ghostscript_available"])
        self.assertEqual(config["warnings"], ["找不到 Ghostscript，壓縮功能無法使用"])

    def test_missing_file_auto_detects(self):
        config = load_config(os.path.join(self.tmp.name, "none.json"), found=sys.executable)
        self.assertTrue(config["ghostscript_available"])
        self.assertEqual(config["ghostscript_path"], sys.executable)
        self.assertEqual(config["ghostscript_source"], "auto")
        self.assertEqual(config["warnings"], [])

    def test_invalid_configured_path_falls_back_to_detection(self):
        missing = os.path.join(self.tmp.name, "nope.exe")
        path = self._write(json.dumps({"ghostscript_path": missing}))
        config = load_config(path, found=sys.executable)
        self.assertTrue(config["ghostscript_available"])
        self.assertEqual(config["ghostscript_path"], sys.executable)
        self.assertEqual(config["ghostscript_source"], "auto")
        self.assertIn(missing, config["warnings"][0])

    def test_valid_configured_path_skips_detection(self):
        path = self._write(json.dumps({"ghostscript_path": sys.executable}))
        config = _load_config(path, finder=lambda: self.fail("finder should not run"), ocr_finder=None)
        self.assertEqual(config["ghostscript_source"], "config")

    def test_non_string_path_warns_and_detects(self):
        path = self._write(json.dumps({"ghostscript_path": 5}))
        config = load_config(path, found=sys.executable)
        self.assertEqual(config["ghostscript_source"], "auto")
        self.assertTrue(any("格式不正確" in w for w in config["warnings"]))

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
        self.assertIn("nope.exe", config["warnings"][-1])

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
