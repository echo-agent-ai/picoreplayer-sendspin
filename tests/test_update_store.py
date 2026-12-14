import importlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from update_fixture import ROOT, UPDATER, make_bundle, player_data, seed_store


class UpdateStoreTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        sys.path[:0] = [str(UPDATER), str(ROOT / "pcp_sendspin")]
        try:
            self.module = importlib.import_module("store")
        except ModuleNotFoundError:
            self.fail("Transactional update store is not implemented")
        self.fixture = seed_store(self.root)
        self.state, self.run, self.trust = (self.fixture[key] for key in ("state", "run", "trust"))
        self.a, self.b = (self.fixture[key]["generation"] for key in ("a", "b"))
        self.store = self.module.Store(str(self.state), str(self.run), str(self.trust))
        self.before = player_data(self.state)
        self.boot()

    def boot(self):
        # The real /var/run is volatile across boots. Never switch a live pointer.
        shutil.rmtree(self.run, ignore_errors=True)
        return self.store.boot_select()

    def stage(self, fixture=None):
        bundle = (fixture or self.fixture["b"])["bundle"]
        with bundle.open("rb") as source:
            return self.store.receive(source, bundle.stat().st_size)

    def test_stage_does_not_select_or_touch_player_data(self):
        selection = self.state / "updates/selection.json"
        before = selection.read_bytes()
        self.assertEqual(self.stage(), self.b)
        self.assertEqual(selection.read_bytes(), before)
        status = self.store.inspect()
        self.assertEqual(status["running"], self.a)
        self.assertEqual(status["selected"], self.a)
        self.assertEqual(status["candidate"], self.b)
        self.assertFalse(status["pending_reboot"])
        self.assertEqual(player_data(self.state), self.before)
        self.assertEqual(self.stage(), self.b, "restaging is idempotent")
        self.assertEqual(list((self.state / "updates/staging").iterdir()), [])

    def test_upgrade_and_rollback_select_complete_generations(self):
        pointer = self.state / "updates/boot-selected"
        self.stage()
        self.store.install(self.b)
        self.assertEqual(pointer.resolve().name, self.a)
        self.assertTrue(self.store.inspect()["pending_reboot"])
        self.assertEqual(self.boot()["running"], self.b)
        # Stock tce-bootload performs its readability preflight as tc, not root.
        for path in (self.state / "updates", self.state / "updates/releases", pointer.resolve()):
            self.assertEqual(path.stat().st_mode & 0o055, 0o055)
        for name, key in (("pcp-sendspin.tcz", "runtime"), ("pcp-sendspin-www.tcz", "web")):
            self.assertEqual((pointer / name).read_bytes(), self.fixture["b"][key].read_bytes())
            self.assertEqual((pointer / name).stat().st_mode & 0o044, 0o044)
            self.assertEqual((pointer / (name + ".md5.txt")).read_text(),
                             hashlib.md5((pointer / name).read_bytes()).hexdigest() + "  " + name + "\n")
        self.assertEqual(self.store.inspect()["previous"], self.a)
        self.store.rollback()
        self.assertEqual(pointer.resolve().name, self.b)
        self.assertEqual(self.boot()["running"], self.a)
        self.assertEqual(player_data(self.state), self.before)
        self.assertEqual(self.store.inspect()["previous"], self.b)

    def test_interrupted_publication_keeps_complete_selection(self):
        self.stage()
        for barrier in ("upload", "before-selection", "after-selection"):
            with self.subTest(barrier=barrier):
                # Stop an actual writer around real I/O; injection belongs only
                # to the subprocess fixture, not production transaction code.
                mark = self.root / "barrier"
                mark.unlink(missing_ok=True)
                argv = [sys.executable, str(ROOT / "tests/fixtures/update-interruption.py"),
                        str(self.state), str(self.run), str(self.trust), str(self.fixture["b"]["bundle"]),
                        self.b, barrier, str(mark)]
                process = subprocess.Popen(argv, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                try:
                    self.assertEqual(process.wait(timeout=10), 73)
                finally:
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
                self.assertEqual(mark.read_text(), barrier)
                status = self.boot()
                self.assertEqual(status["running"], self.b if barrier == "after-selection" else self.a)
                self.assertFalse(status["pending_reboot"])
                self.assertEqual(player_data(self.state), self.before)
                self.assertFalse((self.run / "lock").exists())
                self.assertEqual(list((self.state / "updates/staging").iterdir()), [])
                if status["running"] == self.b:
                    self.store.rollback()
                    self.boot()
                self.stage()

    def test_invalid_selected_generation_falls_back(self):
        self.stage()
        self.store.install(self.b)
        (self.state / "updates/releases" / self.b / "pcp-sendspin-www.tcz").write_bytes(b"broken")
        status = self.boot()
        self.assertEqual(status["running"], self.a)
        self.assertTrue(status["recovery"])
        self.assertFalse(status["pending_reboot"])
        (self.state / "updates/selection.json").write_text('{"selected":')
        self.assertEqual(self.boot()["running"], self.a)
        self.assertTrue(self.store.inspect()["recovery"])
        # A planted path must not let cleanup or publication reach player data.
        staging = self.state / "updates/staging"
        staging.rmdir()
        staging.symlink_to(self.state / "cpp-state", target_is_directory=True)
        with self.assertRaises((ValueError, OSError)):
            self.stage()
        self.assertEqual(player_data(self.state), self.before)

    def test_pending_update_and_referenced_generation_guards(self):
        self.stage()
        self.store.install(self.b)
        c = make_bundle(self.root / "C", "test-C", keys=self.fixture["keys"])
        with self.assertRaisesRegex(ValueError, "pending"):
            self.stage(c)
        self.store.cancel_pending()
        self.assertEqual(self.store.inspect()["selected"], self.a)
        self.assertFalse(self.store.inspect()["pending_reboot"])
        self.stage(c)
        self.assertTrue((self.state / "updates/releases" / self.a).is_dir())
        self.store.install(c["generation"])
        self.boot()
        self.store.recover_factory()
        self.assertEqual(self.boot()["running"], self.a)
        self.assertEqual(player_data(self.state), self.before)

    def test_recovery_can_receive_when_all_generations_are_invalid(self):
        (self.state / "updates/releases" / self.a / "pcp-sendspin.tcz").write_bytes(b"broken factory")
        status = self.boot()
        self.assertIsNone(status["running"])
        self.assertTrue(status["error"])
        self.assertFalse(status["pending_reboot"], "Invalid payloads must not be presented as reboot-ready")
        self.stage()
        self.store.install(self.b)
        self.assertTrue(self.store.inspect()["pending_reboot"])
        self.assertEqual(self.boot()["running"], self.b)
        self.assertEqual(player_data(self.state), self.before)

    def test_corrupt_selection_keys_fall_back_through_controller(self):
        (self.state / "updates/selection.json").write_text(json.dumps({
            "schema": 1, "selected": self.a, "previout": None,
        }))
        shutil.rmtree(self.run)
        env = {**os.environ, "PYTHONPATH": str(ROOT / "pcp_sendspin"),
               "PYTHONDONTWRITEBYTECODE": "1", "SENDSPIN_UPDATE_PYTHON": sys.executable,
               "SENDSPIN_UPDATE_CODE_ROOT": str(UPDATER), "SENDSPIN_UPDATE_STATE_ROOT": str(self.state),
               "SENDSPIN_UPDATE_RUN_ROOT": str(self.run), "SENDSPIN_UPDATE_TRUST_ROOT": str(self.trust)}
        wrapper = ROOT / "overlay/bootstrap/usr/local/bin/pcp-sendspin-update"
        for action in ("boot-select", "status", "recover-factory"):
            response = subprocess.run([str(wrapper), action], env=env, capture_output=True, text=True, timeout=10)
            self.assertEqual(response.returncode, 0, response.stderr)
            status = json.loads(response.stdout)
            self.assertEqual(status["running"], self.a)
            self.assertTrue(status["recovery"])
        self.assertEqual(player_data(self.state), self.before)
