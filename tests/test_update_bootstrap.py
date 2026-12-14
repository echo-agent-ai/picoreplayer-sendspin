import gzip
import hashlib
import importlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from pcp_sendspin import build
from test_build import WebOverlayTests
from update_fixture import COMPATIBILITY, ROOT, command, make_bundle


PROFILE = "pcp-11.1.0-sendspin-cpp-cli-web-updates.1"


def decode_newc(archive):
    """Independent archive reader: verify generated member types and contents."""
    payload = gzip.decompress(archive)
    position = 0
    members = {}
    while position + 110 <= len(payload):
        header = payload[position:position + 110]
        if header[:6] != b"070701":
            raise AssertionError("not a newc member")
        values = [int(header[i:i + 8], 16) for i in range(6, 110, 8)]
        size, namesize = values[6], values[11]
        name = payload[position + 110:position + 110 + namesize - 1].decode()
        body = (position + 110 + namesize + 3) & ~3
        if name == "TRAILER!!!":
            return members
        if name in members:
            raise AssertionError("duplicate archive member")
        members[name] = {"mode": values[1], "uid": values[2], "gid": values[3],
                         "mtime": values[5], "data": payload[body:body + size]}
        position = (body + size + 3) & ~3
    raise AssertionError("missing trailer")


class UpdateBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        try:
            self.bootstrap = importlib.import_module("pcp_sendspin.bootstrap")
        except ModuleNotFoundError:
            self.fail("Bootstrap generation and image layout are not implemented")
        self.fixture = make_bundle(self.root / "A", "test-A")

    def tree(self):
        functions, diagnostics = self.root / "functions", self.root / "diagnostics"
        functions.write_text(WebOverlayTests.STOCK_FUNCTIONS)
        diagnostics.write_text(WebOverlayTests.STOCK_DIAGNOSTICS)
        functions.chmod(0o755)
        diagnostics.chmod(0o755)
        tree = self.root / "bootstrap"
        self.bootstrap.prepare_bootstrap(functions, diagnostics, tree, COMPATIBILITY,
                                         self.fixture["generation"], self.fixture["public_key"])
        return tree

    def test_bootstrap_owns_shared_web_and_recovery(self):
        tree = self.tree()
        archive = self.bootstrap.bootstrap_archive(tree)
        members = decode_newc(archive)
        for name in ("usr/local/tce.installed/pcp-sendspin-bootstrap",
                     "usr/local/tce.installed/pcp-sendspin-www",
                     "var/www/cgi-bin/sendspin-update.cgi",
                     "usr/local/bin/pcp-sendspin-log-view",
                     "usr/local/share/pcp-sendspin-updater/update_format.py"):
            self.assertIn(name, members)
        patched = tree / "usr/local/share/pcp-sendspin/pcp-functions"
        self.assertIn('href="sendspin.cgi"', patched.read_text())
        # Execute the shipped post-link hook against real pre-existing stock files.
        live = self.root / "live"
        live.mkdir()
        (live / "pcp-functions").write_text("stock\n")
        (live / "diag_logs.cgi").write_text("stock\n")
        import os
        import subprocess
        subprocess.run([str(tree / "usr/local/tce.installed/pcp-sendspin-www")], check=True,
                       env={**os.environ, "PCP_SENDSPIN_NAV_SOURCE": str(patched),
                            "PCP_SENDSPIN_NAV_TARGET": str(live / "pcp-functions"),
                            "PCP_SENDSPIN_DIAG_SOURCE": str(tree / "usr/local/share/pcp-sendspin/diag_logs.cgi"),
                            "PCP_SENDSPIN_DIAG_TARGET": str(live / "diag_logs.cgi")})
        self.assertEqual((live / "pcp-functions").read_bytes(), patched.read_bytes())
        self.assertFalse((ROOT / "overlay/www/var/www/cgi-bin/sendspin-update.cgi").exists())
        self.assertFalse((ROOT / "overlay/www/usr/local/tce.installed/pcp-sendspin-www").exists())

    def test_extension_links_resolve_one_factory_generation(self):
        layout = self.root / "layout"
        generation = self.bootstrap.stage_factory(self.fixture["bundle"], self.fixture["public_key"],
                                                   COMPATIBILITY, layout)
        base = layout / "tce/sendspin/updates"
        self.assertEqual((base / "boot-selected").readlink().as_posix(), "releases/" + generation)
        selection = json.loads((base / "selection.json").read_text())
        self.assertEqual(selection, {"schema": 1, "selected": generation, "previous": None})
        for name, key in (("pcp-sendspin.tcz", "runtime"), ("pcp-sendspin-www.tcz", "web")):
            link = layout / "tce/optional" / name
            self.assertEqual(link.readlink().as_posix(), "../sendspin/updates/boot-selected/" + name)
            self.assertEqual(link.read_bytes(), self.fixture[key].read_bytes())
            self.assertEqual((link.parent / (name + ".md5.txt")).read_text(),
                             hashlib.md5(link.read_bytes()).hexdigest() + "  " + name + "\n")
        # The stock loader checks os.access as tc before sudo-mounting the TCZ.
        for directory in (base, base / "releases", base / "releases" / generation):
            self.assertEqual(directory.stat().st_mode & 0o055, 0o055)
        self.assertEqual((base / "releases" / generation / "pcp-sendspin.tcz").stat().st_mode & 0o044, 0o044)
        self.assertTrue(hasattr(build, "install_update_layout"), "No-root generation injection is not implemented")
        filesystem = self.root / "filesystem.ext4"
        with filesystem.open("wb") as image:
            image.truncate(8 * 1024 * 1024)
        command(["mke2fs", "-q", "-t", "ext4", "-F", filesystem])
        build.install_update_layout(filesystem, layout)
        exported = self.root / "exported"
        exported.mkdir()
        command(["debugfs", "-R", 'rdump /tce "' + str(exported) + '"', filesystem])
        for name in ("pcp-sendspin.tcz", "pcp-sendspin-www.tcz"):
            self.assertEqual((exported / "tce/optional" / name).read_bytes(),
                             (layout / "tce/optional" / name).read_bytes())
        command(["e2fsck", "-fn", filesystem])

    def test_bootstrap_archive_is_deterministic_and_closed(self):
        tree = self.tree()
        first = self.bootstrap.bootstrap_archive(tree)
        self.assertEqual(first, self.bootstrap.bootstrap_archive(tree))
        members = decode_newc(first)
        for name, member in members.items():
            self.assertFalse(name.startswith("/") or ".." in name.split("/"))
            self.assertEqual((member["uid"], member["gid"], member["mtime"]), (0, 0, 0))
            self.assertIn(member["mode"] & 0xf000, (0x4000, 0x8000))
            self.assertNotIn(b"BEGIN PRIVATE KEY", member["data"])
        unexpected = tree / "etc/unsafe"
        unexpected.parent.mkdir()
        unexpected.write_text("unowned")
        with self.assertRaisesRegex(ValueError, "owned|bootstrap"):
            self.bootstrap.bootstrap_archive(tree)

    def test_default_upgrade_preserves_signed_update_compatibility(self):
        profile = build.RELEASES[build.build_parser().parse_args([]).profile]
        self.assertEqual(profile.name, "pcp-11.1.0-sendspin-cpp-cli-web-updates.3")
        first = build.RELEASES[PROFILE]
        previous = build.RELEASES["pcp-11.1.0-sendspin-cpp-cli-web-updates.2"]
        self.assertTrue(profile.buildable_with_current_overlays)
        self.assertNotEqual(previous.sendspin_binary_sha256, first.sendspin_binary_sha256)
        self.assertEqual(profile.sendspin_binary_sha256, previous.sendspin_binary_sha256)
        for candidate, release in ((previous, "cpp-cli-v1.0.1-pcp.1-web-updates.2"),
                                   (profile, "cpp-cli-v1.0.1-pcp.1-web-updates.3")):
            with self.subTest(release=release), tempfile.TemporaryDirectory() as directory:
                version = build.stamp_runtime_version(Path(directory), candidate)
                self.assertEqual(version.read_text(), "v1.0.1-pcp.1\n")
                self.assertEqual((version.parent / "release").read_text(), release + "\n")
        lock = build.runtime_input_lock(profile)
        for historical in (first, previous):
            self.assertFalse(historical.buildable_with_current_overlays)
            self.assertEqual(self.bootstrap.compatibility_record(profile, lock),
                             self.bootstrap.compatibility_record(historical, lock))

    def test_original_web_profile_preserves_player_pins(self):
        self.assertIn(PROFILE, build.RELEASES)
        profile = build.RELEASES[PROFILE]
        previous = build.RELEASES["pcp-11.1.0-sendspin-cpp-cli-pcp.1"]
        self.assertFalse(previous.buildable_with_current_overlays)
        for attribute in ("sendspin_sha256", "sendspin_binary_sha256", "sendspin_cli_revision",
                          "sendspin_library_revision", "sendspin_patch_sha256", "sendspin_cli_patch_sha256",
                          "runtime_dependencies", "image_sha256"):
            self.assertEqual(getattr(profile, attribute), getattr(previous, attribute))
        target = self.bootstrap.compatibility_record(profile, build.runtime_input_lock(
            build.RELEASES[build.build_parser().parse_args([]).profile]))
        self.assertEqual(target["architecture"], "aarch64")
        self.assertEqual(target["state_schema"], "cpp-sdk-1d9ef34a97e5422ce634b162910e60001d213ced")
        self.assertNotEqual(build.image_output_base(profile), build.image_output_base(previous))
        with tempfile.TemporaryDirectory() as directory:
            version = build.stamp_runtime_version(Path(directory), profile)
            self.assertEqual(version.read_text(), "v0.3.0-pcp.1\n")
            self.assertEqual((version.parent / "release").read_text(), "cpp-cli-v0.3.0-pcp.1-web-updates.1\n")

    def test_inspector_rejects_missing_or_changed_generated_shared_web(self):
        import sys
        sys.path.insert(0, str(ROOT / "tests/fixtures"))
        import inspect_update_image
        self.assertTrue(hasattr(inspect_update_image, "verify_shared_web"), "Shared-web artifact inspection is absent")
        tree = self.tree()
        stock = {"pcp-functions": (0o755, WebOverlayTests.STOCK_FUNCTIONS.encode()),
                 "diag_logs.cgi": (0o755, WebOverlayTests.STOCK_DIAGNOSTICS.encode())}
        members = {name: (entry["mode"] & 0o777, entry["data"])
                   for name, entry in decode_newc(self.bootstrap.bootstrap_archive(tree)).items()}
        self.assertEqual(len(inspect_update_image.verify_shared_web(members, stock)), 2)
        for name in stock:
            path = "usr/local/share/pcp-sendspin/" + name
            for altered in ({key: value for key, value in members.items() if key != path},
                            dict(members, **{path: (0o644, members[path][1])}),
                            dict(members, **{path: (0o755, members[path][1] + b"unexpected change\n")})):
                with self.assertRaises(AssertionError):
                    inspect_update_image.verify_shared_web(altered, stock)
