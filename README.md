# piCorePlayer Sendspin

A checksum-pinned, no-root image builder for a 64-bit piCorePlayer variant that adds:

- the official Sendspin Go player as `pcp-sendspin.tcz`;
- persistent player settings on pCP's `tce` partition;
- start/stop/restart/status handling and a late boot hook;
- a native **Sendspin** settings page in the piCorePlayer web UI;
- fail-closed patches for pCP's hardcoded navigation and startup script;
- structural image verification, a build manifest, and `SHA256SUMS`.

The current compatibility profile is **piCorePlayer 11.1.0 64-bit + Sendspin v0.1.1 ARM64**. Sendspin is disabled by default so it cannot compete with Squeezelite for the ALSA device on first boot.

## Status

The host-side implementation and automated tests are functional, and the builder has produced and structurally re-inspected a real image. The original image booted on a Raspberry Pi 4B and joined Wi-Fi, and its Sendspin CGI worked by direct URL. That test exposed a Tiny Core parallel-extension race hiding the navigation tab; the corrected image is structurally verified but still needs a real-device retest. DAC, Music Assistant, playback, synchronization, and reboot validation remain required.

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

The suite exercises MBR parsing, fail-closed upstream patches, metadata-preserving `mydata.tgz` rewriting, YAML and real-player validation, shell-injection resistance, POST/CSRF enforcement, HTML escaping, least-privilege service startup, process-identity-safe lifecycle handling, log rotation, and atomic artifact publication.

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
piCorePlayer11.1.0-sendspin-v0.1.1-arm64.img.xz
piCorePlayer11.1.0-sendspin-v0.1.1-arm64.manifest.json
SHA256SUMS
```

The builder aborts if an input hash, partition layout, extension path, navigation anchor, startup anchor, archive member, binary architecture, filesystem check, or final injected-file hash differs from the release profile's expectations.

## Use on piCorePlayer

After flashing and booting the generated image:

1. configure the sound card in the existing pCP web interface;
2. disable Squeezelite in **Squeezelite Settings**;
3. open **Sendspin**;
4. enter the player name and optional Music Assistant server/audio device;
5. enable Sendspin and save;
6. inspect status and `/var/log/sendspin-player.log` if startup fails.

The **Start** button does not change persistent enablement. On a fresh image, check **Enable Sendspin after boot** and press **Save** first; saving creates the enable marker and attempts to start the service. Disable Squeezelite before doing this.

An empty server uses mDNS. An empty audio-device field lets miniaudio select the default ALSA sink configured by pCP. Use SSH and `sendspin-player --list-audio-devices` to get exact device names.

## Design

This is deliberately an official-image overlay, not a claim to reproduce piCorePlayer's unavailable full release build system. The official image remains the source of truth. Two new Tiny Core extensions and one persistent startup/config overlay are injected into a copied image.

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — load graph, lifecycle, persistence, web security, and image pipeline.
- [`docs/INSTALL.md`](docs/INSTALL.md) — safe first flash, rollback, hardware setup, and the requirements for a future in-place installer.
- [`docs/REBUILD.md`](docs/REBUILD.md) — exact clean-room rebuild and verification procedure.
- [`docs/UPGRADING.md`](docs/UPGRADING.md) — re-inspection checklist for a future pCP or Sendspin release.
- [`docs/BUILD-RECORD-11.1.0.md`](docs/BUILD-RECORD-11.1.0.md) — hashes, toolchain, structural checks, and byte-for-byte reproducibility evidence for the current artifact.
- [`docs/HARDWARE-VALIDATION.md`](docs/HARDWARE-VALIDATION.md) — real-device validation gate and evidence template.

## Safety and rollback

Verify `SHA256SUMS` before flashing. Keep an unmodified official piCorePlayer image and a separate SD card available for rollback. A stock pCP in-situ upgrade can replace the patched web/startup files; do not run one until a new compatibility profile has been built and validated.
