# Build record: piCorePlayer 11.1.0 + Sendspin artwork hotfix 1

Host-side record created at **2026-07-26T08:37:50Z** and finalized at **2026-07-26T09:08:17Z** for the narrow artwork-role mitigation. Structural verification and packaged-binary wire verification are complete. Raspberry Pi hardware validation remains required.

## Scope

The released `sendspin-go v1.8.2` receiver advertised `artwork@v1` even though `Receiver` never consumed `Client.ArtworkChunks`. Eleven artwork images could therefore fill the ten-entry channel and block the shared WebSocket reader, including clock-sync responses.

This hotfix removes only the unsupported artwork role advertisement. Audio/player, metadata, controller, codec, buffering, clock-sync, and reconnect logic are unchanged. The separate mDNS lifecycle issue is intentionally out of scope.

## Source provenance

| Source | Identity |
|---|---|
| `sendspin-go-cli` release | `v0.1.1` |
| CLI revision | `5a382d305513f29b5093b73522bbc3b4650a1cb2` |
| `sendspin-go` base release | `v1.8.2` |
| Library revision | `830294f67f2a19607a7cdab0e11a3a3f71bd2749` |
| Local patch | `patches/sendspin-go-v1.8.2-artwork-role-fix.patch` |
| Patch SHA-256 | `e325666d49e56f0747e401f1a1656728fa9af1ebce93af72e92664b9acb97615` |
| Runtime version stamp | `v0.1.1-pcp-artwork-fix.1` |
| Go toolchain | `go1.25.12 linux/arm64` |
| Go toolchain archive | `go1.25.12.linux-arm64.tar.gz` |
| Go toolchain SHA-256 | `8b5884aef89600aef5b0b051fb971f11f49bb996521e911f30f02a66884f7bd2` |
| Go build tag | `nolibopusfile` |

The binary was built twice in isolated temporary source/cache directories. Each build extracted the immutable library tag, applied the saved patch, used the clean CLI tag checkout through a temporary `go.work`, and ran `go build -trimpath` with:

```text
-X github.com/Sendspin/sendspin-go-cli/internal/version.Version=v0.1.1-pcp-artwork-fix.1
```

CGO used the local ARM64 Opus 1.4 sysroot. The deterministic archive is a single-member USTAR archive, root-owned mode `0755`, gzip level 9, with archive and gzip timestamps fixed at Unix epoch zero.

The first local candidate used the already bundled Go 1.24.7 toolchain. A parity rebuild used Go 1.24.13, matching the official CLI archive. Both candidates were rejected: Go 1.24 is unsupported, and `govulncheck v1.6.0 -mode=binary` found nine reachable standard-library vulnerabilities in the exact 1.24.13 binary. The final Go 1.25.12 binary reports zero reachable vulnerabilities.

## Fixed player archive

Canonical local input:

```text
build/artwork-fix-v0.1.1-pcp-artwork-fix.1/sendspin-player-linux-arm64-v0.1.1-pcp-artwork-fix.1.tar.gz
```

| Item | SHA-256 |
|---|---|
| ARM64 player binary | `81922ac658d49b7d6ec00ea1924e1f4329ad44723c40edd48049703b5cac1470` |
| deterministic player archive | `48344df930258fb0eb9024a0e32036a7846630ca2ce161f5c6e38b835326d3d6` |

Both isolated binaries and both isolated archives were byte-identical. The executable is an AArch64 ELF using `/lib/ld-linux-aarch64.so.1` and requiring `libopus.so.0`, `libm.so.6`, and `libc.so.6`.

## Image inputs

| Input | SHA-256 |
|---|---|
| `piCorePlayer11.1.0-64Bit.img.xz` | `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9` |
| uncompressed official image | `80348d1d2da954d2bf12075bd2797668f5bec3cef74ed851d7a7b14c777187ad` |
| fixed player archive | `48344df930258fb0eb9024a0e32036a7846630ca2ce161f5c6e38b835326d3d6` |

The custom profile is local-only. It deliberately has no download URL and requires an explicit `--sendspin` path:

```sh
./scripts/build.sh \
  --profile pcp-11.1.0-sendspin-0.1.1-pcp-artwork-fix.1 \
  --image build/cache/piCorePlayer11.1.0-64Bit.img.xz \
  --sendspin build/artwork-fix-v0.1.1-pcp-artwork-fix.1/sendspin-player-linux-arm64-v0.1.1-pcp-artwork-fix.1.tar.gz \
  --output-dir build/out-artwork-fix
```

## Generated artifact

Canonical artifact set:

```text
build/out-artwork-fix/
├── piCorePlayer11.1.0-sendspin-v0.1.1-pcp-artwork-fix.1-arm64.img.xz
├── piCorePlayer11.1.0-sendspin-v0.1.1-pcp-artwork-fix.1-arm64.manifest.json
└── SHA256SUMS
```

| Artifact | SHA-256 | Size |
|---|---|---:|
| compressed image | `7f501d540404ca2fdee2b663676b1ffc98c62b38a64f614600583f55b19bce33` | 104,008,276 bytes |
| manifest | `64ba693778fe539cf3743732fbadf040fff5074aa0d17847784f851ba497dcac` | 2,120 bytes |
| `SHA256SUMS` | `8ffbd97463035ad9582384e8f67347e6ddf958eac714a205028a1c272d6aacd3` | 271 bytes |
| uncompressed generated image | `4fa925c1bd21e60972c1b6b44f4e137f70b138ecea3df2d2a0e6653861300938` | recorded in manifest |
| `pcp-sendspin.tcz` | `dd4f8f0a87b56f0e985fdbde3214648b642625b430cfd53fdcea8184bacf39f9` | recorded in manifest |
| `pcp-sendspin-www.tcz` | `da64ccf9763c38d37d024578a127df028a4e287c229f94a4fe91be8364e83685` | recorded in manifest |

## Reproducibility evidence

Two full builds used separate output directories:

```text
build/out-artwork-fix-go1.25.12-a/
build/out-artwork-fix-go1.25.12-b/
```

Byte-for-byte comparison passed for:

- the compressed `.img.xz`;
- the JSON manifest;
- `SHA256SUMS`.

Both full builds produced compressed image SHA-256 `7f501d540404ca2fdee2b663676b1ffc98c62b38a64f614600583f55b19bce33`.

## Automated and structural evidence

- The new integration assertion failed against immutable `sendspin-go v1.8.2`, observing `[player@v1 metadata@v1 controller@v1 artwork@v1]`.
- The same real client/server integration assertion passed with the patch, observing `[player@v1 metadata@v1 controller@v1]`.
- `go test -tags=nolibopusfile ./...` passed in both the library and CLI modules with Go 1.25.12.
- `go vet -tags=nolibopusfile ./pkg/sendspin ./pkg/protocol` passed.
- `govulncheck v1.6.0 -mode=binary` reported zero reachable vulnerabilities for the final binary.
- All 53 image-project host tests passed.
- Both full builders structurally re-extracted every injected file before publication.
- Independent post-build extraction of the canonical image passed `xz -t` and `e2fsck -fn` with exit code 0.
- Independent extraction recovered player binary SHA-256 `81922ac658d49b7d6ec00ea1924e1f4329ad44723c40edd48049703b5cac1470` from the final runtime TCZ.
- The extracted binary contains exact runtime stamp `v0.1.1-pcp-artwork-fix.1`.
- A loopback WebSocket captured the actual packaged binary's `client/hello`:

  ```json
  {
    "supported_roles": ["player@v1", "metadata@v1", "controller@v1"],
    "artwork@v1_support": "absent",
    "software_version": "v0.1.1-pcp-artwork-fix.1"
  }
  ```

- The final image has no `/tce/sendspin/enabled` marker and remains disabled by default.

## Host toolchain

- architecture: `aarch64`;
- Python: `3.11.15`;
- e2fsprogs/debugfs: `1.47.0`;
- squashfs-tools: `4.6.1`;
- Go: `1.25.12`.

## Hardware validation still required

The image has not yet proved the original failure fixed on a Raspberry Pi. Before treating it as hardware-validated:

1. verify `SHA256SUMS` before flashing;
2. confirm the runtime banner reports `v0.1.1-pcp-artwork-fix.1`;
3. confirm `Received stream/start with no player info` no longer appears;
4. play through substantially more than ten distinct artwork/track transitions;
5. confirm metadata continues beyond title 10;
6. confirm no repeated `Burst sample N/8 timed out` or `Burst produced 0 valid samples` sequence appears;
7. verify normal FLAC playback, clock sync, pause/resume, reconnect, and reboot behavior;
8. retain the previous image/card for rollback.
