# piCorePlayer Sendspin

A checksum-pinned, no-root image builder for a 64-bit piCorePlayer variant that adds:

- a pinned Sendspin C++ CLI player as `pcp-sendspin.tcz`;
- persistent player settings on pCP's `tce` partition;
- start/stop/restart/status handling and a late boot hook;
- a native **Sendspin** settings page in the piCorePlayer web UI;
- signed browser updates with reboot activation, rollback and independent recovery;
- an automatically refreshed numeric-code pairing guide;
- a bounded, redacted Sendspin player log in **Diagnostics → Logs**;
- fail-closed patches for pCP's hardcoded navigation, diagnostics, and startup files;
- structural image verification, a build manifest, and `SHA256SUMS`.

The current source profile is **piCorePlayer 11.1.0 64-bit + Sendspin C++ CLI `v1.0.1-pcp.1`**. It builds upstream CLI v1.0.1 with SDK v0.10.0 and appliance patches for safe volume, format caps, offline pairing management and parser-only validation. Sendspin is disabled by default and requires pairing. See [C++ setup and pins](docs/CPP-PLAYER.md).

## Status

**Online updates (`web-updates.3`):** `.3` adds **Check for updates** to
the replaceable Sendspin page. It does not change the pinned player or the
fixed updater. On `.1` or `.2`, download the [signed `.3` bundle](https://github.com/echo-agent-ai/picoreplayer-sendspin/releases/tag/cpp-cli-v1.0.1-pcp.1-web-updates.3),
upload the `.pcpsu` once in **Updates and recovery**, install, then choose when
to reboot. For subsequent releases use **Check for updates → Download and
verify → Install update**. Installation selects the next boot; it does not
reboot or stop playback. Cancel before reboot or use the fixed recovery page
to roll back. Earlier cards without the fixed updater require an updater-aware
image. See [Web updates](docs/WEB-UPDATES.md) for signing and recovery.
Local tests use disposable signing keys; their bundles are not for installed devices.
GitHub checks daily for newer stable CLI releases. Passing candidates are
signed and published automatically. See [GitHub releases](docs/GITHUB-RELEASES.md)
for the checks, signing restrictions and manual trials.

**2026-12-13:** `cpp-web-updates.2` upgrades the player. For an existing
`cpp-web-updates.1` installation use the signed `.pcpsu` in **Sendspin → Updates
and recovery**. For a fresh card use the `.img.xz`. See [the build record](docs/BUILD-RECORD-11.1.0-WEB-UPDATES.2.md).

**Previous profile, 2026-10-15:** `pcp-11.1.0-sendspin-cpp-cli-web-updates.1`
adds the fixed updater and guided pairing while retaining the same pinned player.
The first updater-aware image must be flashed; later compatible `.pcpsu` bundles
can be uploaded through **Updates and recovery**. See [the procedure](docs/WEB-UPDATES.md).
The [built candidate and verification record](docs/BUILD-RECORD-11.1.0-WEB-UPDATES.1.md)
include the image, matching signed bundle and checksums. Physical Pi/DAC checks
remain pending.

**Compatibility update, 2026-10-13:** the C++ image cannot connect to Music
Assistant **2.10.6**: its bundled aiosendspin 9.1.1 omits a handshake field the
C++ SDK requires. Pi logs confirm successful discovery followed by handshake
rejection. Upstream MA development builds contain the newer protocol; the full
MA/player combination still needs verification. See [compatibility findings](docs/MA-COMPATIBILITY.md).

The C++ candidate retains native web settings, equalizer readiness, service/watchdog, Squeezelite exclusion and redacted diagnostics. **Physical Raspberry Pi/DAC validation remains required.** `build/releases/current/` remains the hardware-proven `.dropdown.4` rollback set.

The retained `.2` C++ output directory is `build/releases/cpp-web-updates.2/image/`. The [original C++ build](docs/BUILD-RECORD-11.1.0-CPP.1.md) remains in `build/releases/cpp.1/image/`. The prior encrypted Go image remains in `build/releases/encrypted.1/image-clean-room/`, SHA-256 `9d7a453730413a2e87af2f65ab591fc717db12f9aecd2506bd07dd84aba32cf3`; its [historical build record](docs/BUILD-RECORD-11.1.0-ENCRYPTED.1.md) remains valid for those artifacts.

### Earlier images

The `.5` profile retains the hardware-proven `.4` player and adds fail-closed pCP equalizer readiness checks, stale managed-hint cleanup, and the proven recovery sequence in the web UI. `.4` successfully played through the IQaudio DAC Pro/XLR Board with audible equalization on a Raspberry Pi 4B. The `.5` artifact is a spare-card hardware-test candidate until its readiness transitions, exact enumerated identifier, reboot behavior, and longer playback matrix are repeated on the target.

The structurally verified `.5` candidate is published locally at `build/releases/equalizer-dropdown.5/image/`; its compressed image SHA-256 is `c2663ff53362acc1dbf702202c8e5eb09f70952f302e100356d69633176bfb8c`. `build/releases/current/` remains the known-good `.dropdown.4` rollback set.

The preceding `.dropdown.5-diagnostics.1` image retains the exact `.5` player binary and runtime `software_version`, while adding `/var/log/sendspin-player.log` to pCP's existing diagnostics log selector. That structurally verified image remains at `build/releases/equalizer-dropdown.5-diagnostics.1/image/`; its compressed SHA-256 is `9ab1b3ab4c554bee7d4b652da6bacb29fdb7803540d1aae66bc7772721a2fcaa`.

`build/` is intentionally excluded from Git. For online updates, the
public release carries the signed `.pcpsu`, provenance, rebuild source and
checksums, not the full image.

## Host requirements

A Linux host with:

- Python 3.11 or newer;
- `debugfs` and `e2fsck` from `e2fsprogs`;
- `mksquashfs` and `unsquashfs` from `squashfs-tools`;
- OpenSSL and the existing private Ed25519 key matching `config/update-public-key.pem`;
- enough free space for a 400 MiB image plus build work files.

Building the player also uses Docker on ARM64, `curl`, `dpkg-deb`, `patch` and
`readelf`. Its compiler container, CMake, native headers and fetched sources are
pinned; build-local packages are extracted under `build/`.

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

For the first C++ image, Arthur requested **focused changed-behavior tests only**;
the full-suite commands above were intentionally not run. The C++ build record
lists the selected checks, isolated encrypted workflow and image-integrity evidence.

## Build

Use the pinned profile and let the builder download/cache exact inputs:

```sh
./scripts/build.sh --signing-key /absolute/private/path/ed25519.pem
```

Or point it at already downloaded artifacts:

```sh
./scripts/build.sh \
  --image /path/to/piCorePlayer11.1.0-64Bit.img.xz \
  --sendspin /path/to/sendspin-cli-linux-arm64-v1.0.1-pcp.1.tar.gz \
  --signing-key /absolute/private/path/ed25519.pem
```

Artifacts are written to `build/out/`:

```text
piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.2-arm64.img.xz
piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.2-arm64.pcpsu
piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.2-arm64.manifest.json
piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.2-arm64.rebuild-source.tar.gz
SHA256SUMS
```

The default profile is `pcp-11.1.0-sendspin-cpp-cli-web-updates.2`. Historical Go
and earlier C++ profiles remain audit records and reject the current overlays.
Rebuild them only from their matching historical source bundles.

The schema-v2 manifest records exact image-tool versions and binary hashes. The builder freezes and rechecks its project source and toolchain before publication, publishes a deterministic rebuild-source bundle, and aborts if an input hash, partition layout, extension path, navigation anchor, diagnostics anchor, startup anchor, archive member, binary architecture, filesystem check, final injected-file hash, source byte, or tool binary changes unexpectedly.

## Use on piCorePlayer

After flashing and booting the generated image:

1. configure the sound card in the existing pCP web interface;
2. disable Squeezelite in **Squeezelite Settings**;
3. open **Sendspin**;
4. enter the player name, optional Music Assistant server, and choose a playback device from the dropdown;
5. enable Sendspin and save;
6. click **Show pairing code**, start pairing in a compatible Music Assistant,
   enter the displayed code there and wait for **Paired with the current server**;
7. open **Diagnostics → Logs → Sendspin player** if startup fails. The canonical file remains `/var/log/sendspin-player.log`.

The **Start** button does not change persistent enablement. On a fresh image, check **Enable Sendspin after boot** and press **Save** first; saving creates the enable marker and attempts to start the service. Disable Squeezelite before doing this.

An empty server uses mDNS via Avahi/D-Bus. **System default** opens ALSA's `default`
PCM. Device labels remain separate from the exact saved identifiers. Select the
equalizer PCM exposed by pCP to use its EQ graph; a physical DAC selection bypasses
it. Fresh or invalid volume state starts at 0%. Buffer is the native ALSA output
buffer (10–2000 ms); hardware latency compensation (0–5000 ms) delivers audio
earlier. Go delay values and private state are not migrated.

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
