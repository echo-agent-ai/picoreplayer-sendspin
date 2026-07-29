import json
import hashlib
import io
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]
BUILDER = PROJECT_ROOT / "scripts/build-image-clean-room.sh"


class CleanRoomImageBuilderTests(unittest.TestCase):
    def test_reports_digest_pinned_image_and_hashed_native_input(self):
        result = subprocess.run(
            [BUILDER, "--print-inputs"],
            text=True,
            capture_output=True,
            check=False,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        inputs = json.loads(result.stdout)
        self.assertRegex(inputs["builder_image"], r"@sha256:[0-9a-f]{64}$")
        self.assertRegex(inputs["squashfs_deb_sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(inputs["squashfs_deb_url"].startswith("https://"))
        self.assertEqual(
            inputs["profile"],
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1",
        )

    def test_rejects_source_hash_mismatch_before_running_container(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.tar.gz"
            image = root / "image.img.xz"
            player = root / "player.tar.gz"
            output = root / "output"
            marker = root / "container-ran"
            fake_runtime = root / "fake-docker"
            source.write_bytes(b"source")
            image.write_bytes(b"image")
            player.write_bytes(b"player")
            fake_runtime.write_text(
                "#!/bin/sh\n"
                f"touch {marker}\n"
                "exit 99\n"
            )
            fake_runtime.chmod(0o755)
            env = {
                **os.environ,
                "PCP_IMAGE_CONTAINER_RUNTIME": str(fake_runtime),
            }

            result = subprocess.run(
                [
                    BUILDER,
                    source,
                    "0" * 64,
                    image,
                    player,
                    output,
                ],
                text=True,
                capture_output=True,
                env=env,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("source bundle SHA-256 mismatch", result.stderr)
            self.assertFalse(marker.exists())

    def test_rejects_hashed_source_bundle_link_before_running_container(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source.tar.gz"
            with tarfile.open(source, "w:gz") as archive:
                link = tarfile.TarInfo("picoreplayer-sendspin/overlay/runtime/escape")
                link.type = tarfile.SYMTYPE
                link.linkname = "/tmp/unbound"
                archive.addfile(link, io.BytesIO())
            image = root / "image.img.xz"
            player = root / "player.tar.gz"
            output = root / "output"
            marker = root / "container-ran"
            fake_runtime = root / "fake-docker"
            image.write_bytes(b"image")
            player.write_bytes(b"player")
            fake_runtime.write_text(
                "#!/bin/sh\n"
                f"touch {marker}\n"
                "exit 99\n"
            )
            fake_runtime.chmod(0o755)
            expected = hashlib.sha256(source.read_bytes()).hexdigest()
            env = {
                **os.environ,
                "PCP_IMAGE_CONTAINER_RUNTIME": str(fake_runtime),
                "PCP_SQUASHFS_DEB": str(root / "must-not-download.deb"),
            }

            result = subprocess.run(
                [BUILDER, source, expected, image, player, output],
                text=True,
                capture_output=True,
                env=env,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("symbolic link is not allowed", result.stderr)
            self.assertFalse(marker.exists())
            self.assertFalse((root / "must-not-download.deb").exists())


if __name__ == "__main__":
    unittest.main()
