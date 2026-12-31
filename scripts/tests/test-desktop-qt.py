"""Non-root Qt smoke tests. Never launch sudo, the installer or a browser."""
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_QUICK_BACKEND"] = "software"
from PyQt6.QtCore import QTimer, QUrl, QT_VERSION_STR
from PyQt6.QtQml import QQmlApplicationEngine, QQmlComponent
from PyQt6.QtQuick import QQuickWindow
from PyQt6.QtWidgets import QApplication, QMessageBox

SRC = Path(__file__).resolve().parents[2] / "src"
DIAMOND = SRC / "xros-installer-diamond"
sys.path.insert(0, str(DIAMOND))
import bridge


class Desktop(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.geteuid() == 0:
            raise RuntimeError("Run as a regular user")
        cls.home = Path(cls.enterClassContext(tempfile.TemporaryDirectory()))
        cls.enterClassContext(patch.dict(os.environ, {"HOME": str(cls.home)}))
        cls.app = QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)
        cls.welcome = runpy.run_path(str(SRC / "xros-welcome-gui"))
        print("Qt", QT_VERSION_STR, cls.app.platformName())

    def setUp(self):
        self.enterContext(patch.object(bridge.InstallerBridge, "_detect_iso_disk", return_value=""))
        self.backend = bridge.InstallerBridge()

    def test_welcome(self):
        for lang in ("ru", "en"):
            with self.subTest(lang=lang):
                win = self.welcome["WelcomeWindow"](lang)
                win.show()
                self.app.processEvents()
                self.assertTrue(win.isVisible())
                self.assertIn(self.welcome["TEXTS"][lang]["title"], win.windowTitle())
                win.toggle_autostart(0)
                path = Path(self.welcome["AUTOSTART"])
                self.assertIn("Hidden=true", path.read_text())
                win.toggle_autostart(2)
                self.assertNotIn("Hidden=true", path.read_text())
                win.close()
                self.assertFalse(win.isVisible())

    def test_launch_error(self):
        win = self.welcome["WelcomeWindow"]()
        win.show()
        warnings = []

        def dismiss():
            box = self.app.activeModalWidget()
            if isinstance(box, QMessageBox):
                warnings.append(box.text())
                box.accept()

        QTimer.singleShot(100, dismiss)
        with patch("subprocess.Popen", side_effect=FileNotFoundError) as launch:
            win.launch_installer()
            launch.assert_called_once_with(["/usr/bin/sudo", self.welcome["LAUNCHER"],
                                            self.welcome["INSTALLER"]])
        self.assertTrue(win.isVisible())
        self.assertEqual(len(warnings), 1)
        self.assertIn(self.welcome["LAUNCHER"], warnings[0])
        with patch("subprocess.Popen") as launch:
            win.launch_installer()
            launch.assert_called_once()
        self.assertFalse(win.isVisible())

    def test_missing_engine(self):
        conf = self.home / "test.conf"
        self.enterContext(patch.object(bridge, "_ensure_runtime_dir", return_value=True))
        self.enterContext(patch.object(bridge, "ENGINE", str(self.home / "absent-engine")))
        self.enterContext(patch.object(bridge, "CONF_PATH", str(conf)))
        self.enterContext(patch.object(bridge, "LOG_PATH", str(self.home / "engine.log")))
        self.assertTrue(self.backend.writeConf('{"FS":"ext4"}'))
        self.assertFalse(self.backend.startInstall())
        self.assertFalse(conf.exists())
        self.assertFalse(self.backend._log_timer.isActive())

    def test_input(self):
        for bad in ("", "a..b", "-x", "z" * 64):
            self.assertTrue(self.backend.checkHostname(bad))
        for bad in ("", "root", "ROOT", "a" * 33):
            self.assertTrue(self.backend.checkUsername(bad))
        self.assertFalse(self.backend.checkUsername("tester"))
        self.assertFalse(self.backend.checkHostname("xr-test"))

    def test_qml(self):
        engine = QQmlApplicationEngine()
        engine.rootContext().setContextProperty("bridge", self.backend)
        qml = DIAMOND / "qml"
        engine.addImportPath(str(qml))
        for path in sorted((qml / "screens").glob("*.qml")):
            with self.subTest(screen=path.name):
                component = QQmlComponent(engine, QUrl.fromLocalFile(str(path)))
                self.assertTrue(component.isReady(), component.errorString())
        engine.load(QUrl.fromLocalFile(str(qml / "Main.qml")))
        self.app.processEvents()
        self.assertEqual(len(engine.rootObjects()), 1)
        win = engine.rootObjects()[0]
        self.assertIsInstance(win, QQuickWindow)
        self.assertEqual(win.property("currentStep"), 0)
        self.assertTrue(win.isVisible())
        win.close()
        self.assertFalse(win.isVisible())


if __name__ == "__main__":
    unittest.main(verbosity=2)
