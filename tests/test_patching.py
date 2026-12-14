import struct
import unittest

from pcp_sendspin import patching
from pcp_sendspin.patching import (
    PatchError,
    parse_mbr_partitions,
    patch_navigation,
    patch_startup,
)


class MbrParsingTests(unittest.TestCase):
    def test_parses_partition_offsets_and_lengths(self):
        image = bytearray(512)
        image[510:512] = b"\x55\xaa"
        struct.pack_into("<B3sB3sII", image, 446, 0x80, b"\0" * 3, 0x0C, b"\0" * 3, 8192, 262144)
        struct.pack_into("<B3sB3sII", image, 462, 0x00, b"\0" * 3, 0x83, b"\0" * 3, 270336, 172032)

        partitions = parse_mbr_partitions(bytes(image))

        self.assertEqual(partitions[0].start_sector, 8192)
        self.assertEqual(partitions[0].sector_count, 262144)
        self.assertEqual(partitions[0].type_code, 0x0C)
        self.assertEqual(partitions[1].byte_offset, 270336 * 512)
        self.assertEqual(partitions[1].byte_length, 172032 * 512)
        self.assertEqual(partitions[1].type_code, 0x83)

    def test_rejects_missing_mbr_signature(self):
        with self.assertRaisesRegex(ValueError, "MBR signature"):
            parse_mbr_partitions(bytes(512))


class NavigationPatchTests(unittest.TestCase):
    SOURCE = """function pcp_navigation() {
\tlocal NAV=\"nav6\"

\tlocal TAB_STYLE_MAIN=\"$NAV\"
\tlocal TAB_STYLE_SQUEEZELITE=\"$NAV\"
\tlocal TAB_STYLE_WIFI=\"$NAV\"

\tcase \"$0\" in
\t\tmain.cgi)        local TAB_STYLE_MAIN=\"${NAV}a\" ;;
\t\tsqueezelite.cgi) local TAB_STYLE_SQUEEZELITE=\"${NAV}a\" ;;
\t\twifi.cgi)        local TAB_STYLE_WIFI=\"${NAV}a\" ;;
\tesac

\techo '        <a class=\"'$TAB_STYLE_MAIN'\" href=\"main.cgi\">Main Page</a>'
\techo '        <a class=\"'$TAB_STYLE_SQUEEZELITE'\" href=\"squeezelite.cgi\">Squeezelite Settings</a>'
\techo '        <a class=\"'$TAB_STYLE_WIFI'\" href=\"wifi.cgi\">Wifi Settings</a>'
}
"""

    def test_adds_sendspin_navigation_once(self):
        patched = patch_navigation(self.SOURCE)

        self.assertIn('local TAB_STYLE_SENDSPIN="$NAV"', patched)
        self.assertIn('sendspin.cgi)    local TAB_STYLE_SENDSPIN="${NAV}a" ;;', patched)
        self.assertIn('href="sendspin.cgi"', patched)
        self.assertEqual(patched.count("TAB_STYLE_SENDSPIN"), 3)

    def test_rejects_reapplying_navigation_patch(self):
        with self.assertRaisesRegex(PatchError, "already patched"):
            patch_navigation(patch_navigation(self.SOURCE))

    def test_rejects_unrecognized_navigation(self):
        with self.assertRaisesRegex(PatchError, "navigation anchor"):
            patch_navigation("function pcp_navigation() { :; }\n")


class DiagnosticsLogPatchTests(unittest.TestCase):
    SOURCE = """#!/bin/sh
PCPLOGS=$(ls \"$LOGDIR\" | grep pcp_ | grep log)
[ x\"$PCPLOGS\" != x\"\" ] && LOGS=$PCPLOGS

CWD=$(pwd)
LMSLOGS=$(cd \"${LOGDIR}\"; ls slimserver/*.log)
cd $CWD
[ x\"$LMSLOGS\" != x\"\" ] && LOGS=${LOGS}\" \"$LMSLOGS
[ x\"$LOGS\" = x\"\" ] && FIRST=\"No log files found.\" || FIRST=\"All\"

for LOG in $LOGS; do
    [ \"$LOG\" = \"$SELECTION\" ] && SEL=\" selected\" || SEL=\"\"
    LOGNAME=$(echo ${LOG:4} | sed -e 's/.log//' -e 's/[._]/ /g')
    echo \"$LOGNAME\"
done

function pcp_log_show() {
    pcp_table_top \"Show log file(s)\"

    if [ \"$SELECTION\" = \"All\" ]; then
        for LOG in $LOGS; do
            pcp_textarea_inform \"$LOG\" 'cat ${LOGDIR}/$LOG | sed \"s/\\u001b//g\" | sed \"s/\\x0d//g\" | sed -r \"s/\\[([0-9]{1,2}(;[0-9]{1,2}?)?)?[m|K]//g\"' 250
        done
    else
        pcp_textarea_inform \"$SELECTION\" 'cat ${LOGDIR}/$SELECTION | sed \"s/\\u001b//g\" | sed \"s/\\x0d//g\" | sed -r \"s/\\[([0-9]{1,2}(;[0-9]{1,2}?)?)?[m|K]//g\"' 250
    fi

    pcp_table_end

    if [ ! \"$SELECTION\" = \"All\" ]; then
        LOG=${LOGDIR}/${SELECTION}
        [ $MODE -ge $MODE_PLAYER ] && pcp_pastebin_button $SELECTION
    fi
}
[ \"$ACTION\" = \"Show\" ] && pcp_log_show
"""

    def test_adds_fixed_sendspin_log_with_safe_viewer_and_selection_allowlist(self):
        patched = patching.patch_diagnostics_logs(self.SOURCE)

        self.assertIn('SENDSPIN_LOG_NAME="sendspin-player.log"', patched)
        self.assertIn('[ -r "${LOGDIR}/${SENDSPIN_LOG_NAME}" ]', patched)
        self.assertIn('LOGNAME="Sendspin player"', patched)
        self.assertIn("/usr/local/bin/pcp-sendspin-log-view", patched)
        self.assertIn("pcp_log_selection_is_allowed", patched)
        self.assertIn(
            '[ "$SELECTION" != "$SENDSPIN_LOG_NAME" ]',
            patched,
        )
        self.assertNotIn("cat ${LOGDIR}/$SELECTION", patched)
        self.assertNotIn("\x1b", patched)
        self.assertIn(r'sed "s/\u001b//g"', patched)
        self.assertEqual(patched.count("# pcp-sendspin-diagnostics-start"), 1)

    def test_rejects_reapplying_diagnostics_patch(self):
        once = patching.patch_diagnostics_logs(self.SOURCE)
        with self.assertRaisesRegex(PatchError, "already patched"):
            patching.patch_diagnostics_logs(once)

    def test_rejects_unrecognized_diagnostics_layout(self):
        with self.assertRaisesRegex(PatchError, "diagnostics.*anchor"):
            patching.patch_diagnostics_logs("#!/bin/sh\necho unknown\n")


class StartupPatchTests(unittest.TestCase):
    SOURCE = """# Run user commands
if [ x\"\" != x\"$USER_COMMAND_1\" ]; then
\tpcp_user_commands
fi

#----------------------------------------------------------------------------------------
# LMS auto start
#----------------------------------------------------------------------------------------
if [ \"$A_S_LMS\" = \"Enabled\" ]; then
\tpcp_lms_auto_start_lms
fi
"""

    def test_adds_late_sendspin_boot_hook(self):
        patched = patch_startup(self.SOURCE)

        self.assertIn("# pcp-sendspin-start", patched)
        self.assertIn("/usr/local/etc/init.d/sendspin prepare", patched)
        self.assertIn("/usr/local/etc/init.d/sendspin boot", patched)
        self.assertIn("/etc/sysconfig/tcedir/sendspin/enabled", patched)
        self.assertIn("if /usr/local/etc/init.d/sendspin boot; then", patched)
        self.assertIn("Failed.${NORMAL}", patched)
        self.assertLess(
            patched.index("/usr/local/etc/init.d/sendspin prepare"),
            patched.index("/etc/sysconfig/tcedir/sendspin/enabled"),
        )
        self.assertLess(patched.index("pcp-sendspin-start"), patched.index("# LMS auto start"))
        self.assertEqual(patched.count("pcp-sendspin-start"), 1)

    def test_adds_watchdog_launch_after_successful_boot(self):
        patched = patch_startup(self.SOURCE)

        self.assertIn("/usr/local/bin/pcp-sendspin-watchdog", patched)
        self.assertIn("sendspin-watchdog.pid", patched)
        self.assertEqual(patched.count("pcp-sendspin-watchdog"), 2)
        self.assertLess(
            patched.index("if /usr/local/etc/init.d/sendspin boot; then"),
            patched.index("sendspin-watchdog.pid"),
        )
        done_index = patched.index("Done.${NORMAL}")
        fail_index = patched.index("Failed.${NORMAL}")
        watchdog_index = patched.index("pcp-sendspin-watchdog")
        self.assertLess(done_index, watchdog_index)
        self.assertLess(watchdog_index, fail_index)

    def test_watchdog_launch_is_guarded_by_executability_check(self):
        patched = patch_startup(self.SOURCE)

        self.assertIn("[ -x /usr/local/bin/pcp-sendspin-watchdog ]", patched)
        self.assertIn(
            "Sendspin watchdog is missing", patched
        )

    def test_rejects_reapplying_startup_patch(self):
        with self.assertRaisesRegex(PatchError, "already patched"):
            patch_startup(patch_startup(self.SOURCE))

    def test_rejects_missing_late_start_anchor(self):
        with self.assertRaisesRegex(PatchError, "startup anchor"):
            patch_startup("#!/bin/sh\necho boot\n")


if __name__ == "__main__":
    unittest.main()
