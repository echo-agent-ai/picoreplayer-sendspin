import io
from pathlib import Path
import tarfile
import tempfile
import unittest

from pcp_sendspin.source_bundle import SourceBundleError, extract_rebuild_source_bundle


PREFIX = "picoreplayer-sendspin"


PAYLOAD = b"payload\n"


def write_archive(path: Path, members: list[tarfile.TarInfo]) -> None:
    with tarfile.open(path, "w:gz") as archive:
        for member in members:
            payload = None
            if member.isfile():
                member.size = len(PAYLOAD)
                payload = io.BytesIO(PAYLOAD)
            archive.addfile(member, payload)


def regular(name: str) -> tarfile.TarInfo:
    member = tarfile.TarInfo(name)
    member.mode = 0o644
    member.uid = 0
    member.gid = 0
    member.mtime = 0
    return member


class SourceBundleExtractionTests(unittest.TestCase):
    def test_extracts_canonical_regular_files_and_directories(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "source.tar.gz"
            directory = tarfile.TarInfo(f"{PREFIX}/overlay")
            directory.type = tarfile.DIRTYPE
            directory.mode = 0o755
            directory.uid = directory.gid = directory.mtime = 0
            payload = regular(f"{PREFIX}/overlay/file")
            write_archive(archive, [directory, payload])

            destination = root / "extracted"
            extract_rebuild_source_bundle(archive, destination)

            self.assertEqual((destination / PREFIX / "overlay/file").read_bytes(), PAYLOAD)
            self.assertEqual(
                (destination / PREFIX / "overlay/file").stat().st_mode & 0o777,
                0o644,
            )

    def test_rejects_links_special_members_and_unsafe_names_before_extracting(self):
        malicious: list[tuple[str, list[tarfile.TarInfo]]] = []

        symlink = tarfile.TarInfo(f"{PREFIX}/overlay/link")
        symlink.type = tarfile.SYMTYPE
        symlink.linkname = "/tmp/unbound"
        malicious.append(("symbolic link", [symlink]))

        hardlink = tarfile.TarInfo(f"{PREFIX}/overlay/hardlink")
        hardlink.type = tarfile.LNKTYPE
        hardlink.linkname = f"{PREFIX}/overlay/file"
        malicious.append(("hard link", [hardlink]))

        fifo = tarfile.TarInfo(f"{PREFIX}/overlay/fifo")
        fifo.type = tarfile.FIFOTYPE
        malicious.append(("special member", [fifo]))

        malicious.extend(
            (
                ("absolute path", [regular("/absolute")]),
                ("parent traversal", [regular(f"{PREFIX}/../escape")]),
                ("outside prefix", [regular("other/file")]),
                (
                    "duplicate path",
                    [regular(f"{PREFIX}/same"), regular(f"{PREFIX}/same")],
                ),
                (
                    "duplicate path",
                    [regular(f"{PREFIX}/same"), regular(f"{PREFIX}/./same")],
                ),
            )
        )

        for expected, members in malicious:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                archive = root / "source.tar.gz"
                write_archive(archive, members)
                destination = root / "extracted"

                with self.assertRaisesRegex(SourceBundleError, expected):
                    extract_rebuild_source_bundle(archive, destination)

                self.assertFalse(destination.exists())

    def test_rejects_bound_tool_whose_live_bytes_differ(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "source.tar.gz"
            member = regular(f"{PREFIX}/scripts/tool.sh")
            write_archive(archive, [member])
            live = root / "tool.sh"
            live.write_bytes(b"different\n")
            live.chmod(0o644)
            destination = root / "extracted"

            with self.assertRaisesRegex(SourceBundleError, "bound tool differs"):
                extract_rebuild_source_bundle(
                    archive,
                    destination,
                    bound_files={"scripts/tool.sh": live},
                )

            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
