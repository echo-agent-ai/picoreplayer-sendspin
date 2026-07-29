# Build record: piCorePlayer 11.1.0 + Sendspin equalizer dropdown.3

> **WITHDRAWN — DO NOT FLASH.** Independent review completed after this artifact was reported found that a web-page GET invoked a privileged helper that rewrote `/etc/asound.conf`, could race pCP configuration generation, and contaminated the first machine catalog with helper stdout. Its clean-room native build inputs were also incomplete. These defects are fixed and revalidated in [`BUILD-RECORD-11.1.0-EQUALIZER-DROPDOWN.4.md`](BUILD-RECORD-11.1.0-EQUALIZER-DROPDOWN.4.md). This file remains only as an audit record.

Record created at **2026-07-27T07:43:15Z**. Host-side tests, reproducible player builds, reproducible full-image builds, and independent final-image extraction are complete. Raspberry Pi audio validation remains required.

## Scope

This candidate retains the equalizer initialization, volume, persistence, protocol, and ALSA-hint repairs from `v0.1.1-pcp-equalizer-safety-fix.2` and adds playback-device selection without requiring a pasted device name.

- `PlaybackDevice` separates the friendly miniaudio name from the Linux backend's machine identifier.
- Device matching, format probing, output opening, and the terminal picker accept that identifier while retaining legacy name matching.
- `--list-audio-devices-format url-tsv` emits a versioned, percent-encoded machine protocol.
- The pCP service enumerates devices as `tc:staff` after installing the `pcm.equal` hint.
- The CGI renders a dropdown whose values are exact identifiers and whose text is a friendly label plus identifier.
- The dropdown includes a no-explicit-device default, preserves a configured device that is temporarily absent, and escapes both labels and values.
- Enumeration failure leaves the saved value intact and renders a warning rather than editable or untrusted output.

The image has not been deployed to a live piCorePlayer as part of this record.

## Source provenance

| Source | Identity |
|---|---|
| `sendspin-go-cli` revision | `5a382d305513f29b5093b73522bbc3b4650a1cb2` |
| `sendspin-go` revision | `830294f67f2a19607a7cdab0e11a3a3f71bd2749` |
| library patch | `patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown.3.patch` |
| library patch SHA-256 | `bf356aed4130625a749da5713978ad7d92bc8dadb6d78c9275b3bf4db8fb8038` |
| CLI patch | `patches/sendspin-go-cli-v0.1.1-equalizer-dropdown.patch` |
| CLI patch SHA-256 | `cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67` |
| runtime version stamp | `v0.1.1-pcp-equalizer-dropdown.3` |
| Go toolchain | `go1.25.12 linux/arm64` |
| Go build tag | `nolibopusfile` |

Both patches were generated from clean worktrees at the recorded revisions. They passed `git apply --check`, and every patched file byte-matched the source used for testing.

The binary was built with `CGO_ENABLED=1`, `GOOS=linux`, `GOARCH=arm64`, `-trimpath`, `-buildvcs=false`, and:

```text
-X github.com/Sendspin/sendspin-go-cli/internal/version.Version=v0.1.1-pcp-equalizer-dropdown.3
```

## Player archive

Canonical local input:

```text
build/equalizer-dropdown-v0.1.1-pcp-equalizer-dropdown.3/sendspin-player-linux-arm64-v0.1.1-pcp-equalizer-dropdown.3.tar.gz
```

| Item | SHA-256 | Size |
|---|---|---:|
| AArch64 player binary | `e57c5cf188eb96fec97226864a5eeb1d69fb0d9292ef66acf5b70319ad918173` | 12,048,360 bytes |
| deterministic player archive | `e8d0d19aed3dae07751cc11bd6adabe8c5ed8fef8769c72017a4f28a47066d4e` | 6,533,586 bytes |

Two independently extracted, patched, and compiled source trees produced byte-identical binaries. USTAR archives normalized to owner/group `0`, mode `0755`, Unix epoch timestamps, and `gzip -n -9` were also byte-identical.

The actual binary emitted `sendspin-audio-devices-v1` from its machine-list flag and rejected an unsupported listing format.

## Image build

```sh
./scripts/build.sh \
  --profile pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.3 \
  --image build/cache/piCorePlayer11.1.0-64Bit.img.xz \
  --sendspin build/equalizer-dropdown-v0.1.1-pcp-equalizer-dropdown.3/sendspin-player-linux-arm64-v0.1.1-pcp-equalizer-dropdown.3.tar.gz \
  --output-dir build/out-equalizer-dropdown.3
```

Canonical artifact set:

```text
build/out-equalizer-dropdown.3/
├── piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.3-arm64.img.xz
├── piCorePlayer11.1.0-sendspin-v0.1.1-pcp-equalizer-dropdown.3-arm64.manifest.json
└── SHA256SUMS
```

| Artifact | SHA-256 | Size |
|---|---|---:|
| compressed image | `c5fb8b1afa188c6c50efa384f76401a52030a837fd6487ff74eae4ec4193b764` | 104,843,208 bytes |
| manifest | `8cf61f75b6051a1ced94267fa0e25647471838d57a0a7ebb8d108ab9c14c68d6` | 2,438 bytes |
| `SHA256SUMS` | `02e70649af916920adfb6ba5be9281f8a20bc80f15f4f39268e4901fea569260` | 285 bytes |
| uncompressed image | `f623f42fd451b5cdb11a37a768963120c414c4b1ece8633f914efffee2c97b58` | recorded in manifest |
| `pcp-sendspin.tcz` | `3dae680e73bc3ce5509eaf0e8d233f5ed8e839c264ae1f0a0b17563408f394b4` | recorded in manifest |
| `pcp-sendspin-www.tcz` | `fe9da541816d67ce55d310e3fd2b89c0623df8a29677e2c9f60852fb1ec7788b` | recorded in manifest |

Two complete builds in `build/out-equalizer-dropdown.3/` and `build/out-equalizer-dropdown.3-b/` produced byte-identical compressed images and manifests.

## Verification evidence

- Clean pinned staging passed library `go test ./...`, `go test -race ./...`, and `go vet ./...`.
- The linked clean CLI staging passed the same three gates.
- All **69** image-project tests passed.
- CGI coverage includes exact identifiers, friendly labels, system default, temporarily unavailable saved values, duplicate labels, HTML metacharacters, empty catalogs, listing failures, CSRF, and GET non-mutation.
- Service coverage proves enumeration runs as `tc:staff`, applies the ALSA hint first, propagates failures, and removes its temporary PID file.
- The exact pCP BusyBox 1.36.1 image supports the service's `start-stop-daemon`/trap syntax; both scripts passed its `sh -n`, and `httpd -d` correctly decoded the Go query-escaped machine protocol.
- Added-line static scanning found no hardcoded credentials, shell-eval patterns, unsafe deserialization, or formatted SQL.
- `sha256sum -c SHA256SUMS` passed for both complete output directories.
- A fresh decompression of the finished `.img.xz` matched the manifest's uncompressed-image hash.
- Independent `debugfs` and `unsquashfs` extraction recovered both generated extensions at their manifest hashes.
- The extracted CGI and service script byte-matched the tested overlays.
- The extracted player byte-matched the independently built binary at SHA-256 `e57c5cf188eb96fec97226864a5eeb1d69fb0d9292ef66acf5b70319ad918173`.

## Hardware validation still required

Before release use on a Raspberry Pi:

1. verify `SHA256SUMS` and flash a spare card;
2. confirm the Sendspin page lists **ALSA Equalizer (equal)**;
3. save `equal`, reload the page, and confirm it remains selected;
4. start playback at a safe output level and confirm output initialization succeeds;
5. change an EQ band substantially and confirm the audible output changes while Sendspin keeps playing;
6. reboot and repeat playback through `equal`;
7. disconnect/reconnect any USB test device and confirm its saved-but-unavailable option is preserved;
8. keep the prior card/image available for rollback.
