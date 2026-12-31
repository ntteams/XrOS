"""Exercise the final Bash file checks on a temporary root, without installing."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ENGINE = Path(__file__).resolve().parents[2] / "src/xros-install"
FILES = {
    "boot/vmlinuz-linux": "kernel",
    "boot/initramfs-linux.img": "initramfs",
    "boot/grub/grub.cfg": "config",
    "etc/fstab": "UUID=fixture / ext4 defaults 0 1",
    "etc/passwd": "tester:x:1000:1000::/home/tester:/bin/bash",
    "etc/hostname": "test-host",
    "usr/share/xros/grub-theme/theme.txt": "theme",
    "boot/efi/EFI/XrOS/grubx64.efi": "efi",
}


def postconditions():
    lines = ENGINE.read_text(encoding="utf-8").splitlines()
    checks = []
    for path in FILES:
        matches = [line.strip() for line in lines
                   if f'"$TARGET/{path}"' in line and "|| { say " in line
                   and line.strip().startswith(("[[ ", "grep -q ")) and "exit 1;" in line]
        if len(matches) != 1:
            raise ValueError(f"Review the installer check for {path}: {matches}")
        checks.append(matches[0])
    return "\n".join(checks)


class FinalChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = 'say() { printf "%s\\n" "$*" >&2; }\n' + postconditions()

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="xros root ")))
        for path, data in FILES.items():
            dest = self.root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(data + "\n", encoding="utf-8")

    def check_root(self, expected):
        result = subprocess.run(
            ["bash", "--noprofile", "--norc", "-uc", self.script],
            env={"PATH": os.defpath, "TARGET": str(self.root),
                 "USERNAME": "tester", "HOSTNAME": "test-host"},
            cwd=self.root, capture_output=True, text=True, timeout=5,
        )
        self.assertEqual(result.returncode, expected, result.stderr)
        if expected:
            self.assertIn("ОШИБКА", result.stderr)

    def test_complete_fixture(self):
        self.check_root(0)

    def test_missing_files(self):
        for path in FILES:
            with self.subTest(path=path):
                dest = self.root / path
                data = dest.read_bytes()
                dest.unlink()
                try:
                    self.check_root(1)
                finally:
                    dest.write_bytes(data)

    def test_invalid_contents(self):
        for path, value in (("etc/fstab", ""), ("etc/hostname", "wrong"),
                            ("etc/passwd", "other:x:1000:1000::/home/other:/bin/bash")):
            with self.subTest(path=path):
                dest = self.root / path
                data = dest.read_bytes()
                dest.write_text(value, encoding="utf-8")
                try:
                    self.check_root(1)
                finally:
                    dest.write_bytes(data)


if __name__ == "__main__":
    unittest.main(verbosity=2)
