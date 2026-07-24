import struct
import unittest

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
        self.assertIn("/usr/local/etc/init.d/sendspin boot", patched)
        self.assertIn("/etc/sysconfig/tcedir/sendspin/enabled", patched)
        self.assertIn("if /usr/local/etc/init.d/sendspin boot; then", patched)
        self.assertIn("Failed.${NORMAL}", patched)
        self.assertLess(patched.index("pcp-sendspin-start"), patched.index("# LMS auto start"))
        self.assertEqual(patched.count("pcp-sendspin-start"), 1)

    def test_rejects_reapplying_startup_patch(self):
        with self.assertRaisesRegex(PatchError, "already patched"):
            patch_startup(patch_startup(self.SOURCE))

    def test_rejects_missing_late_start_anchor(self):
        with self.assertRaisesRegex(PatchError, "startup anchor"):
            patch_startup("#!/bin/sh\necho boot\n")


if __name__ == "__main__":
    unittest.main()
