# Rebuild procedure

## Current C++ candidate

Profile: `pcp-11.1.0-sendspin-cpp-cli-web-updates.3`. Exact CLI, SDK, patches, toolchain,
dependency archives and runtime TCZ hashes are recorded in
`pcp_sendspin/build.py`, `pcp_sendspin/cpp_inputs.json` and the output manifest.
The player builds CLI v1.0.1 with SDK v0.10.0 and the pCP patches.
The player and ABI 1 compatibility tuple are unchanged from
[web update 2](BUILD-RECORD-11.1.0-WEB-UPDATES.2.md); `.3` adds online-update controls.

Run `./scripts/test.sh` for the host checks. Seven checks require a loopback-only
ARM64 container with `CPP_PLAYER` pointing to the production binary, pCP libraries
and a writable `/work`. The launcher disables Python bytecode writes so imports
from the bootstrap overlay do not change the rebuild source. Use `python3 -B`
for individual checks that import those modules. Repeated byte-for-byte builds
and physical Pi/DAC validation remain separate gates.

### Build from the development tree

Image tools: Python 3.11+, debugfs/e2fsck, squashfs-tools and OpenSSL. Player build:
ARM64 Docker with the digest-pinned image available, curl, dpkg-deb, patch and
readelf. Build-local dependencies are extracted, never installed on the host.

```sh
./scripts/build.sh \
  --profile pcp-11.1.0-sendspin-cpp-cli-web-updates.3 \
  --signing-key /absolute/private/path/ed25519.pem \
  --output-dir build/releases/cpp-web-updates.3/image
```

For keyless assembly, replace `--signing-key ...` with
`--signature /absolute/path/to/manifest.sig`. Supply the raw 64-byte Ed25519
signature, not a PEM, hex or base64 encoding. The builder reconstructs the
canonical manifest from the runtime and web TCZs and verifies it against
`config/update-public-key.pem` before publishing. A change to either payload
or the signed metadata needs a new review and signature.

Pass `--image /absolute/path/to/piCorePlayer11.1.0-64Bit.img.xz` and
`--sendspin /absolute/path/to/sendspin-cli-linux-arm64-v1.0.1-pcp.1.tar.gz`
to reuse verified artifacts. Runtime extensions are downloaded into
`build/cache/cpp-runtime-16/` and SHA-256 checked on every use. Stock ALSA,
OpenSSL and CA certificate extensions are reused only after hash verification.

### Rebuild with the pinned image toolchain

Extract the supplied rebuild-source bundle into an empty directory with the
strict validator, or use the matching checkout. Obtain the source SHA-256 from
the trusted accompanying `SHA256SUMS`. The wrapper verifies a private copy,
binds its own bytes and the validator to the bundle, caches hash-pinned runtime
packages, then builds with container networking disabled:

```sh
./scripts/build-image-clean-room-web-updates.sh \
  /absolute/path/to/piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.3-arm64.rebuild-source.tar.gz \
  SOURCE_SHA256_FROM_TRUSTED_CHECKSUMS \
  /absolute/path/to/piCorePlayer11.1.0-64Bit.img.xz \
  /absolute/path/to/sendspin-cli-linux-arm64-v1.0.1-pcp.1.tar.gz \
  /absolute/path/to/new-output \
  --signature /absolute/path/to/manifest.sig
```

`--print-inputs` reports the exact Python container and squashfs-tools archive.
`PCP_CPP_RUNTIME_CACHE` may select an existing cache root. Downloads happen
before entering the isolated image build. No root or loop mounts are needed.
The manifest freezes/rechecks source/tool identities and includes every pinned
runtime package, not just the player archive.

For local signing only, replace the final two arguments with `--signing-key`
and an existing private key path. The historical positional key argument also
works. The key must match `config/update-public-key.pem`; the wrapper mounts
the selected input read-only outside source and output. A detached build never
mounts a private key. An ordinary build never creates one.
Earlier C++ image profiles require their matching archived sources and wrapper.

To reproduce the hosted `.3` image byte for byte, run the wrapper from the
validated source extraction (including its file modes) and use a fresh runtime
cache with `umask 022`. If reusing downloads, set the cached `cpp-runtime-16/*.tcz`
files to mode `0644` in a separate cache copy. `debugfs` preserves their modes:
`0664` produced an identical signed bundle but different filesystem and image
hashes. Compare both image hashes with `output` in the published manifest.

Output set (prefix `piCorePlayer11.1.0-sendspin-cpp-cli-v1.0.1-pcp.1-web-updates.3-arm64`):
`.img.xz`, `.pcpsu`, `.manifest.json`, `.rebuild-source.tar.gz` and `SHA256SUMS`.
Run `sha256sum -c SHA256SUMS` in that output directory. The source bundle excludes
generated credentials, caches, tests and documentation; it includes the complete
image/player build closure. Rebuild-tooling reproducibility is not a claim that
the first C++ candidate has undergone repeated clean-room byte comparisons.

## Historical diagnostics image procedure

The following instructions describe the earlier Go `.5-diagnostics.1` artifacts
and apply only to their matching historical source bundle. Their full-suite and
repeat-build instructions do not apply to the current first-C++-image task.

## 1. Inputs and profile

Current profile:

```text
pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1
```

It pins:

- the official piCorePlayer 11.1.0 64-bit image URL and SHA-256;
- the Sendspin CLI/library revisions and both patch hashes;
- Go 1.25.12 and its ARM64 archive hash;
- both native Opus package hashes and exact CGO flags;
- the digest-pinned player-builder image and player-builder script hash;
- the expected ARM64 player binary and normalized archive hashes;
- a separate `artifact_version` for the diagnostics image while retaining the exact `.dropdown.5` player version and bytes;
- fail-closed pCP 11.1.0 navigation, diagnostics-log, and startup anchors.

Historical profiles remain visible for audit, but this checkout rejects profiles whose older overlays would change under the current source tree.

## 2. Test the development tree

From the full development tree:

```sh
./scripts/test.sh
/bin/sh -n scripts/build-sendspin-player.sh scripts/build-image-clean-room.sh
```

Do not build around a failing patch, navigation-anchor, startup-anchor, service, CGI, source-bundle, or provenance test.

## 3. Native host build

A native image build requires Python 3.11+, `debugfs`, `e2fsck`, `mksquashfs`, and `unsquashfs`. Docker is required only when the profile must generate the Sendspin player automatically.

```sh
./scripts/build.sh \
  --profile pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1 \
  --image /absolute/path/to/piCorePlayer11.1.0-64Bit.img.xz \
  --output-dir /absolute/path/to/output
```

When `--sendspin` is omitted, the profile hash-verifies and invokes `scripts/build-sendspin-player.sh`. For an offline build, provide the already verified archive explicitly:

```sh
./scripts/build.sh \
  --profile pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.5-diagnostics.1 \
  --image /absolute/path/to/piCorePlayer11.1.0-64Bit.img.xz \
  --sendspin /absolute/path/to/sendspin-player-linux-arm64-v0.1.1-pcp-equalizer-dropdown.5.tar.gz \
  --output-dir /absolute/path/to/output
```

The `.dropdown.5` name of the Sendspin archive is intentional: `diagnostics.1` changes only the image/web extension. The resulting image, manifest, and source-bundle names use the separate diagnostics artifact revision.

At build start, the builder hashes the complete project-controlled rebuild closure and every image-tool binary/version. It rechecks both immediately before publication and aborts if either changed mid-build.

## 4. Publication set

A successful schema-v2 build publishes:

```text
piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.img.xz
piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.manifest.json
piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.rebuild-source.tar.gz
SHA256SUMS
```

The canonical diagnostics hardware-test candidate is under `build/releases/equalizer-dropdown.5-diagnostics.1/image/` with compressed-image SHA-256 `9ab1b3ab4c554bee7d4b652da6bacb29fdb7803540d1aae66bc7772721a2fcaa`. The previous plain `.5` image remains immutable under `build/releases/equalizer-dropdown.5/image/`; its hashes apply only to its historical source bundle and image.

Verify it:

```sh
cd /absolute/path/to/output
sha256sum -c SHA256SUMS
python3 -m json.tool \
  piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.manifest.json \
  >/dev/null
```

The deterministic source bundle contains every project-controlled byte needed to rebuild the image: the Python builder package, strict bundle validator, runtime/web overlays, build wrappers, player builder, and current profile patches. It intentionally excludes tests, documentation, caches, and generated artifacts. Source selection rejects symlinks and special filesystem objects. The clean-room wrapper copies the hash-pinned archive privately, re-verifies it, requires its wrapper and validator members to match the running tools, strictly rejects unsafe tar paths/types/metadata before extraction, and mounts only the validated tree read-only.

## 5. Independent image-toolchain build

`scripts/build-image-clean-room.sh --print-inputs` reports its immutable inputs. The current wrapper uses:

- ARM64 `python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c`;
- `squashfs-tools_4.5.1-1_arm64.deb` with SHA-256 `31fe4b1315aedb076b54662662da00d52c7c6fa85d64d93f657a3cd5680f916c`.

The `.deb` is hash-verified and extracted into a temporary prefix; it is not installed on the host. Actual image construction runs with container networking disabled.

After the native diagnostics build, use its generated source-bundle hash rather than copying a value from `.5` or any older release:

```sh
SOURCE_BUNDLE=/absolute/path/to/piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.5-diagnostics.1-arm64.rebuild-source.tar.gz
SOURCE_SHA256=$(sha256sum "$SOURCE_BUNDLE" | cut -d ' ' -f 1)

./scripts/build-image-clean-room.sh \
  "$SOURCE_BUNDLE" \
  "$SOURCE_SHA256" \
  /absolute/path/to/piCorePlayer11.1.0-64Bit.img.xz \
  /absolute/path/to/sendspin-player-linux-arm64-v0.1.1-pcp-equalizer-dropdown.5.tar.gz \
  /absolute/path/to/clean-room-output
```

The independent manifest differs because it records different tool binaries and no Git checkout. The compressed and uncompressed diagnostics image hashes and rebuild-source bundle must match the native diagnostics build exactly. Compare rebuilt identities with `BUILD-RECORD-11.1.0-DIAGNOSTICS.1.md`; never reuse the plain `.5` image or source-bundle hashes.

## 6. What the builder verifies

1. both upstream archives and every profile patch;
2. exactly one Linux MBR partition with valid bounds;
3. the expected AArch64 player binary and version;
4. stock navigation, diagnostics-log, and startup anchors before modifying them;
5. deterministic runtime and web SquashFS extensions;
6. only the intended `mydata.tgz` startup member;
7. extension ordering in `onboot.lst`;
8. generated config through the production validator;
9. read-only `e2fsck -fn` after injection;
10. every final injected file by SHA-256;
11. normalized ext filesystem/SquashFS/archive timestamps;
12. frozen source and image-toolchain provenance before atomic publication.

The official input image is never mounted or modified in place.

## 7. Hardware gate

Verify `SHA256SUMS`, flash only a spare card, and complete `docs/HARDWARE-VALIDATION.md`. Host/container checks cannot prove the real miniaudio identifier, ALSA opening, physical output, audible EQ graph, volume safety, synchronization, or reboot behavior.
