# Rebuild procedure

This is the shortest complete path for rebuilding the locally published post-`.5` diagnostics candidate. The existing plain `.5` local publication remains reproducible from its adjacent `*.rebuild-source.tar.gz`; do not rebuild it from this newer checkout.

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
