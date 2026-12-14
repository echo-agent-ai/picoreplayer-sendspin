import io
import json
import os
import subprocess
import tarfile
import tempfile
import unittest
from pathlib import Path

from pcp_sendspin import build


PROFILE = "pcp-11.1.0-sendspin-0.1.1-pcp-encrypted.1"
PREDECESSOR = "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1"
ROOT = Path(__file__).resolve().parents[1]


class EncryptedBuildTests(unittest.TestCase):
    def test_historical_clean_room_entrypoint_retains_its_own_profile(self):
        current = build.RELEASES[PROFILE]
        helpers = [p for p in build.rebuild_source_paths(current)
                   if p.name.startswith("build-image-clean-room")]
        self.assertEqual(len(helpers), 1)
        result = subprocess.run([str(helpers[0]), "--print-inputs"], check=True,
                                capture_output=True, text=True)
        selected = json.loads(result.stdout)["profile"]
        self.assertFalse(build.RELEASES[selected].buildable_with_current_overlays)
        self.assertEqual(selected, current.name)

    def test_historical_rebuild_keeps_original_clean_room_entrypoint(self):
        helpers = [p for p in build.rebuild_source_paths(build.RELEASES[PREDECESSOR])
                   if p.name.startswith("build-image-clean-room")]
        self.assertEqual(helpers, [ROOT / "scripts/build-image-clean-room.sh"])
        result = subprocess.run([str(helpers[0]), "--print-inputs"], check=True,
                                capture_output=True, text=True)
        self.assertEqual(json.loads(result.stdout)["profile"], PREDECESSOR)

    def test_clean_room_extraction_binds_its_own_helper_before_toolchain_acquisition(self):
        current = build.RELEASES[PROFILE]
        helper = next(p for p in build.rebuild_source_paths(current)
                      if p.name.startswith("build-image-clean-room"))
        self.assertEqual(helper.stat().st_mode & 0o777, 0o755)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "source.tar.gz"
            build.write_rebuild_source_bundle(current, archive)
            image = root / "image.img.xz"
            player = root / "player.tar.gz"
            image.touch()
            player.touch()
            tools = root / "tools"
            tools.mkdir()
            curl = tools / "curl"
            curl.write_text("#!/bin/sh\necho toolchain-acquisition-reached >&2\nexit 91\n")
            curl.chmod(0o755)
            env = dict(os.environ, PATH=f"{tools}:{os.environ['PATH']}",
                       TMPDIR=str(root), PCP_IMAGE_CONTAINER_RUNTIME="/bin/true",
                       PCP_SQUASHFS_DEB=str(root / "absent.deb"))

            def invoke(bundle):
                return subprocess.run(
                    [str(helper), str(bundle), build.sha256_file(bundle),
                     str(image), str(player), str(root / "output")],
                    env=env, capture_output=True, text=True,
                )

            valid = invoke(archive)
            self.assertEqual(valid.returncode, 91, valid.stderr)
            self.assertIn("toolchain-acquisition-reached", valid.stderr)

            altered = root / "altered.tar.gz"
            helper_member = f"picoreplayer-sendspin/{helper.relative_to(ROOT).as_posix()}"
            with tarfile.open(archive, "r:gz") as source, tarfile.open(altered, "w:gz") as target:
                for member in source.getmembers():
                    payload = source.extractfile(member) if member.isfile() else None
                    if member.name == helper_member:
                        with payload:
                            data = payload.read() + b"\n# altered helper\n"
                        member.size = len(data)
                        target.addfile(member, io.BytesIO(data))
                    else:
                        try:
                            target.addfile(member, payload)
                        finally:
                            if payload is not None:
                                payload.close()
            rejected = invoke(altered)
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn(f"bound tool differs from source-bundle member: {helper.relative_to(ROOT).as_posix()}",
                          rejected.stderr)
            self.assertNotIn("toolchain-acquisition-reached", rejected.stderr)
            self.assertFalse((root / "output").exists())
            self.assertFalse(list(root.glob("pcp-sendspin-source.*")))

    def test_encrypted_profile_retains_its_predecessor_and_defers_to_cpp(self):
        args = build.build_parser().parse_args([])
        self.assertEqual(args.profile, "pcp-11.1.0-sendspin-cpp-cli-web-updates.3")
        self.assertIn(PROFILE, build.RELEASES)
        current = build.RELEASES[PROFILE]
        previous = build.RELEASES[PREDECESSOR]
        self.assertFalse(current.buildable_with_current_overlays)
        self.assertEqual(current.superseded_by, "pcp-11.1.0-sendspin-cpp-cli-pcp.1")
        first_web = build.RELEASES[current.superseded_by].superseded_by
        self.assertEqual(first_web, "pcp-11.1.0-sendspin-cpp-cli-web-updates.1")
        second_web = build.RELEASES[first_web].superseded_by
        self.assertEqual(second_web, "pcp-11.1.0-sendspin-cpp-cli-web-updates.2")
        self.assertEqual(build.RELEASES[second_web].superseded_by, args.profile)
        self.assertFalse(previous.buildable_with_current_overlays)
        self.assertEqual(previous.superseded_by, PROFILE)
        self.assertEqual(current.image_sha256, previous.image_sha256)
        self.assertNotEqual(build.image_output_base(current), build.image_output_base(previous))
        self.assertEqual(build.main(["--profile", PREDECESSOR]), 1)

    def test_encrypted_rebuild_binds_complete_patched_player_inputs(self):
        self.assertIn(PROFILE, build.RELEASES)
        current = build.RELEASES[PROFILE]
        closure = {p.relative_to(ROOT).as_posix() for p in build.rebuild_source_paths(current)}
        for relative, digest in (
            (current.sendspin_patch_path, current.sendspin_patch_sha256),
            (current.sendspin_cli_patch_path, current.sendspin_cli_patch_sha256),
            (current.sendspin_builder_path, current.sendspin_builder_sha256),
        ):
            self.assertIn(relative, closure)
            self.assertEqual(build.sha256_file(ROOT / relative), digest)
        build.verify_release_patch_provenance(current)
        builder = ROOT / current.sendspin_builder_path
        result = subprocess.run([str(builder), "--print-inputs"], text=True, capture_output=True, check=True)
        self.assertIn(current.sendspin_library_revision, result.stdout)
        self.assertIn(current.sendspin_cli_revision, result.stdout)
        self.assertIn(current.sendspin_builder_image, result.stdout)


if __name__ == "__main__":
    unittest.main()
