import os
import tempfile
import unittest

from support import PROJECT  # noqa: F401

from pdftool import gsfind


def _touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb"):
        pass
    return path


class FindGhostscriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = self.tmp.name

    def _find(self, which=None, registry=(), program_files=(), fixed=(), bundled=None):
        return gsfind.find_ghostscript(
            which=which or (lambda name: None),
            registry=lambda: list(registry),
            program_files=lambda: list(program_files),
            fixed_dirs=fixed,
            bundled=lambda: bundled or os.path.join(self.root, "no-bundle"),
        )

    def test_nothing_found(self):
        self.assertIsNone(self._find(fixed=[os.path.join(self.root, "none")]))

    def test_bundled_wins_over_everything(self):
        bundled = _touch(os.path.join(self.root, "app", "ghostscript", "bin", "gswin64c.exe"))
        on_path = _touch(os.path.join(self.root, "path", "gswin64c.exe"))
        found = self._find(which=lambda name: on_path, bundled=os.path.dirname(bundled))
        self.assertEqual(found, bundled)

    def test_bundled_dir_is_next_to_app(self):
        from pdftool.config import app_dir

        self.assertEqual(gsfind.bundled_dir(), os.path.join(app_dir(), "ghostscript", "bin"))

    def test_path_wins(self):
        exe = _touch(os.path.join(self.root, "path", "gswin64c.exe"))
        reg = _touch(os.path.join(self.root, "reg", "gswin64c.exe"))
        found = self._find(which=lambda name: exe if name == "gswin64c.exe" else None,
                           registry=[os.path.dirname(reg)])
        self.assertEqual(found, os.path.abspath(exe))

    def test_registry_before_program_files_and_fixed(self):
        reg = _touch(os.path.join(self.root, "reg", "bin", "gswin64c.exe"))
        pf = _touch(os.path.join(self.root, "pf", "bin", "gswin64c.exe"))
        found = self._find(registry=[os.path.dirname(reg)], program_files=[os.path.dirname(pf)])
        self.assertEqual(found, reg)

    def test_fixed_dir_used_last(self):
        fixed = _touch(os.path.join(self.root, "Ghostscript", "bin", "gswin64c.exe"))
        found = self._find(registry=[os.path.join(self.root, "missing")], fixed=[os.path.dirname(fixed)])
        self.assertEqual(found, fixed)

    def test_prefers_64_bit_in_same_dir(self):
        d = os.path.join(self.root, "both")
        _touch(os.path.join(d, "gswin32c.exe"))
        exe64 = _touch(os.path.join(d, "gswin64c.exe"))
        self.assertEqual(self._find(fixed=[d]), exe64)

    def test_32_bit_fallback(self):
        exe32 = _touch(os.path.join(self.root, "x86", "gswin32c.exe"))
        self.assertEqual(self._find(fixed=[os.path.dirname(exe32)]), exe32)


class ProgramFilesTests(unittest.TestCase):
    def test_newest_version_first(self):
        with tempfile.TemporaryDirectory() as base:
            for version in ("gs9.56.1", "gs10.08.0", "gs10.04.0"):
                os.makedirs(os.path.join(base, "gs", version, "bin"))
            dirs = gsfind.program_files_dirs(env={"ProgramFiles": base})
            names = [os.path.basename(os.path.dirname(d)) for d in dirs]
            self.assertEqual(names, ["gs10.08.0", "gs10.04.0", "gs9.56.1"])

    def test_missing_env_vars(self):
        self.assertEqual(gsfind.program_files_dirs(env={}), [])


if __name__ == "__main__":
    unittest.main()
