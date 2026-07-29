# Build record: pCP diagnostics.1

Date: 2026-07-29

Status: **STRUCTURALLY VERIFIED — HARDWARE TEST REQUIRED**

## Identity

- Source profile: `pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1`
- Image artifact version: `v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1`
- Embedded player/runtime version: `v0.1.1-pcp-equalizer-dropdown.5`
- piCorePlayer base: 11.1.0 64-bit (`aarch64`)
- Official image SHA-256: `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`
- Reused `.dropdown.5` player archive SHA-256: `5d7f2ed4c499287dc6354229413af441f74638568b1a125d3ca8cd224e4abc9d`
- Reused `.dropdown.5` ARM64 player SHA-256: `f1594d8138d8bc3b8f91fdec6838f64833a0f56b9903a925495a976342cb0649`

The player source, patches, archive, binary, and Music Assistant `software_version` are unchanged from `.dropdown.5`. A separate `artifact_version` prevents changed web-extension bytes from being published under the existing `.5` image name.

## Scope

This image revision adds the active `/var/log/sendspin-player.log` to pCP's existing **Diagnostics → Logs** page as **Sendspin player**.

The builder:

1. extracts `diag_logs.cgi` from the exact stock `pcp-11.1.0-www.tcz`;
2. requires each expected log-list, display-name, and show-function anchor exactly once;
3. fails if the stock layout is unrecognized or already patched;
4. stages the derived CGI under `/usr/local/share/pcp-sendspin/diag_logs.cgi` rather than shipping a duplicate live path;
5. installs it together with the staged navigation after Tiny Core's parallel extension linking;
6. preflights both staged files before replacing either live path.

## Rendering and privacy properties

`/usr/local/bin/pcp-sendspin-log-view`:

- has a fixed `/var/log/sendspin-player.log` path and rejects every path argument;
- returns explicit harmless states when the log is missing, empty, or cannot be opened;
- reads at most the last 65,536 raw bytes;
- redacts common URL basic-auth, token, API-key, secret, password, JSON/YAML credential, and Basic/Bearer authorization values case-insensitively;
- HTML-escapes `&`, `<`, and `>` before pCP places text in a `<textarea>`.

The patched CGI allowlists the requested selection against its generated log list. A forged selection such as `../../etc/passwd` is not rendered. The Sendspin log uses the fixed helper and is deliberately excluded from pCP's Pastebin upload button so raw, unredacted player logs cannot be uploaded through that page.

## Verification completed

- RED/GREEN patch coverage verifies the fixed log name, helper dispatch, selection allowlist, raw-control-byte rejection, Pastebin suppression, reapplication rejection, and unknown-layout rejection.
- Renderer behavior coverage verifies HTML breakout resistance, credential redaction, 65,536-byte truncation, missing-log handling, and path-argument rejection.
- Renderer tests passed under both host `/bin/sh` and the exact extracted pCP BusyBox `ash`.
- An exact-stock pCP 11.1.0 CGI harness under the target BusyBox verified:
  - valid Sendspin selection and friendly label;
  - escaped and redacted output;
  - no Sendspin Pastebin path;
  - rejection of `../../etc/passwd`.
- The complete repository suite passed twice: 121 tests, 0 failures on the host and 121 tests, 0 failures with `PCP_TEST_BUSYBOX` bound to the exact extracted pCP BusyBox.
- Two production rebuild-source bundles were byte-identical and passed strict extraction with live-tool binding:
  - size: `62,709` bytes
  - SHA-256: `88ab13fd8950295d9f345eee2d7615401e42354cb6d4f03ee3850da537b6d189`
  - members: `30`
  - the packaged closure contains the diagnostics viewer, post-link installer, patcher, and image builder.
- Independent web-extension builds A and B were byte-identical:
  - component: `pcp-sendspin-www.tcz`
  - size: `24,576` bytes
  - SHA-256: `b878971df7e8ab30cbb880ec9fa0c541a64c9c20ef3eaf5e2b2a81cc0664ead3`
- SquashFS metadata directly reports the viewer, installer, staged navigation, staged diagnostics CGI, and Sendspin CGI as root/root, mode `0755`, timestamp epoch.
- The packaged viewer, installer, and staged diagnostics CGI pass exact target BusyBox `ash -n` syntax checks.

## Flashable image publication

The hardware-test candidate is stored non-destructively in the local release set under:

```text
build/releases/equalizer-dropdown.5-diagnostics.1/
```

The directory contains native image A as `image/`, independent native image B as `image-repeat/`, and the digest-pinned ARM64 image-toolchain rebuild as `image-clean-room/`.

Canonical files under `image/`:

- compressed image:
  - size: `104,853,324` bytes
  - SHA-256: `9ab1b3ab4c554bee7d4b652da6bacb29fdb7803540d1aae66bc7772721a2fcaa`
- uncompressed image:
  - size: `226,492,416` bytes
  - SHA-256: `fc919ce1702423f9ed1e1e55f9e636a72b379246ac59605c0540a30dfb341ef2`
- manifest:
  - size: `6,929` bytes
  - SHA-256: `a2297c2e105f7b02b059eb5045b0585925da1f8938122a9dd013da244b839576`
- rebuild-source bundle:
  - size: `62,709` bytes
  - SHA-256: `88ab13fd8950295d9f345eee2d7615401e42354cb6d4f03ee3850da537b6d189`
- `SHA256SUMS`:
  - size: `481` bytes
  - SHA-256: `9a6bca63dfd37184f651385e97266954289a7351dce157593e850973f91fcdbe`

The embedded extensions are:

- `pcp-sendspin.tcz`: `5d754ae45ba67de6e2d849ef254743bd851863b1126b46060cc6f8d6a4eb0b3a`
- `pcp-sendspin-www.tcz`: `b878971df7e8ab30cbb880ec9fa0c541a64c9c20ef3eaf5e2b2a81cc0664ead3`

## Full-image verification

- Native image A and B have byte-identical images, manifests, rebuild-source bundles, and checksum files.
- The clean-room compressed image and rebuild-source bundle are byte-identical to the native outputs.
- The clean-room manifest differs at exactly 17 enumerated paths: image-tool binary/version provenance, generic mounted input filenames, and unavailable Git metadata. Removing only those explicitly classified fields leaves identical manifests.
- Every `SHA256SUMS` file validates its exact three-file publication set.
- Independent decompression reproduced the manifest's uncompressed image hash.
- The MBR signature is valid and contains the exact FAT boot and Linux data partitions expected for pCP 11.1.0.
- Read-only `e2fsck -fn` reports `PCP_ROOT` clean.
- Independent final-image extraction verified `onboot.lst`, both TCZ hashes and MD5 sidecars, root/root epoch SquashFS metadata, exact project-owned payload bytes, target-shell syntax, and required BusyBox applets.
- The packaged ARM64 player hash is the exact `.dropdown.5` value `f1594d8138d8bc3b8f91fdec6838f64833a0f56b9903a925495a976342cb0649`.
- The official stock pCP web extension remains byte-identical; staged navigation and diagnostics files are exact fail-closed transformations of that stock payload.
- Comparing official and final `mydata.tgz` archives shows exactly one changed member: `usr/local/etc/init.d/pcp_startup.sh`.
- The extracted final-image viewer passed oversized-tail, redaction, HTML-escaping, argument-rejection, empty-log, and missing-log behavior with the exact pCP BusyBox applets.
- Sendspin remains disabled by default and neither bundles nor depends on `alsaequal.tcz` or CAPS.

## Remaining hardware gate

Flash only the diagnostics image above to a spare microSD card and complete the `.diagnostics.1` checks in `HARDWARE-VALIDATION.md`: Raspberry Pi boot, IQaudio configuration, Sendspin playback, audible EQ, reboot/reconnect behavior, and **Diagnostics → Logs → Sendspin player**. Host and container evidence cannot prove physical audio or real-device lifecycle behavior.

Do not replace the known-good `.dropdown.4` card or promote this image into `build/releases/current/` until those checks pass. The plain `.dropdown.5` image remains available as an immutable predecessor, but this diagnostics successor is the candidate to test directly.
