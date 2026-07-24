"""Fail-closed patches for versioned piCorePlayer release artifacts."""

from __future__ import annotations

from dataclasses import dataclass
import struct
from typing import Callable


class PatchError(RuntimeError):
    """Raised when an expected upstream patch anchor is missing or ambiguous."""


@dataclass(frozen=True)
class MbrPartition:
    """One non-empty DOS/MBR partition entry."""

    index: int
    type_code: int
    start_sector: int
    sector_count: int
    sector_size: int = 512

    @property
    def byte_offset(self) -> int:
        return self.start_sector * self.sector_size

    @property
    def byte_length(self) -> int:
        return self.sector_count * self.sector_size


def parse_mbr_partitions(sector: bytes) -> list[MbrPartition]:
    """Parse non-empty primary partitions from the first 512-byte MBR sector."""

    if len(sector) < 512:
        raise ValueError("MBR sector must be at least 512 bytes")
    if sector[510:512] != b"\x55\xaa":
        raise ValueError("missing DOS MBR signature")

    partitions: list[MbrPartition] = []
    for index in range(4):
        entry_offset = 446 + index * 16
        _, _, type_code, _, start_sector, sector_count = struct.unpack_from(
            "<B3sB3sII", sector, entry_offset
        )
        if type_code == 0 or sector_count == 0:
            continue
        partitions.append(
            MbrPartition(
                index=index + 1,
                type_code=type_code,
                start_sector=start_sector,
                sector_count=sector_count,
            )
        )
    return partitions


def _insert_after_unique_line(
    text: str,
    predicate: Callable[[str], bool],
    inserted_line: str,
    anchor_name: str,
) -> str:
    lines = text.splitlines(keepends=True)
    matches = [index for index, line in enumerate(lines) if predicate(line)]
    if len(matches) != 1:
        raise PatchError(
            f"{anchor_name} navigation anchor must occur exactly once; found {len(matches)}"
        )
    index = matches[0]
    newline = "\r\n" if lines[index].endswith("\r\n") else "\n"
    lines.insert(index + 1, inserted_line + newline)
    return "".join(lines)


def patch_navigation(source: str) -> str:
    """Add one Sendspin tab to pCP's hardcoded navigation function."""

    if "TAB_STYLE_SENDSPIN" in source or 'href="sendspin.cgi"' in source:
        raise PatchError("navigation is already patched for Sendspin")

    patched = _insert_after_unique_line(
        source,
        lambda line: 'local TAB_STYLE_SQUEEZELITE="$NAV"' in line,
        '\tlocal TAB_STYLE_SENDSPIN="$NAV"',
        "style",
    )
    patched = _insert_after_unique_line(
        patched,
        lambda line: "squeezelite.cgi)" in line and "TAB_STYLE_SQUEEZELITE" in line,
        '\t\tsendspin.cgi)    local TAB_STYLE_SENDSPIN="${NAV}a" ;;',
        "active-tab",
    )
    patched = _insert_after_unique_line(
        patched,
        lambda line: 'href="squeezelite.cgi"' in line and "TAB_STYLE_SQUEEZELITE" in line,
        '\techo \'        <a class="\'$TAB_STYLE_SENDSPIN\'" href="sendspin.cgi" title="pCP - Sendspin Settings">Sendspin</a>\'',
        "link",
    )
    return patched


_STARTUP_ANCHOR = """#----------------------------------------------------------------------------------------
# LMS auto start
#----------------------------------------------------------------------------------------
"""

_STARTUP_BLOCK = """#----------------------------------------------------------------------------------------
# Start Sendspin after pCP has configured networking and audio.
# pcp-sendspin-start
#----------------------------------------------------------------------------------------
if [ -x /usr/local/etc/init.d/sendspin ] && [ -f /etc/sysconfig/tcedir/sendspin/enabled ]; then
\techo -n "${BLUE}Starting Sendspin...${NORMAL}"
\tif /usr/local/etc/init.d/sendspin boot; then
\t\techo " ${GREEN}Done.${NORMAL}"
\telse
\t\techo " ${RED}Failed.${NORMAL}"
\tfi
fi
# pcp-sendspin-end

"""


def patch_startup(source: str) -> str:
    """Insert the Sendspin boot hook immediately before pCP's LMS auto-start block."""

    if "# pcp-sendspin-start" in source:
        raise PatchError("startup script is already patched for Sendspin")
    count = source.count(_STARTUP_ANCHOR)
    if count != 1:
        raise PatchError(f"startup anchor must occur exactly once; found {count}")
    return source.replace(_STARTUP_ANCHOR, _STARTUP_BLOCK + _STARTUP_ANCHOR, 1)
