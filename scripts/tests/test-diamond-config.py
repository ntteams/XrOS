"""Round-trip Diamond settings through the Bash decoder without running the installer."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src/xros-installer-diamond"))
from test_bridge_security import bridge

ENGINE = (ROOT / "src/xros-install").read_text(encoding="utf-8")


def parser_functions():
    for name in ("xros_decode_config_value", "xros_load_config"):
        matches = re.findall(rf"^{name}\(\) \{{\n.*?^\}}$", ENGINE, re.M | re.S)
        if len(matches) != 1:
            raise RuntimeError(f"Expected exactly one definition of {name}")
        yield matches[0]


PARSER = "\n".join(parser_functions()) + r"""
say() { printf '%s\n' "$*" >&2; }
RUNTIME_DIR=$PWD
CONF=$PWD/xros-install.conf
xros_load_config || exit 42
for key in "$@"; do printf '%s\0' "${!key-}"; done
"""


class ConfigContract(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="diamond test "))
        self.conf = Path(directory) / "xros-install.conf"
        self.enterContext(patch.object(bridge, "CONF_PATH", str(self.conf)))
        self.enterContext(patch.object(bridge, "_ensure_runtime_dir", return_value=True))
        self.enterContext(patch.object(bridge, "QTimer"))
        self.enterContext(patch.object(bridge.InstallerBridge, "_detect_iso_disk", return_value=""))
        self.gui = bridge.InstallerBridge()

    def parse(self, *keys):
        return subprocess.run(
            ["bash", "--noprofile", "--norc", "-c", PARSER, "decode", *keys],
            cwd=self.conf.parent, capture_output=True, timeout=5,
            env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
        )

    def test_round_trip(self):
        settings = dict(FULLNAME="Олег O'Neil", HOSTNAME="xr-test", USERNAME="tester",
                        USERPASS="fixture only", ROOTPASS="fixture only", FS="ext4",
                        DISK="fixture", PARTMODE="erase", ROOT_PART="", EFI_PART="",
                        DE="kde", KEYMAP="ru", TIMEZONE="Europe/Astrakhan",
                        AUTOLOGIN="0", OFFICE="none")
        for mode in ("erase", "manual"):
            with self.subTest(mode=mode):
                if mode == "manual":
                    settings.update(PARTMODE=mode, ROOT_PART="root fixture", EFI_PART="efi fixture")
                self.assertTrue(self.gui.writeConf(json.dumps(settings)))
                self.assertEqual(self.conf.stat().st_mode & 0o777, 0o600)
                result = self.parse(*settings)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.decode().split("\0"), [*settings.values(), ""])
                self.assertFalse(self.conf.exists())

    def test_invalid_records(self):
        for record in ("FS='ext4'\nFS='xfs'", "UNKNOWN='test'", "FS=ext4", "FS='xfs"):
            with self.subTest(record=record):
                self.conf.write_text(record + "\n", encoding="utf-8")
                self.conf.chmod(0o600)
                self.assertEqual(self.parse().returncode, 42)

    def test_wrong_permissions(self):
        self.conf.write_text("FS='ext4'\n", encoding="utf-8")
        self.conf.chmod(0o644)
        self.assertEqual(self.parse().returncode, 42)

    def test_missing_final_newline(self):
        self.conf.write_text("FS='xfs'", encoding="utf-8")
        self.conf.chmod(0o600)
        result = self.parse("FS")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, b"xfs\0")


if __name__ == "__main__":
    unittest.main(verbosity=2)
