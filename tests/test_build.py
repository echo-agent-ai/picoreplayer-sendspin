import io
import lzma
import os
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from pcp_sendspin import build as build_module
from pcp_sendspin.build import (
    BuildError,
    RELEASES,
    build_parser,
    build_profile_sendspin,
    compress_image,
    debugfs_quote,
    debugfs_replace,
    image_toolchain_provenance,
    obtain_artifact,
    patch_onboot,
    prepare_shared_web_overlay,
    project_input_provenance,
    rewrite_tar_member,
    sha256_file,
    sha256_tree,
    stamp_runtime_version,
    write_rebuild_source_bundle,
    verify_release_patch_provenance,
    verify_sha256,
)


class ReleaseProfileTests(unittest.TestCase):
    def test_build_rejects_missing_or_conflicting_credentials_before_using_image(self):
        for options in ([], ["--signature", "sig", "--signing-key", "key"]):
            with self.subTest(options=options):
                result = subprocess.run([sys.executable, "-B", "-m", "pcp_sendspin.build",
                                         "--image", "/nonexistent/image", *options],
                                        capture_output=True, text=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("--signing-key", result.stderr)
                self.assertIn("--signature", result.stderr)
                self.assertNotIn("unrecognized arguments", result.stderr)

    def test_current_overlay_compatible_profile_is_the_cli_default(self):
        args = build_parser().parse_args([])

        self.assertEqual(
            args.profile,
            "pcp-11.1.0-sendspin-cpp-cli-web-updates.3",
        )

    def test_pcp_1110_profile_is_fully_pinned(self):
        profile = RELEASES["pcp-11.1.0-sendspin-0.1.1"]

        self.assertEqual(profile.pcp_version, "11.1.0")
        self.assertEqual(profile.sendspin_version, "v0.1.1")
        self.assertEqual(len(profile.image_sha256), 64)
        self.assertEqual(len(profile.sendspin_sha256), 64)
        self.assertIn("64Bit.img.xz", profile.image_url)
        self.assertIn("linux-arm64.tar.gz", profile.sendspin_url)

    def test_artwork_fix_profile_is_local_only_and_fully_pinned(self):
        profile = RELEASES["pcp-11.1.0-sendspin-0.1.1-pcp-artwork-fix.1"]

        self.assertEqual(profile.pcp_version, "11.1.0")
        self.assertEqual(profile.sendspin_version, "v0.1.1-pcp-artwork-fix.1")
        self.assertIsNone(profile.sendspin_url)
        self.assertEqual(
            profile.sendspin_sha256,
            "48344df930258fb0eb9024a0e32036a7846630ca2ce161f5c6e38b835326d3d6",
        )
        self.assertEqual(
            profile.sendspin_cli_revision,
            "5a382d305513f29b5093b73522bbc3b4650a1cb2",
        )
        self.assertEqual(
            profile.sendspin_library_revision,
            "830294f67f2a19607a7cdab0e11a3a3f71bd2749",
        )
        self.assertEqual(profile.sendspin_go_version, "go1.25.12")
        self.assertEqual(
            profile.sendspin_patch_sha256,
            "e325666d49e56f0747e401f1a1656728fa9af1ebce93af72e92664b9acb97615",
        )

    def test_volume_safety_profile_is_local_only_and_fully_pinned(self):
        profile = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-volume-safety-fix.1"
        ]

        self.assertEqual(profile.pcp_version, "11.1.0")
        self.assertEqual(
            profile.sendspin_version, "v0.1.1-pcp-volume-safety-fix.1"
        )
        self.assertIsNone(profile.sendspin_url)
        self.assertEqual(
            profile.sendspin_sha256,
            "b3b6387243f0962f8ff325e881c696eb82973956f7df17a073a67b9fbd3e774f",
        )
        self.assertEqual(profile.sendspin_go_version, "go1.25.12")
        self.assertEqual(
            profile.sendspin_patch_path,
            "patches/sendspin-go-v1.8.2-pcp-safety-fixes.patch",
        )
        self.assertEqual(
            profile.sendspin_patch_sha256,
            "6a595cf76f9153a2ecd08d25a13e00b511007c7b0066df4d3ba64828b486b290",
        )
        self.assertEqual(
            profile.sendspin_cli_patch_path,
            "patches/sendspin-go-cli-v0.1.1-volume-safety.patch",
        )
        self.assertEqual(
            profile.sendspin_cli_patch_sha256,
            "8e3c3a0194fff0f94c51f7aae4fcb306d93c18eac9dad2d4e2eaf17f0fd816d0",
        )

    def test_equalizer_safety_profile_is_local_only_and_fully_pinned(self):
        profile = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-safety-fix.2"
        ]

        self.assertEqual(profile.pcp_version, "11.1.0")
        self.assertEqual(
            profile.sendspin_version, "v0.1.1-pcp-equalizer-safety-fix.2"
        )
        self.assertIsNone(profile.sendspin_url)
        self.assertEqual(
            profile.sendspin_sha256,
            "d1eb42d580545f9113108bc377332712b6444eff4d0570a49c57e20a35c7a236",
        )
        self.assertEqual(profile.sendspin_go_version, "go1.25.12")
        self.assertEqual(
            profile.sendspin_patch_sha256,
            "0f966e051a703c261f2c97b3323e9b9a47dbc4debc0b48e77028f9045c4362c7",
        )
        self.assertEqual(
            profile.sendspin_cli_patch_sha256,
            "ff30f1b7b9f1afed4d39ff53c711c9b8aba142e5d72eb16e94f59d9a4a14ee40",
        )

    def test_equalizer_dropdown_profile_is_local_only_and_fully_pinned(self):
        profile = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.3"
        ]

        self.assertEqual(profile.pcp_version, "11.1.0")
        self.assertEqual(
            profile.sendspin_version, "v0.1.1-pcp-equalizer-dropdown.3"
        )
        self.assertIsNone(profile.sendspin_url)
        self.assertEqual(
            profile.sendspin_sha256,
            "e8d0d19aed3dae07751cc11bd6adabe8c5ed8fef8769c72017a4f28a47066d4e",
        )
        self.assertEqual(profile.sendspin_go_version, "go1.25.12")
        self.assertEqual(
            profile.sendspin_patch_path,
            "patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown.3.patch",
        )
        self.assertEqual(
            profile.sendspin_patch_sha256,
            "bf356aed4130625a749da5713978ad7d92bc8dadb6d78c9275b3bf4db8fb8038",
        )
        self.assertEqual(
            profile.sendspin_cli_patch_path,
            "patches/sendspin-go-cli-v0.1.1-equalizer-dropdown.patch",
        )
        self.assertEqual(
            profile.sendspin_cli_patch_sha256,
            "cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67",
        )

    def test_equalizer_dropdown_4_profile_has_clean_room_builder_provenance(self):
        profile = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.4"
        ]

        self.assertEqual(
            profile.sendspin_version, "v0.1.1-pcp-equalizer-dropdown.4"
        )
        self.assertIsNone(profile.sendspin_url)
        self.assertEqual(
            profile.sendspin_sha256,
            "a546694bbd53be1d4fa7c1608f20dc387b20ad8787e4272bf65f5e4cdd7ab7c5",
        )
        self.assertEqual(
            profile.sendspin_binary_sha256,
            "02152f4fc1892253030676d05faa3100af147cc0fd7b203f6e0521cbc388d322",
        )
        self.assertIsNotNone(profile.sendspin_builder_image)
        self.assertIsNotNone(profile.sendspin_go_archive_sha256)
        self.assertIsNotNone(profile.sendspin_builder_path)
        assert profile.sendspin_builder_image is not None
        assert profile.sendspin_go_archive_sha256 is not None
        assert profile.sendspin_builder_path is not None
        self.assertRegex(profile.sendspin_builder_image, r"@sha256:[0-9a-f]{64}$")
        self.assertRegex(profile.sendspin_go_archive_sha256, r"^[0-9a-f]{64}$")
        self.assertEqual(len(profile.sendspin_native_input_sha256s), 2)
        self.assertTrue(all(len(value) == 64 for value in profile.sendspin_native_input_sha256s))
        builder = Path(__file__).resolve().parents[1] / profile.sendspin_builder_path
        self.assertEqual(sha256_file(builder), profile.sendspin_builder_sha256)

    def test_equalizer_dropdown_5_profile_has_readiness_overlay_provenance(self):
        previous = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.4"
        ]
        current = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5"
        ]

        self.assertEqual(
            current.sendspin_version, "v0.1.1-pcp-equalizer-dropdown.5"
        )
        self.assertIsNone(current.sendspin_url)
        self.assertEqual(current.sendspin_patch_path, previous.sendspin_patch_path)
        self.assertEqual(
            current.sendspin_patch_sha256, previous.sendspin_patch_sha256
        )
        self.assertEqual(
            current.sendspin_cli_patch_path, previous.sendspin_cli_patch_path
        )
        self.assertEqual(
            current.sendspin_cli_patch_sha256,
            previous.sendspin_cli_patch_sha256,
        )
        self.assertEqual(current.sendspin_builder_path, previous.sendspin_builder_path)
        self.assertEqual(
            current.sendspin_builder_sha256, previous.sendspin_builder_sha256
        )
        self.assertEqual(len(current.sendspin_sha256), 64)
        self.assertIsNotNone(current.sendspin_binary_sha256)
        assert current.sendspin_binary_sha256 is not None
        self.assertEqual(len(current.sendspin_binary_sha256), 64)
        self.assertFalse(previous.buildable_with_current_overlays)
        self.assertEqual(previous.superseded_by, current.name)
        self.assertFalse(current.buildable_with_current_overlays)
        self.assertEqual(
            current.superseded_by,
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1",
        )

    def test_diagnostics_profile_reuses_dropdown_5_player_with_unique_image_identity(self):
        previous = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5"
        ]
        current = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1"
        ]

        self.assertEqual(current.sendspin_version, previous.sendspin_version)
        self.assertEqual(current.sendspin_sha256, previous.sendspin_sha256)
        self.assertEqual(
            current.sendspin_binary_sha256,
            previous.sendspin_binary_sha256,
        )
        self.assertEqual(current.sendspin_patch_path, previous.sendspin_patch_path)
        self.assertEqual(
            current.sendspin_cli_patch_path,
            previous.sendspin_cli_patch_path,
        )
        self.assertEqual(
            current.artifact_version,
            "v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1",
        )
        self.assertEqual(
            build_module.image_output_base(current),
            "piCorePlayer11.1.0-sendspin-"
            "v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64",
        )
        self.assertFalse(current.buildable_with_current_overlays)
        self.assertEqual(current.superseded_by, "pcp-11.1.0-sendspin-0.1.1-pcp-encrypted.1")

    def test_historical_equalizer_profile_is_preserved_but_not_rebuilt_with_new_overlays(self):
        historical = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-safety-fix.2"
        ]
        current = RELEASES[
            "pcp-11.1.0-sendspin-cpp-cli-web-updates.3"
        ]

        self.assertFalse(historical.buildable_with_current_overlays)
        self.assertEqual(
            historical.superseded_by,
            "pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1",
        )
        self.assertTrue(current.buildable_with_current_overlays)
        self.assertIsNone(current.superseded_by)

    def test_recorded_patch_hashes_match_tracked_patch_files(self):
        for profile in RELEASES.values():
            with self.subTest(profile=profile.name):
                # Historical builders and input locks live in their rebuild-source
                # bundles. Their patches are still in this checkout.
                if not profile.buildable_with_current_overlays:
                    profile = replace(profile, additional_source_hashes=())
                verify_release_patch_provenance(profile)

    def test_recorded_patches_are_well_formed_git_diffs(self):
        checked = set()
        for profile in RELEASES.values():
            for relative_path in (
                profile.sendspin_patch_path,
                profile.sendspin_cli_patch_path,
            ):
                if relative_path is None or relative_path in checked:
                    continue
                checked.add(relative_path)
                patch_path = Path(__file__).resolve().parents[1] / relative_path
                result = subprocess.run(
                    ["git", "apply", "--numstat", str(patch_path)],
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    f"malformed patch {relative_path}: {result.stderr}",
                )

    def test_patch_provenance_rejects_a_hash_mismatch(self):
        profile = RELEASES[
            "pcp-11.1.0-sendspin-0.1.1-pcp-volume-safety-fix.1"
        ]
        altered = replace(profile, sendspin_cli_patch_sha256="0" * 64)

        with self.assertRaisesRegex(BuildError, "SHA-256 mismatch"):
            verify_release_patch_provenance(altered)

    def test_profiles_record_source_provenance(self):
        for profile in RELEASES.values():
            with self.subTest(profile=profile.name):
                self.assertEqual(len(profile.sendspin_cli_revision), 40)
                self.assertEqual(len(profile.sendspin_library_revision), 40)
                if profile.player_backend == "cpp":
                    self.assertIsNone(profile.sendspin_go_version)
                    self.assertRegex(profile.sendspin_binary_sha256, r"^[0-9a-f]{64}$")
                else:
                    self.assertTrue(profile.sendspin_go_version.startswith("go1."))
                self.assertEqual(
                    profile.sendspin_patch_path is None,
                    profile.sendspin_patch_sha256 is None,
                )
                self.assertEqual(
                    profile.sendspin_cli_patch_path is None,
                    profile.sendspin_cli_patch_sha256 is None,
                )
                if profile.sendspin_patch_sha256 is not None:
                    self.assertEqual(len(profile.sendspin_patch_sha256), 64)
                if profile.sendspin_cli_patch_sha256 is not None:
                    self.assertEqual(len(profile.sendspin_cli_patch_sha256), 64)


class ArtifactSelectionTests(unittest.TestCase):
    def test_local_only_artifact_requires_an_explicit_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(BuildError, "--sendspin"):
                obtain_artifact(
                    None,
                    None,
                    "0" * 64,
                    Path(temporary),
                    "Sendspin player",
                    "--sendspin",
                )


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


class ImageToolchainProvenanceTests(unittest.TestCase):
    def test_records_versions_and_binary_hashes_for_image_build_tools(self):
        provenance = image_toolchain_provenance()

        python = provenance["python"]
        self.assertTrue(python["version"])
        self.assertRegex(python["executable_sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(python["lzma_extension_sha256"], r"^[0-9a-f]{64}$")
        self.assertTrue(python["liblzma_version"])
        for command in ("debugfs", "e2fsck", "mksquashfs", "unsquashfs"):
            with self.subTest(command=command):
                recorded = provenance[command]
                self.assertTrue(recorded["version"])
                self.assertRegex(recorded["binary_sha256"], r"^[0-9a-f]{64}$")


class RuntimeVersionStampTests(unittest.TestCase):
    def test_stamps_artifact_version_into_runtime_tree(self):
        with tempfile.TemporaryDirectory() as tempdir:
            tree = Path(tempdir)
            profile = RELEASES["pcp-11.1.0-sendspin-0.1.1"]

            version_file = stamp_runtime_version(tree, profile)

            self.assertEqual(version_file.read_text(), "v0.1.1\n")
            self.assertEqual(
                version_file,
                tree / "usr/local/share/pcp-sendspin/version",
            )

    def test_stamp_overwrites_existing_version_file(self):
        with tempfile.TemporaryDirectory() as tempdir:
            tree = Path(tempdir)
            target = tree / "usr/local/share/pcp-sendspin"
            target.mkdir(parents=True)
            (target / "version").write_text("stale\n")

            stamp_runtime_version(tree, RELEASES["pcp-11.1.0-sendspin-0.1.1"])

            self.assertEqual(
                (target / "version").read_text(), "v0.1.1\n"
            )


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

    STOCK_DIAGNOSTICS = """#!/bin/sh
PCPLOGS=$(ls \"$LOGDIR\" | grep pcp_ | grep log)
[ x\"$PCPLOGS\" != x\"\" ] && LOGS=$PCPLOGS
CWD=$(pwd)
LMSLOGS=$(cd \"${LOGDIR}\"; ls slimserver/*.log)
cd $CWD
[ x\"$LMSLOGS\" != x\"\" ] && LOGS=${LOGS}\" \"$LMSLOGS
[ x\"$LOGS\" = x\"\" ] && FIRST=\"No log files found.\" || FIRST=\"All\"
for LOG in $LOGS; do
    LOGNAME=$(echo ${LOG:4} | sed -e 's/.log//' -e 's/[._]/ /g')
done
function pcp_log_show() {
    pcp_table_top \"Show log file(s)\"
    if [ \"$SELECTION\" = \"All\" ]; then
        for LOG in $LOGS; do
            pcp_textarea_inform \"$LOG\" 'cat ${LOGDIR}/$LOG' 250
        done
    else
        pcp_textarea_inform \"$SELECTION\" 'cat ${LOGDIR}/$SELECTION' 250
    fi
    pcp_table_end
}
[ \"$ACTION\" = \"Show\" ] && pcp_log_show
"""

    @staticmethod
    def installer_command(installer: Path) -> list[str | Path]:
        busybox = os.environ.get("PCP_TEST_BUSYBOX")
        return [busybox, "ash", installer] if busybox else [installer]

    def test_navigation_and_diagnostics_are_installed_after_parallel_extension_loading(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            stock = root / "stock-pcp-functions"
            stock.write_text(self.STOCK_FUNCTIONS)
            stock.chmod(0o755)
            stock_diagnostics = root / "stock-diag_logs.cgi"
            stock_diagnostics.write_text(self.STOCK_DIAGNOSTICS)
            stock_diagnostics.chmod(0o755)
            tree = root / "www-tree"

            prepare_shared_web_overlay(stock, stock_diagnostics, tree)

            conflicting_navigation = tree / "var/www/cgi-bin/pcp-functions"
            conflicting_diagnostics = tree / "var/www/cgi-bin/diag_logs.cgi"
            staged_navigation = tree / "usr/local/share/pcp-sendspin/pcp-functions"
            staged_diagnostics = tree / "usr/local/share/pcp-sendspin/diag_logs.cgi"
            installer = tree / "usr/local/tce.installed/pcp-sendspin-www"
            self.assertFalse(conflicting_navigation.exists())
            self.assertFalse(conflicting_diagnostics.exists())
            self.assertIn('href="sendspin.cgi"', staged_navigation.read_text())
            self.assertIn(
                "# pcp-sendspin-diagnostics-start",
                staged_diagnostics.read_text(),
            )
            self.assertIn(
                "/usr/local/bin/pcp-sendspin-log-view",
                staged_diagnostics.read_text(),
            )
            self.assertTrue(installer.stat().st_mode & 0o111)

            live_navigation = root / "live/pcp-functions"
            live_navigation.parent.mkdir()
            live_navigation.write_text("stock navigation\n")
            live_diagnostics = root / "live/diag_logs.cgi"
            live_diagnostics.write_text("stock diagnostics\n")
            env = {
                **os.environ,
                "PCP_SENDSPIN_NAV_SOURCE": str(staged_navigation),
                "PCP_SENDSPIN_NAV_TARGET": str(live_navigation),
                "PCP_SENDSPIN_DIAG_SOURCE": str(staged_diagnostics),
                "PCP_SENDSPIN_DIAG_TARGET": str(live_diagnostics),
            }
            subprocess.run(self.installer_command(installer), env=env, check=True)

            self.assertTrue(live_navigation.is_symlink())
            self.assertEqual(live_navigation.resolve(), staged_navigation.resolve())
            self.assertIn('href="sendspin.cgi"', live_navigation.read_text())
            self.assertTrue(live_diagnostics.is_symlink())
            self.assertEqual(live_diagnostics.resolve(), staged_diagnostics.resolve())
            self.assertIn(
                "# pcp-sendspin-diagnostics-start",
                live_diagnostics.read_text(),
            )

    def test_installer_preflights_both_web_patches_before_replacing_either(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            stock = root / "stock-pcp-functions"
            stock.write_text(self.STOCK_FUNCTIONS)
            stock.chmod(0o755)
            stock_diagnostics = root / "stock-diag_logs.cgi"
            stock_diagnostics.write_text(self.STOCK_DIAGNOSTICS)
            stock_diagnostics.chmod(0o755)
            tree = root / "www-tree"
            prepare_shared_web_overlay(stock, stock_diagnostics, tree)

            staged_navigation = tree / "usr/local/share/pcp-sendspin/pcp-functions"
            missing_diagnostics = tree / "usr/local/share/pcp-sendspin/missing.cgi"
            installer = tree / "usr/local/tce.installed/pcp-sendspin-www"
            live = root / "live"
            live.mkdir()
            live_navigation = live / "pcp-functions"
            live_diagnostics = live / "diag_logs.cgi"
            live_navigation.write_text("original navigation\n")
            live_diagnostics.write_text("original diagnostics\n")
            env = {
                **os.environ,
                "PCP_SENDSPIN_NAV_SOURCE": str(staged_navigation),
                "PCP_SENDSPIN_NAV_TARGET": str(live_navigation),
                "PCP_SENDSPIN_DIAG_SOURCE": str(missing_diagnostics),
                "PCP_SENDSPIN_DIAG_TARGET": str(live_diagnostics),
            }

            result = subprocess.run(
                self.installer_command(installer),
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )

            self.assertNotEqual(result.returncode, 0)
            self.assertIn("patched diagnostics is missing", result.stderr)
            self.assertFalse(live_navigation.is_symlink())
            self.assertFalse(live_diagnostics.is_symlink())
            self.assertEqual(live_navigation.read_text(), "original navigation\n")
            self.assertEqual(live_diagnostics.read_text(), "original diagnostics\n")

class TreeHashTests(unittest.TestCase):
    def test_tree_hash_binds_relative_paths_modes_and_contents(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            first = root / "a"
            first.write_text("payload\n")
            first.chmod(0o644)
            original = sha256_tree(root)

            first.chmod(0o755)
            changed_mode = sha256_tree(root)
            first.rename(root / "b")
            changed_path = sha256_tree(root)
            (root / "b").write_text("different\n")
            changed_content = sha256_tree(root)

            self.assertEqual(len({original, changed_mode, changed_path, changed_content}), 4)


class RebuildSourceBundleTests(unittest.TestCase):
    def test_bundle_is_deterministic_and_binds_rebuild_input_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            for relative, payload, mode in (
                ("pcp_sendspin/__init__.py", "", 0o644),
                ("pcp_sendspin/build.py", "builder\n", 0o644),
                ("pcp_sendspin/patching.py", "patching\n", 0o644),
                ("pcp_sendspin/source_bundle.py", "source bundle validator\n", 0o644),
                ("overlay/runtime/service", "runtime\n", 0o755),
                ("overlay/www/sendspin.cgi", "web\n", 0o755),
                ("scripts/build.sh", "#!/bin/sh\n", 0o755),
                ("scripts/build-image-clean-room.sh", "#!/bin/sh\n", 0o755),
                ("scripts/build-player.sh", "#!/bin/sh\n", 0o755),
                ("patches/library.patch", "library patch\n", 0o644),
                ("patches/cli.patch", "cli patch\n", 0o644),
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(payload)
                path.chmod(mode)
            profile = replace(
                RELEASES["pcp-11.1.0-sendspin-0.1.1"],
                sendspin_builder_path="scripts/build-player.sh",
                sendspin_patch_path="patches/library.patch",
                sendspin_cli_patch_path="patches/cli.patch",
            )
            first = Path(temporary) / "first.tar.gz"
            second = Path(temporary) / "second.tar.gz"

            write_rebuild_source_bundle(profile, first, project_root=root)
            write_rebuild_source_bundle(profile, second, project_root=root)
            first_provenance = project_input_provenance(profile, project_root=root)

            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(
                first_provenance["rebuild_source_sha256"],
                sha256_file(first),
            )
            with tarfile.open(first, "r:gz") as archive:
                members = {member.name: member for member in archive.getmembers()}
                service = members["picoreplayer-sendspin/overlay/runtime/service"]
                self.assertEqual(service.mode, 0o755)
                self.assertEqual(service.mtime, 0)
                self.assertEqual(service.uid, 0)
                self.assertEqual(service.gid, 0)
                extracted = archive.extractfile(service)
                self.assertIsNotNone(extracted)
                assert extracted is not None
                self.assertEqual(extracted.read(), b"runtime\n")

            (root / "overlay/runtime/service").write_text("changed\n")
            changed = Path(temporary) / "changed.tar.gz"
            write_rebuild_source_bundle(profile, changed, project_root=root)
            self.assertNotEqual(sha256_file(first), sha256_file(changed))
            changed_provenance = project_input_provenance(profile, project_root=root)
            self.assertNotEqual(
                first_provenance["rebuild_source_sha256"],
                changed_provenance["rebuild_source_sha256"],
            )

    def test_rejects_descendant_symlink_even_when_target_is_inside_project(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            for relative in (
                "pcp_sendspin/__init__.py",
                "pcp_sendspin/build.py",
                "pcp_sendspin/patching.py",
                "pcp_sendspin/source_bundle.py",
                "overlay/runtime/real",
                "overlay/www/real",
                "scripts/build.sh",
                "scripts/build-image-clean-room.sh",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("payload\n")
            (root / "overlay/runtime/linked").symlink_to("real")
            profile = RELEASES["pcp-11.1.0-sendspin-0.1.1"]

            with self.assertRaisesRegex(BuildError, "symbolic link"):
                write_rebuild_source_bundle(
                    profile,
                    Path(temporary) / "source.tar.gz",
                    project_root=root,
                )

    def test_rejects_special_descendant(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "project"
            for relative in (
                "pcp_sendspin/__init__.py",
                "pcp_sendspin/build.py",
                "pcp_sendspin/patching.py",
                "pcp_sendspin/source_bundle.py",
                "overlay/www/real",
                "scripts/build.sh",
                "scripts/build-image-clean-room.sh",
            ):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("payload\n")
            runtime = root / "overlay/runtime"
            runtime.mkdir(parents=True)
            os.mkfifo(runtime / "named-pipe")
            profile = RELEASES["pcp-11.1.0-sendspin-0.1.1"]

            with self.assertRaisesRegex(BuildError, "unsupported rebuild source type"):
                write_rebuild_source_bundle(
                    profile,
                    Path(temporary) / "source.tar.gz",
                    project_root=root,
                )


class ProfilePlayerBuildTests(unittest.TestCase):
    def test_verified_profile_builder_materializes_and_reuses_archive(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            scripts = root / "scripts"
            scripts.mkdir()
            fixture = root / "fixture.tar.gz"
            fixture.write_bytes(b"deterministic-player-archive")
            marker = root / "builder-runs"
            builder = scripts / "build-player.sh"
            builder.write_text(
                "#!/bin/sh\n"
                "set -eu\n"
                "mkdir -p \"$2\"\n"
                "cp \"$TEST_PLAYER_ARCHIVE\" \"$2/sendspin-player-linux-arm64-$1.tar.gz\"\n"
                "echo run >> \"$TEST_PLAYER_MARKER\"\n"
            )
            builder.chmod(0o755)
            profile = replace(
                RELEASES["pcp-11.1.0-sendspin-0.1.1"],
                name="generated-test",
                sendspin_version="v0.1.1-generated-test",
                sendspin_url=None,
                sendspin_sha256=sha256_file(fixture),
                sendspin_builder_path="scripts/build-player.sh",
                sendspin_builder_sha256=sha256_file(builder),
            )
            cache = root / "cache"
            env = {
                "TEST_PLAYER_ARCHIVE": str(fixture),
                "TEST_PLAYER_MARKER": str(marker),
            }

            with patch.dict(os.environ, env):
                first = build_profile_sendspin(profile, cache, project_root=root)
                second = build_profile_sendspin(profile, cache, project_root=root)

            self.assertEqual(first, second)
            self.assertEqual(sha256_file(first), profile.sendspin_sha256)
            self.assertEqual(marker.read_text(), "run\n")

    def test_tampered_profile_builder_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            builder = root / "builder.sh"
            builder.write_text("#!/bin/sh\nexit 99\n")
            builder.chmod(0o755)
            profile = replace(
                RELEASES["pcp-11.1.0-sendspin-0.1.1"],
                name="tampered-builder-test",
                sendspin_url=None,
                sendspin_builder_path="builder.sh",
                sendspin_builder_sha256="0" * 64,
            )

            with self.assertRaisesRegex(BuildError, "SHA-256.*builder"):
                build_profile_sendspin(profile, root / "cache", project_root=root)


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
