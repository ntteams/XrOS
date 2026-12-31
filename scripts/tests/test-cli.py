"""Non-root CLI dispatch tests. The only pacman in PATH records arguments."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
XROS = ROOT / "src/xros-cli/target/debug/xros"
DPK = ROOT / "src/dpk"


class Commands(unittest.TestCase):
    def setUp(self):
        if os.getuid() == 0:
            raise RuntimeError("Run as a regular user")
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="xros cli ")))
        self.log = self.tmp / "calls"
        (self.tmp / "cat").symlink_to("/bin/cat")
        recorder = self.tmp / "pacman"
        recorder.write_text("""#!/bin/bash
printf '%s\\n' "$*" >> "$CALLS"
if [[ $1 == -Qi && $3 == remote ]]; then exit 1; fi
exit "$STATUS"
""")
        recorder.chmod(0o700)

    def invoke(self, command, *args, expected=0, status=0):
        self.log.write_text("")
        r = subprocess.run([*command, *args], cwd=self.tmp, timeout=5,
                           capture_output=True, text=True,
                           env={"PATH": str(self.tmp), "CALLS": str(self.log),
                                "LC_ALL": "C.UTF-8", "STATUS": str(status)})
        self.assertEqual(r.returncode, expected, (args, r.stderr))
        return r.stdout, self.log.read_text().splitlines()

    def test_dpk_queries(self):
        for args, calls in [
            (["search", "linux"], ["-Ss -- linux"]),
            (["info", "local", "remote"], ["-Qi -- local", "-Qi -- local",
                                            "-Qi -- remote", "-Si -- remote"]),
            (["list"], ["-Q --"]),
        ]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(["/bin/bash", DPK], *args)[1], calls)
        self.invoke(["/bin/bash", DPK], "list", status=17, expected=17)

    def test_dpk_refusal(self):
        for args in [[], ["unknown"], ["install"], ["remove", "target"], ["install", "target"],
                     ["update"], ["upgrade"], ["upgrade", "extra"], ["list", "-a"],
                     ["search"], ["info"]]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(["/bin/bash", DPK], *args, expected=1)[1], [])

    def test_dpk_help(self):
        for flag in ("help", "-h", "--help"):
            text, calls = self.invoke(["/bin/bash", DPK], flag)
            self.assertFalse(calls)
            for name in ("install", "remove", "update", "upgrade", "search", "info", "list"):
                self.assertIn("dpk " + name, text)

    def test_xros_dispatch(self):
        if not XROS.is_file():
            self.skipTest("build xros-cli first")
        for flag in ("--help", "-h", "help"):
            text, _ = self.invoke([XROS], flag)
            for name in ("info", "update", "upgrade", "--help", "--version"):
                self.assertIn("xros " + name, text)
        for flag in ("--version", "-V"):
            self.assertTrue(self.invoke([XROS], flag)[0].startswith("xros "))
        self.assertEqual(self.invoke([XROS])[0], self.invoke([XROS], "info")[0])
        for cmd in ("unknown", "update", "upgrade"):
            self.assertEqual(self.invoke([XROS], cmd, expected=1)[1], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
