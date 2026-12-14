# Upgrading to a new piCorePlayer or Sendspin release

This is a re-inspection procedure, not a version-number edit.

## 1. Record the new compatibility tuple

For each upstream artifact, record:

- release URL;
- publication date;
- architecture;
- SHA-256 from an independent official source when available;
- upstream Git tag and commit for Sendspin;
- file size.

Include the deployed server in the tuple: exact Music Assistant version,
release channel and its provider's aiosendspin pin. Check the provider manifest
at the immutable release revision. Run the bounded encrypted journey against
that version; a newer reference server passing after the deployed version fails
is evidence of a different supported tuple, not a fix for the deployed server.
Record discovery, handshake, pairing and playback outcomes separately.

Add a new explicit release profile. Do not overwrite the old profile until the new image passes structural and hardware validation.

## 2. Inspect the new piCorePlayer image without root

1. Decompress a copy of the official image.
2. Parse its MBR and extract the persistent ext partition.
3. Read `tce/onboot.lst` and `tce/mydata.tgz` with `debugfs`.
4. Confirm the stock web extension name.
5. Unsquash the stock pCP, Squeezelite, base, and web extensions.
6. Reconstruct the package dependency graph.
7. Locate the exact startup path from `bootlocal.sh` to `pcp_startup.sh`.
8. Confirm where network, ALSA, user commands, httpd, and the final startup message occur.
9. Re-read `pcp_navigation()` and all config/query helpers used by the web UI.
10. Record filesystem free space before injection.

If a path or anchor changed, update the release profile and tests before changing production patching logic.

## 3. Re-check Sendspin appliance fit

For the new ARM64 binary, run:

```sh
file sendspin-player
readelf -d sendspin-player
readelf -l sendspin-player
readelf --version-info sendspin-player
strings sendspin-player | grep -E 'libasound|libopus|dlopen'
```

Compare the ELF interpreter, `NEEDED` libraries, maximum `GLIBC_*` symbol, and runtime-loaded ALSA soname against the new pCP image. Run `--help` under QEMU with libraries extracted from that exact image when practical. QEMU does not replace real audio testing.

Read the new example configuration and release notes. Add UI fields only for stable, documented options. Preserve unknown player-managed fields where possible, and always preserve `client_id`.

## 4. Forward-port the web overlay

The navigation patch is intentionally fail-closed. For a new pCP release:

1. Copy the new exact `pcp-functions` into a test fixture.
2. run the old patch test and confirm it fails if the block changed;
3. inspect the new `pcp_navigation()` manually;
4. update the expected original and replacement blocks narrowly;
5. verify only the navigation function changed;
6. render `sendspin.cgi` with a stub pCP environment and inspect escaped output.

Never carry a previous full `pcp-functions` file into a newer release.

## 5. Forward-port the startup hook

1. Inspect the new `pcp_startup.sh`.
2. Choose a late anchor after audio/network initialization.
3. Ensure the hook still runs when no user commands are configured.
4. Ensure it runs before the final startup message.
5. Keep marker comments unique and idempotent.
6. Test that a missing or duplicate anchor aborts the build.

## 6. Build and structurally inspect

Run the full test suite, then build from fresh downloads. Verify:

- input hashes;
- output partition table equals input;
- ext filesystem passes `e2fsck -fn`;
- both custom extensions and metadata are present;
- `onboot.lst` order is correct and entries are unique;
- runtime and web SquashFS payloads have expected paths and executable modes;
- `mydata.tgz` contains exactly one startup hook;
- default config exists and Sendspin is disabled;
- output manifest captures every source and output hash.

## 7. Real-device gate

Flash a spare SD card and complete every applicable item in `HARDWARE-VALIDATION.md`. Keep the previous known-good image and configuration backup available for rollback.

A new image is not release-ready until at least one supported Pi and one real audio device pass reboot, playback, reconnect, and synchronization tests.
