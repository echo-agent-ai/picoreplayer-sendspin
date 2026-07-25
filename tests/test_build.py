import io
import lzma
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from pcp_sendspin.build import (
    BuildError,
    RELEASES,
    compress_image,
    debugfs_quote,
    debugfs_replace,
    patch_onboot,
    prepare_www_overlay,
    rewrite_tar_member,
    sha256_file,
    verify_sha256,
)


class ReleaseProfileTests(unittest.TestCase):
    def test_pcp_1110_profile_is_fully_pinned(self):
        profile = RELEASES["pcp-11.1.0-sendspin-0.1.1"]

        self.assertEqual(profile.pcp_version, "11.1.0")
        self.assertEqual(profile.sendspin_version, "v0.1.1")
        self.assertEqual(len(profile.image_sha256), 64)
        self.assertEqual(len(profile.sendspin_sha256), 64)
        self.assertIn("64Bit.img.xz", profile.image_url)
        self.assertIn("linux-arm64.tar.gz", profile.sendspin_url)


class HashTests(unittest.TestCase):
    def test_verifies_expected_sha256(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "artifact"
            path.write_bytes(b"sendspin")
            expected = "2c76af0d2afc90cdfc9166396451e7eac96433fccd5f3fecf73439a48b8b579a"

            self.assertEqual(sha256_file(path), expected)
            verify_sha256(path, expected, "test artifact")

    def test_rejects_hash_mismatch(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "artifact"
            path.write_bytes(b"wrong")

            with self.assertRaisesRegex(BuildError, "SHA-256 mismatch"):
                verify_sha256(path, "0" * 64, "test artifact")

    def test_image_compression_atomically_replaces_destination(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "image.img"
            output = Path(directory) / "image.img.xz"
            source.write_bytes(b"new image")
            output.write_bytes(b"old image")

            compress_image(source, output)

            with lzma.open(output, "rb") as compressed:
                self.assertEqual(compressed.read(), b"new image")
            self.assertFalse(Path(f"{output}.part").exists())


class OnbootPatchTests(unittest.TestCase):
    def test_appends_runtime_then_web_overlay(self):
        source = "pcp.tcz\npcp-11.1.0-www.tcz\n"

        patched = patch_onboot(source, "pcp-11.1.0-www.tcz")

        self.assertEqual(
            patched,
            "pcp.tcz\npcp-11.1.0-www.tcz\npcp-sendspin.tcz\npcp-sendspin-www.tcz\n",
        )

    def test_rejects_missing_or_duplicate_stock_web_extension(self):
        with self.assertRaisesRegex(BuildError, "web extension"):
            patch_onboot("pcp.tcz\n", "pcp-11.1.0-www.tcz")
        with self.assertRaisesRegex(BuildError, "web extension"):
            patch_onboot(
                "pcp-11.1.0-www.tcz\npcp-11.1.0-www.tcz\n",
                "pcp-11.1.0-www.tcz",
            )

    def test_rejects_already_customized_onboot(self):
        with self.assertRaisesRegex(BuildError, "already contains"):
            patch_onboot(
                "pcp.tcz\npcp-11.1.0-www.tcz\npcp-sendspin.tcz\n",
                "pcp-11.1.0-www.tcz",
            )


class WebOverlayTests(unittest.TestCase):
    STOCK_FUNCTIONS = """function pcp_navigation() {
\tlocal NAV=\"nav6\"
\tlocal TAB_STYLE_SQUEEZELITE=\"$NAV\"
\tcase \"$SCRIPT_NAME\" in
\t\tsqueezelite.cgi) local TAB_STYLE_SQUEEZELITE=\"${NAV}a\" ;;
\tesac
\techo '<a class=\"'$TAB_STYLE_SQUEEZELITE'\" href=\"squeezelite.cgi\">Squeezelite Settings</a>'
}
"""

    def test_navigation_is_installed_after_parallel_extension_loading(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            stock = root / "stock-pcp-functions"
            stock.write_text(self.STOCK_FUNCTIONS)
            stock.chmod(0o755)
            tree = root / "www-tree"

            prepare_www_overlay(stock, tree)

            conflicting_path = tree / "var/www/cgi-bin/pcp-functions"
            staged_navigation = tree / "usr/local/share/pcp-sendspin/pcp-functions"
            installer = tree / "usr/local/tce.installed/pcp-sendspin-www"
            self.assertFalse(conflicting_path.exists())
            self.assertIn('href="sendspin.cgi"', staged_navigation.read_text())
            self.assertTrue(installer.stat().st_mode & 0o111)

            live_navigation = root / "live/pcp-functions"
            live_navigation.parent.mkdir()
            live_navigation.write_text("stock navigation\n")
            env = {
                **os.environ,
                "PCP_SENDSPIN_NAV_SOURCE": str(staged_navigation),
                "PCP_SENDSPIN_NAV_TARGET": str(live_navigation),
            }
            subprocess.run([installer], env=env, check=True)

            self.assertTrue(live_navigation.is_symlink())
            self.assertEqual(live_navigation.resolve(), staged_navigation.resolve())
            self.assertIn('href="sendspin.cgi"', live_navigation.read_text())

class TarRewriteTests(unittest.TestCase):
    def test_rewrites_one_member_and_preserves_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "mydata.tgz"
            output = root / "patched.tgz"
            with tarfile.open(source, "w:gz") as archive:
                info = tarfile.TarInfo("usr/local/etc/init.d/pcp_startup.sh")
                payload = b"#!/bin/sh\necho original\n"
                info.size = len(payload)
                info.mode = 0o755
                info.uid = 123
                info.gid = 456
                info.uname = "root"
                info.gname = "staff"
                archive.addfile(info, io.BytesIO(payload))
                other = tarfile.TarInfo("etc/example")
                other_payload = b"untouched\n"
                other.size = len(other_payload)
                archive.addfile(other, io.BytesIO(other_payload))

            rewrite_tar_member(
                source,
                output,
                "usr/local/etc/init.d/pcp_startup.sh",
                lambda data: data.replace(b"original", b"patched"),
            )

            with tarfile.open(output, "r:gz") as archive:
                startup = archive.getmember("usr/local/etc/init.d/pcp_startup.sh")
                self.assertEqual(startup.mode, 0o755)
                self.assertEqual(startup.uid, 123)
                self.assertEqual(startup.gid, 456)
                self.assertEqual(archive.extractfile(startup).read(), b"#!/bin/sh\necho patched\n")
                self.assertEqual(archive.extractfile("etc/example").read(), b"untouched\n")

    def test_rejects_missing_or_duplicate_tar_member(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "mydata.tgz"
            output = root / "patched.tgz"
            with tarfile.open(source, "w:gz") as archive:
                info = tarfile.TarInfo("other")
                info.size = 0
                archive.addfile(info, io.BytesIO())

            with self.assertRaisesRegex(BuildError, "exactly once"):
                rewrite_tar_member(source, output, "missing", lambda data: data)


class DeterministicDebugfsTests(unittest.TestCase):
    def test_debugfs_arguments_are_quoted_for_whitespace(self):
        self.assertEqual(debugfs_quote("/tmp/path with spaces/file"), '"/tmp/path with spaces/file"')

    def test_debugfs_rejects_unsupported_path_delimiters(self):
        for path in ('/tmp/a"b', "/tmp/a\\b", "/tmp/a\nb"):
            with self.subTest(path=path), self.assertRaises(BuildError):
                debugfs_quote(path)

    @patch("pcp_sendspin.build.run")
    @patch("pcp_sendspin.build.subprocess.run")
    def test_writes_use_e2fsprogs_fixed_time(self, subprocess_run, run_command):
        subprocess_run.return_value.returncode = 0
        subprocess_run.return_value.stdout = ""
        subprocess_run.return_value.stderr = ""

        debugfs_replace(Path("filesystem.ext4"), "/tce/example", Path("example"))

        self.assertEqual(
            subprocess_run.call_args.kwargs["env"]["E2FSPROGS_FAKE_TIME"], "1"
        )
        self.assertEqual(run_command.call_args.kwargs["env"]["E2FSPROGS_FAKE_TIME"], "1")


if __name__ == "__main__":
    unittest.main()
