# AGENTS.md

## Purpose

This repository builds a reproducible **piCorePlayer + Sendspin** image variant. It does not fork or mirror piCorePlayer's unavailable full image build tree. Instead, it starts from an official, checksum-pinned 64-bit image and injects versioned Tiny Core extensions, a late-start hook, persistent Sendspin configuration, and a piCorePlayer-style CGI settings page.

## Supported baseline

- piCorePlayer: 11.1.0 64-bit (`aarch64`)
- Upstream image SHA-256: `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`
- Sendspin Go player: v0.1.1
- Sendspin ARM64 tarball SHA-256: `46f4cc74c01ba98597d27efeb7dbe820c400e27232c5728144e24b3fa08dbbaa`

Treat these as a compatibility tuple. Never silently substitute newer artifacts.

The current buildable source profile is `pcp-11.1.0-sendspin-cpp-cli-web-updates.3`.
It retains the same official pCP base and pins CLI v1.0.1
`ee76f35f851a468e9eae01f22354a38a98d85129` / SDK v0.10.0
`a10289a838a0c3e777efdd73b8ad19506b8f2bc9`, with ported P1–P4 compatibility
patches. Encryption and handshake behavior remain upstream unchanged. The
player builder is `scripts/build-sendspin-player-cpp.sh`; all fetched inputs
and runtime packages are pinned in `pcp_sendspin/cpp_inputs.json`.
See `docs/CPP-PLAYER.md`. Settings are `sendspin/sendspin-cli.conf`;
identity/trust/playback state belongs in private `sendspin/cpp-state/`.
Never ship generated device keys. Physical Pi/DAC validation remains required.
Historical Go pins, builders and rollback artifacts remain unchanged; those
profiles, and the earlier C++ profile, require their matching archived source bundles.
The updater-aware image uses a fixed early-boot/recovery gzip extension plus signed
runtime/web generations. Build with either `--signature` (a raw 64-byte Ed25519
signature over the canonical manifest) or `--signing-key` for a local rebuild.
Both verify against `config/update-public-key.pem`; private keys never enter
source/image artifacts. See `docs/WEB-UPDATES.md` for the update format and key custody.
The signed `state_schema` identifies a persisted format, not the current SDK.
Reuse `state_format_revision` only after a real old → new → old paired-state
test with the previous fixed updater. Keep the actual SDK pin in the manifest.

## Architecture rules

1. Keep upstream release artifacts out of Git. Download them into `build/cache/` or pass local paths.
2. Never modify the source image in place. Build into a temporary work directory and emit a separately named image plus provenance manifest.
3. Do not require root or loop mounts. Parse the MBR and copy fixed partition regions in Python; use `debugfs`, `unsquashfs`, and `mksquashfs` for filesystem/extension work.
4. Mutable Sendspin state lives under `/etc/sysconfig/tcedir/sendspin/`, never inside a read-only `.tcz`.
5. Start Sendspin late from the version-patched `pcp_startup.sh`, after pCP audio/network setup and user commands.
6. Squeezelite and Sendspin are installed together but treated as mutually exclusive at runtime. The Sendspin service must refuse to start while pCP has Squeezelite enabled.
7. The fixed bootstrap may replace `pcp-functions` only by deriving it from the exact upstream web extension and applying a narrow, fail-closed patch. If the expected navigation block changes, the build must stop. Replaceable TCZs must not own shared pCP integration or recovery paths.
8. Validate every CGI value with the C++ parser-only `--check-config` before replacing configuration. Never `eval` user-provided query parameters.
9. Configuration saves, status and device enumeration must not create or modify player identity. Preserve historical Go state if present.
10. Keep ARMv7/32-bit support out of the baseline until an official or reproducibly cross-built player passes real-device testing.

## Project layout

- `pcp_sendspin/` — host-side Python builder and deterministic patching logic.
- `overlay/runtime/` — files packaged into `pcp-sendspin.tcz`.
- `overlay/www/` — files packaged into `pcp-sendspin-www.tcz`.
- `overlay/bootstrap/` — fixed boot selector, updater and shared pCP integration.
- `tests/` — host-side unit/integration tests. Tests must not need root.
- `docs/` — architecture, upgrade procedure, evidence, and hardware validation.
- `build/` — ignored caches, temporary files, and generated artifacts.

## Development commands

```sh
./scripts/test.sh
./scripts/build.sh --help
```

A full local build requires Python 3.11+, `debugfs`, `e2fsck`, `mksquashfs`, `unsquashfs`, and OpenSSL.
Building the C++ player additionally needs the pinned ARM64 Docker image,
`curl`, `dpkg-deb`, `patch` and `readelf`; downloads stay under `build/`.

## TDD and verification

- Write a failing test before changing host-side builder behavior or runtime helper behavior.
- The first C++ image task permits only named focused tests, shell syntax checks, isolated runtime workflows and image integrity checks. Full suites are intentionally excluded by Arthur's task instructions.
- Run shell syntax checks with `sh -n` for every generated/runtime shell script.
- A successful host build is not hardware validation. Record real Pi results in `docs/HARDWARE-VALIDATION.md`.
- Before declaring a release, verify the output image partition table, ext filesystem, `onboot.lst`, extension payloads, startup patch, checksums, and manifest.

## Upgrade procedure

Read `docs/UPGRADING.md` before targeting a new piCorePlayer or Sendspin release. Image internals are version-sensitive; re-inspect rather than carrying patches forward blindly.
