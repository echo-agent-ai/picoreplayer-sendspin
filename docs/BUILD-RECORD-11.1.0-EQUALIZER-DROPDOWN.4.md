# Build record: piCorePlayer 11.1.0 + Sendspin equalizer dropdown.4

Second remediation build created on **2026-07-27**. Deterministic player builds, paired host image builds, an independent clean-room image rebuild, packaged-file inspection, target-BusyBox checks, and checksums are complete. A fresh independent review of this `rb2` snapshot is still pending. Raspberry Pi audio validation has not been performed.

## Status

**Do not use any earlier `.dropdown.4` image or hash, including `rb1`.** The only current review candidate is in `build/out-equalizer-dropdown.4-rb2-a/`. It is not yet cleared for a spare-card run until a fresh independent review passes, and it is not production-validated. `v0.1.1-pcp-equalizer-dropdown.3` remains withdrawn.

No live piCorePlayer was changed. No Git commit was created.

## Review findings and remediation

Successive read-only reviews found real release blockers. They were not waived:

1. `.dropdown.3` allowed a settings-page GET to reach privileged persistent ALSA preparation; helper diagnostics could contaminate catalog stdout; and an empty service account could fall back to root.
2. The first `.dropdown.4` service timeout relied on soft `TERM`; BusyBox could wait indefinitely for a TERM-resistant enumerator.
3. The next `.dropdown.4` review found that the target BusyBox has no `stat` applet, while the ALSA hint helper used `stat -c`.
4. Config validation ran the player as `tc:staff` without a writable explicit state path, so the packaged player could reject valid YAML before attempting a connection.
5. `server/command` delivery used a non-blocking send into a ten-entry queue, allowing a burst to discard the latest volume command or mute.
6. Final review batch `deleg_9ece753d` passed runtime safety but found that descendant symlinks inside an overlay could escape the declared rebuild-source closure: the bundle archived the link while image construction dereferenced its unbound target bytes.
7. The same review found that direct lossless delivery from the sole WebSocket read goroutine could block behind `OnCommand`; peer close could then remain unread, while local shutdown attempted an unbounded Goodbye before cancellation.

The current `rb2` source closes those findings:

- `devices` is read-only and never invokes persistent ALSA preparation;
- `prepare` is the separate privileged hint-installation action, called after pCP audio setup during boot;
- helper diagnostics use stderr, leaving catalog stdout a strict machine protocol;
- an empty `SENDSPIN_RUN_AS` fails closed;
- discovery is serialized and bounded by BusyBox-compatible `timeout -k` behavior;
- HUP, INT, and TERM terminate the active enumerator, wait for child death, then remove PID/lock bookkeeping;
- the ALSA helper preserves file metadata with target-supported `cp -p` and no longer invokes `stat`;
- config validation creates a private per-invocation state directory, chowns it to the runtime account, passes an explicit `--state-file`, removes known temporary state, and never touches persistent volume state;
- the source closure rejects every symlink and special filesystem entry, including descendants; strict extraction rejects absolute paths, `..`, duplicate normalized names, links, devices, FIFOs, noncanonical metadata, excessive content, and non-directory parents before creating output;
- the clean-room wrapper copies the hash-pinned archive into a private directory, re-verifies it, requires byte-identical bound copies of the running wrapper and validator, strictly extracts it, and mounts only that validated tree read-only into the no-network builder;
- player commands enter one ordered bounded FIFO, leaving the WebSocket reader free to observe peer close; ordinary saturation does not drop commands, while exceeding the hard ceiling explicitly closes the connection instead of silently losing safety state;
- client close cancels first and closes the socket independently of a stalled JSON writer; Receiver Goodbye is best-effort for at most 250 ms before forced close;
- historical `.dropdown.3` patch bytes remain separate as `patches/sendspin-go-v1.8.2-pcp-equalizer-dropdown.3.patch`; the historical profile remains non-buildable with current overlays.

These are implementation and test results, not a substitute for the pending independent re-review.

## Pinned player inputs

| Input | Identity |
|---|---|
| Player builder | `scripts/build-sendspin-player.sh` |
| Player-builder SHA-256 | `aad701599708b2c80fad30867f00fa0da04c2b2abd69036cbf40a645ecb90714` |
| Builder image | `golang@sha256:b8bae5bd9ba9b1f89b635c91c24cc75cea335a16fb5076310f38566fc674b1ec` |
| Go archive | `go1.25.12.linux-arm64.tar.gz` |
| Go archive SHA-256 | `8b5884aef89600aef5b0b051fb971f11f49bb996521e911f30f02a66884f7bd2` |
| `libopus0_1.3.1-3_arm64.deb` SHA-256 | `a7efb06da15cc7f1ffff62bfdd77ba43f2a2065b8b59185ad1d14031c5a9e354` |
| `libopus-dev_1.3.1-3_arm64.deb` SHA-256 | `2d55c5f4a0e965f6bd71ed1bb6951ec477b996f65b3830930fe04f2b2fbe6dd7` |
| sendspin-go revision | `830294f67f2a19607a7cdab0e11a3a3f71bd2749` |
| sendspin-go-cli revision | `5a382d305513f29b5093b73522bbc3b4650a1cb2` |
| Library patch SHA-256 | `9438737be20fc439206c0402fb55415519548713e532121d0b210e340d5dace6` |
| CLI patch SHA-256 | `cdd9f4ccc02b15374d43c407acc78f51f1afcb142b1ce522547fa616731b2c67` |
| CGO C flags | `-O2 -g -I/work/sysroot/usr/include/opus` |
| CGO linker flags | `-L/work/sysroot/usr/lib/aarch64-linux-gnu` |
| Go settings | `CGO_ENABLED=1 GOOS=linux GOARCH=arm64 GOARM64=v8.0`, tag `nolibopusfile`, `-trimpath`, `-buildvcs=false` |
| Runtime version | `v0.1.1-pcp-equalizer-dropdown.4` |

Two independent player builds are retained under:

```text
build/final-dropdown.4-player-rb2-a/
build/final-dropdown.4-player-rb2-b/
```

Direct `cmp` checks proved both binaries and normalized archives byte-identical:

| Player artifact | SHA-256 |
|---|---|
| ARM64 binary | `02152f4fc1892253030676d05faa3100af147cc0fd7b203f6e0521cbc388d322` |
| deterministic archive | `a546694bbd53be1d4fa7c1608f20dc387b20ad8787e4272bf65f5e4cdd7ab7c5` |

`go version -m` reports Go `1.25.12`, `CGO_ENABLED=1`, ARM64 v8.0, `nolibopusfile`, and trimpath on the final binary.

## Canonical host A/B image publications

Profile:

```text
pcp-11.1.0-sendspin-0.1.1-pcp-equalizer-dropdown.4
```

Current directories:

```text
build/out-equalizer-dropdown.4-rb2-a/
build/out-equalizer-dropdown.4-rb2-b/
```

Each host build consumed one independently generated player archive. Direct `cmp` checks proved byte identity for the compressed image, schema-v2 manifest, rebuild-source bundle, and `SHA256SUMS`. Both checksum files validate every listed publication artifact.

| Canonical artifact | SHA-256 | Size (bytes) |
|---|---:|---:|
| compressed ARM64 image | `16338ee68cea921a8e3af3874b91fc6d74baa8cf8f2de38e8e0962e59892c77e` | 104,848,596 |
| uncompressed ARM64 image | `2b50554fe925295914d43e9afad17354ba61dc9b1b41a56a8448ac1df0e878e5` | 226,492,416 |
| schema-v2 manifest | `815092f36f7f82f3008d89397786559c3019f7fbd1bac96241083c4c54be3320` | 6,800 |
| rebuild-source bundle | `29571b65652cf4e28a9aaafbf659a83073adf9ce222328bd7ba7710ec56bb40a` | 59,721 |
| `SHA256SUMS` | `dc9c0cff315716e12652cb5cd4049065eff36016845e83d17a724237ecedacdd` | 439 |
| `pcp-sendspin.tcz` | `a8721cdf03d1255516978ddc1f738b56f7ccb1a67ecc93e502b3e28cf35c920e` | 6,737,920 |
| `pcp-sendspin-www.tcz` | `fe9da541816d67ce55d310e3fd2b89c0623df8a29677e2c9f60852fb1ec7788b` | 24,576 |

The canonical manifest binds these project inputs:

| Project input | SHA-256 |
|---|---|
| rebuild-source closure | `29571b65652cf4e28a9aaafbf659a83073adf9ce222328bd7ba7710ec56bb40a` |
| build module | `638f8ea2a0e8989a1d8942e56505821509d6cad310c6dbe8c79503b689b3c3ca` |
| startup/patching module | `7889a86ea0dada4089974b6efa83c8068bafee19a0372ae1644c8c7be71072af` |
| source-bundle validator | `3dcfbaaf91e7072ce512e3abeac293fd2442b756997ad8fdd971de68c53034b8` |
| runtime overlay tree | `7a99a83c17b8344ee93c9e675c7963be65c65c7ff131013cf4a79e8eb72a104c` |
| web overlay tree | `9f8489a8a9f5056a975e1b77a00148d42090b1908be3d2b48fbb5168dfb33e56` |
| player builder | `aad701599708b2c80fad30867f00fa0da04c2b2abd69036cbf40a645ecb90714` |

The checkout was intentionally uncommitted. The deterministic 28-member rebuild-source bundle is the portable byte closure used by the clean-room builder: 15 regular files and 13 directories, with canonical metadata and no links or special entries. It contains the exact Python builder package, runtime/web overlays, build wrappers, player builder, validator, and current profile patches. Tests and documentation are intentionally outside the image-construction closure; their results are evidence, not executable build inputs.

## Independent image-toolchain reproduction

`build/out-equalizer-dropdown.4-rb2-container/` was built from the published strict source bundle, official image, and player archive through `scripts/build-image-clean-room.sh`.

| Independent input | Identity |
|---|---|
| Clean-room wrapper SHA-256 | `08a3a963f441b028485bdc1d88c643b20b9a31b88dc471e900fbae3e66b09ec8` |
| ARM64 Python image | `python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c` |
| `squashfs-tools_4.5.1-1_arm64.deb` | `31fe4b1315aedb076b54662662da00d52c7c6fa85d64d93f657a3cd5680f916c` |
| network during construction | disabled |

Canonical host A/B used Python 3.11.15, liblzma 5.4.5, and SquashFS 4.6.1. The independent environment used Python 3.12.3, liblzma 5.4.1, and SquashFS 4.5.1. Despite these independent binaries, its compressed image, uncompressed image, and rebuild-source bundle match host A/B exactly.

Its manifest and checksum-file hashes differ legitimately because the manifest records different tool binaries/versions, unavailable Git metadata, and mounted input names. After normalizing only those documented fields, the host and clean-room manifests compare equal.

| Independent artifact | SHA-256 | Size (bytes) |
|---|---:|---:|
| compressed image | `16338ee68cea921a8e3af3874b91fc6d74baa8cf8f2de38e8e0962e59892c77e` | 104,848,596 |
| uncompressed image | `2b50554fe925295914d43e9afad17354ba61dc9b1b41a56a8448ac1df0e878e5` | 226,492,416 |
| schema-v2 manifest | `a72c4fc89aad2b82755dfa0f60f43a4a49b088507dc8a1dfcb5c07aacb5c55cd` | 6,632 |
| rebuild-source bundle | `29571b65652cf4e28a9aaafbf659a83073adf9ce222328bd7ba7710ec56bb40a` | 59,721 |
| `SHA256SUMS` | `75c5daed380b23eff5a50f06cf0c823dd95be6fe0d897b600d59ff144f5d406d` | 439 |

## Runtime, target-userspace, and regression evidence

- Complete parent suite: **95/95 passed**, including strict archive/link rejection.
- Exact patched sendspin-go normal tests, `go vet`, and race tests passed under pinned Go 1.25.12 ARM64 with release tag `nolibopusfile` and pinned Opus inputs.
- Paired sendspin-go-cli normal tests, `go vet`, and race tests passed against that exact patched library.
- The historical queue-saturation regression reproduced the old lossy behavior as **10/25 delivered**. The current ordered FIFO delivers all 25 tested commands in order.
- A real in-process server/player burst sends 24 distinct volume updates followed by mute while persistence is deliberately slowed; all 25 transitions are persisted and acknowledged in order, ending at volume 24 and muted.
- A real WebSocket regression fills the public control channel, leaves its consumer blocked, closes the peer, and proves `Client.Done()` closes within 500 ms.
- Queue-ceiling testing proves overload explicitly cancels the connection rather than silently discarding a command.
- A deterministic stalled-writer test proves Goodbye cannot hold client close beyond its supplied hard bound; a real Receiver test blocks `OnCommand`, floods 25 commands, and proves `Receiver.Close()` returns within one second.
- The candidate boot/FAT partition SHA-256 is `9e349346a97fd3d31a778766fea7c67ca10c758d427cfaeb7a531075d47d1e32`, byte-identical to the pinned official base. Therefore the directly extracted BusyBox is the candidate’s exact BusyBox.
- BusyBox is `v1.36.1`, SHA-256 `9ed2b096a694c0f3e760bf5b7c8e598affefd10469036e20fbda8924ef24ab52`, and has no `stat` applet (`stat: applet not found`, status 127).
- The no-`stat` helper regression passed with a PATH exposing only required applets from that exact BusyBox and verified mode preservation.
- That BusyBox parsed every packaged runtime/CGI shell script with `ash -n`.
- TERM-resistant timeout testing passed against that BusyBox without assuming GNU status `124`; the bounded hard-kill path returns `137` in the isolated integration.
- HUP, INT, and TERM regressions each proved that the enumerator is dead before lock/PID bookkeeping disappears.
- A no-network root container ran the packaged validator and player as `tc:staff`, using pinned `libopus0`. First-save validation succeeded, final config ownership was `tc:staff`, and no private validation-state directory remained.
- Direct extraction of partition 2 and both TCZs proved that packaged service, ALSA helper, config helper, run helper, CGI, install helper, and player byte-match frozen inputs.
- Packaged `onboot.lst` is exactly: `pcp.tcz`, `pcp-11.1.0-www.tcz`, `pcp-sendspin.tcz`, `pcp-sendspin-www.tcz`.
- Parent and both nested repositories are required to pass `git diff --check` before final disposition.

## Hardware-only release gates

Host and container checks cannot identify or open the target Raspberry Pi’s real ALSA/miniaudio device graph. **Do not claim that the target identifier is `equal`.** `pcm.equal` is the intended ALSA graph node; the dropdown must persist whatever exact identifier the target’s miniaudio enumeration actually returns.

After the fresh independent re-review passes, use only a spare card and a safe amplifier level to verify:

1. pCP boots and installs the extensions in the recorded order;
2. the settings GET is read-only on the real target and device enumeration runs as the configured Sendspin service account;
3. the dropdown shows a friendly equalizer label while saving the exact miniaudio identifier returned by that hardware;
4. system default, an exact selected identifier, and a temporarily unavailable saved identifier render and persist correctly;
5. save/reload and reboot retain the exact identifier without altering persistent volume state during validation;
6. playback starts without the original `miniaudio: Invalid operation` failure; record whether the period-`0` retry is used;
7. audio actually follows `Sendspin → pcm.equal → pcm.plugequal → LADSPA/CAPS → pcm.sound_device → DAC`;
8. a large, controlled EQ adjustment is audibly effective;
9. physical volume, mute, restoration after restart, and a burst ending in mute remain safe;
10. synchronization and normal Music Assistant playback remain stable.
