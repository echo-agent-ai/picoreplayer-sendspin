# piCorePlayer Sendspin

A checksum-pinned, no-root image builder for a 64-bit piCorePlayer variant that adds:

- the official Sendspin Go player as `pcp-sendspin.tcz`;
- persistent player settings on pCP's `tce` partition;
- start/stop/restart/status handling and a late boot hook;
- a native **Sendspin** settings page in the piCorePlayer web UI;
- a bounded, redacted Sendspin player log in **Diagnostics → Logs**;
- fail-closed patches for pCP's hardcoded navigation, diagnostics, and startup files;
- structural image verification, a build manifest, and `SHA256SUMS`.

The current compatibility profile is **piCorePlayer 11.1.0 64-bit + Sendspin v0.1.1 ARM64**. Sendspin is disabled by default so it cannot compete with Squeezelite for the ALSA device on first boot.

## Status

The `.5` profile retains the hardware-proven `.4` player and adds fail-closed pCP equalizer readiness checks, stale managed-hint cleanup, and the proven recovery sequence in the web UI. `.4` successfully played through the IQaudio DAC Pro/XLR Board with audible equalization on a Raspberry Pi 4B. The `.5` artifact is a spare-card hardware-test candidate until its readiness transitions, exact enumerated identifier, reboot behavior, and longer playback matrix are repeated on the target.

The structurally verified `.5` candidate is published locally at `build/releases/equalizer-dropdown.5/image/`; its compressed image SHA-256 is `c2663ff53362acc1dbf702202c8e5eb09f70952f302e100356d69633176bfb8c`. `build/releases/current/` remains the known-good `.dropdown.4` rollback set.

The current source profile and direct spare-card test candidate is `.dropdown.5-diagnostics.1`. It retains the exact `.5` player binary and runtime `software_version`, while adding `/var/log/sendspin-player.log` to pCP's existing diagnostics log selector. The structurally verified image is published locally at `build/releases/equalizer-dropdown.5-diagnostics.1/image/`; its compressed SHA-256 is `9ab1b3ab4c554bee7d4b652da6bacb29fdb7803540d1aae66bc7772721a2fcaa`. Test this successor instead of plain `.5`; `build/releases/current/` remains the hardware-proven `.dropdown.4` rollback set.

`build/` is intentionally excluded from Git. A source push therefore does not distribute these image files; publish the verified `.img.xz`, manifest, rebuild-source bundle, and `SHA256SUMS` separately as release assets when external downloads are desired.

## Host requirements

A Linux host with:

- Python 3.11 or newer;
- `debugfs` and `e2fsck` from `e2fsprogs`;
- `mksquashfs` and `unsquashfs` from `squashfs-tools`;
- enough free space for a 400 MiB image plus build work files.

On Debian/Ubuntu:

```sh
sudo apt-get install python3 e2fsprogs squashfs-tools
```

The build does not mount filesystems, create loop devices, or require root.

## Test

```sh
./scripts/test.sh
# or
make test
```

The suite exercises MBR parsing, fail-closed upstream patches, metadata-preserving `mydata.tgz` rewriting, YAML and real-player validation, shell-injection resistance, POST/CSRF enforcement, diagnostics selection allowlisting, bounded credential-redacted log rendering, HTML escaping, least-privilege service startup, process-identity-safe lifecycle handling, log rotation, and atomic artifact publication.

## Build

Use the pinned profile and let the builder download/cache exact inputs:

```sh
./scripts/build.sh
```

Or point it at already downloaded artifacts:

```sh
./scripts/build.sh \
  --image /path/to/piCorePlayer11.1.0-64Bit.img.xz \
  --sendspin /path/to/sendspin-player-linux-arm64.tar.gz
```

Artifacts are written to `build/out/`:

```text
piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.img.xz
piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.manifest.json
piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.rebuild-source.tar.gz
SHA256SUMS
```

The default profile targets the locally published `.dropdown.5-diagnostics.1` hardware-test candidate. It reuses the checksum-pinned `.5` player archive and gives only the appliance artifact a new revision. Historical profiles—including the immutable plain `.5` predecessor, `.fix.2`, the withdrawn `.3` candidate, and the hardware-proven `.4` image—remain in the release table as audit records, but the current checkout refuses to rebuild them with newer overlays. Rebuild them only from their matching historical source state.

The schema-v2 manifest records exact image-tool versions and binary hashes. The builder freezes and rechecks its project source and toolchain before publication, publishes a deterministic rebuild-source bundle, and aborts if an input hash, partition layout, extension path, navigation anchor, diagnostics anchor, startup anchor, archive member, binary architecture, filesystem check, final injected-file hash, source byte, or tool binary changes unexpectedly.

## Use on piCorePlayer

After flashing and booting the generated image:

1. configure the sound card in the existing pCP web interface;
2. disable Squeezelite in **Squeezelite Settings**;
3. open **Sendspin**;
4. enter the player name, optional Music Assistant server, and choose a playback device from the dropdown;
5. enable Sendspin and save;
6. on a `.diagnostics.1` image, open **Diagnostics → Logs**, choose **Sendspin player**, and inspect the bounded, redacted view if startup fails. The canonical file remains `/var/log/sendspin-player.log`.

The **Start** button does not change persistent enablement. On a fresh image, check **Enable Sendspin after boot** and press **Save** first; saving creates the enable marker and attempts to start the service. Disable Squeezelite before doing this.

An empty server uses mDNS. Choose **System default** to let miniaudio select pCP's default ALSA sink. The playback-device dropdown shows a friendly label while saving the exact identifier that Sendspin opens. Record the equalizer identifier reported by the target; container testing did not prove that it is `equal`.

## Design

This is deliberately an official-image overlay, not a claim to reproduce piCorePlayer's unavailable full release build system. The official image remains the source of truth. Two new Tiny Core extensions and one persistent startup/config overlay are injected into a copied image.

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — load graph, lifecycle, persistence, web security, and image pipeline.
- [`docs/INSTALL.md`](docs/INSTALL.md) — safe first flash, rollback, hardware setup, and the requirements for a future in-place installer.
- [`docs/REBUILD.md`](docs/REBUILD.md) — exact clean-room rebuild and verification procedure.
- [`docs/UPGRADING.md`](docs/UPGRADING.md) — re-inspection checklist for a future pCP or Sendspin release.
- [`docs/BUILD-RECORD-11.1.0.md`](docs/BUILD-RECORD-11.1.0.md) — hashes, toolchain, structural checks, and byte-for-byte reproducibility evidence for the official `v0.1.1` artifact.
- [`docs/BUILD-RECORD-11.1.0-ARTWORK-FIX.1.md`](docs/BUILD-RECORD-11.1.0-ARTWORK-FIX.1.md) — source provenance, wire-level role verification, and hashes for the local artwork hotfix.
- [`docs/BUILD-RECORD-11.1.0-EQUALIZER-DROPDOWN.5.md`](docs/BUILD-RECORD-11.1.0-EQUALIZER-DROPDOWN.5.md) — readiness-gated hardware-test candidate with clean-room player inputs, reproducible-image evidence, and remaining Raspberry Pi checks. The `.4` record preserves the prior hardware-proven artifact; the superseded `.3` record remains a withdrawn-build audit trail.
- [`docs/BUILD-RECORD-11.1.0-DIAGNOSTICS.1.md`](docs/BUILD-RECORD-11.1.0-DIAGNOSTICS.1.md) — reproducible flash-image evidence, final hashes, diagnostics security checks, and the remaining Raspberry Pi hardware gate.
- [`docs/HARDWARE-VALIDATION.md`](docs/HARDWARE-VALIDATION.md) — real-device validation gate and evidence template.

## Safety and rollback

Verify `SHA256SUMS` before flashing. Keep an unmodified official piCorePlayer image and a separate SD card available for rollback. A stock pCP in-situ upgrade can replace the patched web/startup files; do not run one until a new compatibility profile has been built and validated.
