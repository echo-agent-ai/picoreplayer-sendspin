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


def patch_diagnostics_logs(source: str) -> str:
    """Add the fixed Sendspin log to pCP's diagnostics log viewer safely."""

    marker = "# pcp-sendspin-diagnostics-start"
    if marker in source or "pcp-sendspin-log-view" in source:
        raise PatchError("diagnostics log viewer is already patched for Sendspin")

    lines = source.splitlines(keepends=True)
    newline = "\r\n" if any(line.endswith("\r\n") for line in lines) else "\n"

    list_anchor = '[ x"$LMSLOGS" != x"" ] && LOGS=${LOGS}" "$LMSLOGS'
    list_matches = [
        index for index, line in enumerate(lines) if line.strip() == list_anchor
    ]
    if len(list_matches) != 1:
        raise PatchError(
            "diagnostics log-list anchor must occur exactly once; "
            f"found {len(list_matches)}"
        )
    list_block = (
        f"{marker}{newline}"
        f'SENDSPIN_LOG_NAME="sendspin-player.log"{newline}'
        f'[ -r "${{LOGDIR}}/${{SENDSPIN_LOG_NAME}}" ] && '
        f'LOGS="${{LOGS:-}}${{LOGS:+ }}${{SENDSPIN_LOG_NAME}}"{newline}'
        f"# pcp-sendspin-diagnostics-end{newline}"
    )
    lines.insert(list_matches[0] + 1, list_block)

    name_anchor = "LOGNAME=$(echo ${LOG:4} | sed -e 's/.log//' -e 's/[._]/ /g')"
    name_matches = [
        index for index, line in enumerate(lines) if line.strip() == name_anchor
    ]
    if len(name_matches) != 1:
        raise PatchError(
            "diagnostics log-name anchor must occur exactly once; "
            f"found {len(name_matches)}"
        )
    name_index = name_matches[0]
    indent = lines[name_index][: len(lines[name_index]) - len(lines[name_index].lstrip())]
    lines[name_index] = (
        f'{indent}if [ "$LOG" = "$SENDSPIN_LOG_NAME" ]; then{newline}'
        f'{indent}\tLOGNAME="Sendspin player"{newline}'
        f"{indent}else{newline}"
        f"{indent}\t{name_anchor}{newline}"
        f"{indent}fi{newline}"
    )

    function_starts = [
        index
        for index, line in enumerate(lines)
        if line.strip() == "function pcp_log_show() {"
    ]
    call_ends = [
        index
        for index, line in enumerate(lines)
        if line.strip() == '[ "$ACTION" = "Show" ] && pcp_log_show'
    ]
    if (
        len(function_starts) != 1
        or len(call_ends) != 1
        or function_starts[0] >= call_ends[0]
    ):
        raise PatchError(
            "diagnostics log-show anchor must contain exactly one ordered function/call pair"
        )

    generic_log_command = (
        r'cat ${LOGDIR}/$LOG_TO_SHOW | sed "s/\u001b//g" | '
        r'sed "s/\x0d//g" | '
        r'sed -r "s/\[([0-9]{1,2}(;[0-9]{1,2}?)?)?[m|K]//g"'
    )
    show_block = """pcp_log_selection_is_allowed() {
\t[ "$SELECTION" = "All" ] && return 0
\tfor LOG in $LOGS; do
\t\t[ "$LOG" = "$SELECTION" ] && return 0
\tdone
\treturn 1
}

pcp_log_show_one() {
\tlocal LOG_TO_SHOW="$1"
\tif [ "$LOG_TO_SHOW" = "$SENDSPIN_LOG_NAME" ]; then
\t\tpcp_textarea_inform "$LOG_TO_SHOW" '/usr/local/bin/pcp-sendspin-log-view' 250
\telse
\t\tpcp_textarea_inform "$LOG_TO_SHOW" '__PCP_GENERIC_LOG_COMMAND__' 250
\tfi
}

function pcp_log_show() {
\tpcp_table_top "Show log file(s)"

\tif [ "$SELECTION" = "All" ]; then
\t\tfor LOG in $LOGS; do
\t\t\tpcp_log_show_one "$LOG"
\t\tdone
\telse
\t\tpcp_log_show_one "$SELECTION"
\tfi

\tpcp_table_end

\tif [ "$SELECTION" != "All" ] && [ "$SELECTION" != "$SENDSPIN_LOG_NAME" ]; then
\t\tLOG=${LOGDIR}/${SELECTION}
\t\t[ $MODE -ge $MODE_PLAYER ] && pcp_pastebin_button $SELECTION
\tfi
}
if [ "$ACTION" = "Show" ]; then
\tpcp_log_selection_is_allowed && pcp_log_show
fi
"""
    show_block = show_block.replace(
        "__PCP_GENERIC_LOG_COMMAND__", generic_log_command
    ).replace("\n", newline)
    start = function_starts[0]
    end = call_ends[0]
    lines[start : end + 1] = [show_block]
    return "".join(lines)


_STARTUP_ANCHOR = """#----------------------------------------------------------------------------------------
# LMS auto start
#----------------------------------------------------------------------------------------
"""

_STARTUP_BLOCK = """#----------------------------------------------------------------------------------------
# Prepare and start Sendspin after pCP has configured networking and audio.
# pcp-sendspin-start
#----------------------------------------------------------------------------------------
if [ -x /usr/local/etc/init.d/sendspin ]; then
\tif ! /usr/local/etc/init.d/sendspin prepare; then
\t\techo "${RED}Could not expose the Sendspin ALSA equalizer device.${NORMAL}"
\tfi
fi
if [ -x /usr/local/etc/init.d/sendspin ] && [ -f /etc/sysconfig/tcedir/sendspin/enabled ]; then
\techo -n "${BLUE}Starting Sendspin...${NORMAL}"
\tif /usr/local/etc/init.d/sendspin boot; then
\t\techo " ${GREEN}Done.${NORMAL}"
\t\tif [ -x /usr/local/bin/pcp-sendspin-watchdog ]; then
\t\t\tstart-stop-daemon --start --quiet -b -m -p /var/run/sendspin-watchdog.pid -- /usr/local/bin/pcp-sendspin-watchdog
\t\telse
\t\t\techo "${RED}Sendspin watchdog is missing; a crashed player will stay down until manual start or reboot.${NORMAL}"
\t\tfi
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
