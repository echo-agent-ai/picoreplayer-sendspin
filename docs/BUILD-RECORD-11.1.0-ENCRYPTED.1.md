# Build record: encrypted.1

Date: 2026-10-03

Status: **BUILT, REVIEWED, STRUCTURALLY VERIFIED — PHYSICAL PI TEST REQUIRED**

## Image to test

Use the digest-pinned clean-room image:

```text
build/releases/encrypted.1/image-clean-room/piCorePlayer11.1.0-sendspin-v0.1.1-pcp-encrypted.1-arm64.img.xz
```

SHA-256:

```text
9d7a453730413a2e87af2f65ab591fc717db12f9aecd2506bd07dd84aba32cf3
```

The directory also contains its manifest, rebuild-source bundle and `SHA256SUMS`.
The hardware-proven `build/releases/current/` rollback set is unchanged. No SD
card, running Pi or Music Assistant installation was modified.

| Artifact | Bytes | SHA-256 |
|---|---:|---|
| Compressed image | 101570844 | `9d7a453730413a2e87af2f65ab591fc717db12f9aecd2506bd07dd84aba32cf3` |
| Uncompressed image | 226492416 | `f3e9f20cf4e36106f3830d6cd8c465d161448737149584b5f60723d7cab0f665` |
| Manifest | 6643 | `efa1d04364354df1deff60dcae08893189b940f064a8ddeaef1b05be0b92b15d` |
| Rebuild-source bundle | 89302 | `29c9c29a84a44ea9a81b4d2b634c553e40ce18c9c2ed42f2c648d87c9da1f83d` |
| Player binary | — | `3e2b9784c9013526b199e3c6b6adbe7bb8fac3e5f2539aafc31892ca51b1235f` |
| Player archive | — | `17d4da99f085c8d1f4f49b76434a1c1c2816123730a5c1304d86dce5d843587f` |

## Scope and provenance

- piCorePlayer 11.1.0 ARM64 base remains pinned to `89c266b26cab2ab4f6a623e49491b6b511c154edd65ff03c191b5f9c71eec8d9`.
- Based on the latest `.dropdown.5-diagnostics.1` appliance, including the existing uncommitted watchdog/setup work, equalizer selection, safe volume and diagnostics.
- CLI revision: `5a382d305513f29b5093b73522bbc3b4650a1cb2`.
- SDK encrypted-development revision: `b5e0ae56d9a3944ae930a16ddf3ee54d7e198593`.
- Cumulative library patch: `patches/sendspin-go-spec-v2-pcp-encrypted.1.patch`, SHA-256 `bde041808f418da42eb820a41673049967725ff95beec56fb463dc4f3d518b0d`.
- Cumulative CLI patch: `patches/sendspin-go-cli-v0.1.1-pcp-encrypted.1.patch`, SHA-256 `c6d767e49dcab79c6ddf01925a2638c466c4d9e3ff25119182955e2183005b14`.
- Go 1.25.12 container: `golang@sha256:ea341baa9bd5ba6784f6d7161ace70544349a6242d54d34a0fbfd2c4d51c9d58`.
- Image container: `python@sha256:b4932937ea279bd16ddec18a0032569086dc5572512097c9670f559729be8b0c`, with checksum-pinned SquashFS 4.5.1 package.
- No commits or pushes were made. The portable rebuild-source bundle records the actual integrated build inputs.

## Automated and runtime evidence

- Project gate: **186 tests passed**, `PCP_TEST_BUSYBOX=<exact extracted pCP BusyBox> ./scripts/test.sh`.
- Complete SDK and CLI package suites passed with `go test -tags nolibopusfile ./... -count=1`; focused secure/lifecycle race checks passed. Multicast discovery remains opt-in and was not claimed as tested.
- Independent component and assembled-source reviews passed after correction. Fixed activation-state publication, runtime pairing finalization, per-role state filtering, reconnect resource retirement, first-stream buffering and lifecycle/security locking.
- Two clean player builds produced byte-identical binaries and archives.
- Two executions of the pinned clean-room image helper produced byte-identical images, manifests, rebuild-source bundles and checksum files (`image-clean-room/` and `image-clean-room-repeat/`).
- Strict independent `aiosendspin==9.1.1` server, with plaintext and noncompliant clients disabled, accepted the final production binary.
- A single 500ms PCM burst delivered at least 9600 exact matching stereo samples at 48kHz through the **production player → ALSA plug/file → paced FIFO**, both before and after pairing. This is a virtual ALSA sink, not physical listening evidence.
- Token pairing, persisted trusted reconnect with unpaired access disabled, remote unpair and identity-preserving reset passed.
- Actual `tc:staff` privilege transition, target BusyBox service/config commands, private state ownership, token/policy/reset and isolated config validation passed in a disposable network-disabled container.

Receipts: `build/encrypted-player/evidence/final-project-tests.log`,
`final-sdk-tests.log`, `final-cli-tests.log`, `final-alsa-interop.json`,
`final-appliance-composition.log`, and the task ledger's focused RED/GREEN and
independent review records.

## Independent final-image checks

Both native and clean-room images passed:

- all `SHA256SUMS` entries and independently decompressed image hash;
- exact official MBR and expected ext partition boundaries;
- read-only `e2fsck -fn` with exit 0;
- unique extension entries and correct load order;
- extracted TCZ SHA-256/MD5, project-owned bytes and executable modes;
- expected player binary and runtime version;
- one startup hook and watchdog integration;
- Sendspin disabled by default, with no shared device identity or pairing state;
- packaged shell syntax under the exact pCP BusyBox;
- packaged player execution under the exact pCP loader/libc and pCP Opus library.

Receipts: `build/encrypted-player/final-image-inspection/verification.json` and
`build/encrypted-player/clean-room-inspection/verification.json`.

The native image in `build/releases/encrypted.1/image/` has hash
`37de535001e55820ebde97731508bb2ec8cc54072c6ea2f1f9f8c80b01c90db0`.
Its SquashFS bytes differ from the clean-room build because the native toolchain
uses SquashFS 4.6.1 instead of pinned 4.5.1. All extracted runtime/web payloads
and the source bundle are identical. Use the clean-room image above for the
pinned-toolchain artifact; no cross-toolchain byte-equality claim is made.

## Pairing and hardware follow-up

Follow [ENCRYPTED-PLAYER.md](ENCRYPTED-PLAYER.md): **Sendspin → Pairing token**,
then Music Assistant player **Setup**, then **Require pairing** if wanted.
The new key-based identity may appear as a new player in Music Assistant.

Pi boot, audible DAC/equalizer playback, reboot persistence, network rediscovery,
multiroom synchronization and the actual Music Assistant UI remain unverified.
The Pi address/access and Music Assistant version were not supplied. Complete
the encrypted-candidate section of [HARDWARE-VALIDATION.md](HARDWARE-VALIDATION.md)
on a spare card before replacing the known-good card.
